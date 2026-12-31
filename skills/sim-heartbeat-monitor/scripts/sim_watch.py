#!/usr/bin/env python3
"""仿真心跳监视器：判定一个 VCS 仿真作业是「在跑」「卡死」「跑完但后处理挂了」「可疑假通过」还是「已出结果」。

只读文件 + 查 LSF 状态，不占 license、不碰仿真进程；`--watch` 时可周期性复查，
仅在显式传入 `--kill-on-stall` / `--kill-on-post-sim-hang` 时才会执行 bkill。

用法：
  scripts/sim_watch.py --dir <regression_root>/<wt>/<run_dir>
  scripts/sim_watch.py --job <job_id>
  scripts/sim_watch.py --suffix <dir_suffix> [--worktree <worktree_path>]
  scripts/sim_watch.py --job <job_id> --watch --interval 60 --expect-ns 328288

判定依据：
  heartbeat.log  每 HB_PERIOD_S（默认 300 s）一行 "<wall_uptime> <sim_time>"；
                 既检测文件停写（age_s >= stall_s），也检测 sim_time 停滞（0-delay 死循环）。
  stdout/sim.log 含 "$finish" / "V C S Simulation Report" 表示仿真本体已结束。
  *.pass / *.err 终态标记；存在 .pass 时仍交叉核对日志防 Fake Pass（冲突判 SUSPECT_PASS）。
  exit.status    包装脚本记录的子进程退出码（124=看门狗超时、137=OOM/SIGKILL、140=RUNLIMIT）。

退出码：
  0 PASSED / 1 FAILED / 2 仍在跑或后处理中 / 3 卡死或看门狗/限时终止 /
  4 跑完但后处理挂住 / 5 作业消失且无结果 / 6 无输出或无目录 /
  7 回归盘写失败（配额满） / 8 SUSPECT_PASS（.pass 与日志冲突，防 Fake Pass） /
  9 OOM_KILLED / 10 LICENSE_ERROR
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

FINISH_RE = re.compile(r"\$finish called|\$finish at simulation time|V C S   S i m u l a t i o n   R e p o r t")
HB_LINE_RE = re.compile(r"^\s*(\d+)\s+(.+?)\s*$")
HB_SIM_ONLY_RE = re.compile(r"^\s*(.+?)\s*$")
UNIT_TO_NS = {"fs": 1e-6, "ps": 1e-3, "ns": 1.0, "us": 1e3, "ms": 1e6, "s": 1e9}
UVM_SEV_RE = {
    "UVM_ERROR": re.compile(r"UVM_ERROR\s*:\s*(\d+)"),
    "UVM_FATAL": re.compile(r"UVM_FATAL\s*:\s*(\d+)"),
}

HEARTBEAT_TIMEOUT_RE = re.compile(r"HEARTBEAT_TIMEOUT")
DISK_QUOTA_RE = re.compile(r"Disk quota exceeded|Error-\[FILE_IO_NS\]|No space left on device", re.I)
OOM_RE = re.compile(
    r"TERM_MEMLIMIT|Out of memory|Cannot allocate memory|std::bad_alloc|VCS.*memory allocation failed|Killed by signal 9",
    re.I,
)
LICENSE_RE = re.compile(
    r"Error-\[LIC\]|License checkout failed|No license key|Cannot connect to license server|FLEXnet Licensing error",
    re.I,
)
RUNLIMIT_RE = re.compile(r"TERM_RUNLIMIT|CPU time limit exceeded", re.I)

DEFAULT_LOG_CANDIDATES = ("stdout.log", "sim.log", "vcs.log")
DEFAULT_STALL_S = 1800
DEFAULT_POST_SIM_S = 120
DEFAULT_STARTUP_GRACE_S = 2700


def parse_sim_ns(token: str) -> float | None:
    """把 '60000.000ns' / '3.28e+05ns' / '60000' 解析成 ns。"""
    token = token.strip()
    m = re.match(r"^([0-9.eE+-]+)\s*([a-zA-Z]{1,2})$", token)
    try:
        if m:
            value, unit = float(m.group(1)), m.group(2).lower()
            return value * UNIT_TO_NS.get(unit, 1.0)
        return float(token)
    except (TypeError, ValueError):
        return None


def _compute_heartbeat_metrics(hb: Heartbeat) -> None:
    """计算平均速率、近期速率以及尾部 sim_ns 平台停滞时长（抓 0-delay 死循环）。"""
    if not hb.samples or not hb.wall_paced:
        return
    first, last = hb.samples[0], hb.samples[-1]
    if last[0] > first[0]:
        hb.rate_ns_per_s = (last[1] - first[1]) / (last[0] - first[0])
    tail = hb.samples[-min(10, len(hb.samples)):]
    if len(tail) >= 2 and tail[-1][0] > tail[0][0]:
        hb.recent_rate_ns_per_s = (tail[-1][1] - tail[0][1]) / (tail[-1][0] - tail[0][0])

    # 检测 sim_time 停滞：从尾部向前找连续相同 sim_ns 的最早墙钟采样
    last_wall, last_sim = hb.samples[-1]
    plateau_start_wall = last_wall
    for wall, sim_ns in reversed(hb.samples[:-1]):
        if sim_ns == last_sim:
            plateau_start_wall = wall
        else:
            break
    if last_wall >= plateau_start_wall:
        hb.sim_stall_s = float(last_wall - plateau_start_wall)


@dataclass
class Heartbeat:
    path: str | None = None
    samples: list[tuple[int, float]] = field(default_factory=list)  # (wall_uptime_s, sim_ns)
    wall_paced: bool = True
    age_s: float | None = None  # 最后一条心跳距今（基于文件 mtime）
    sim_stall_s: float | None = None  # 尾部 sim_ns 未推进的墙钟时长（检测 0-delay 死循环）
    rate_ns_per_s: float | None = None
    recent_rate_ns_per_s: float | None = None

    @property
    def last_sim_ns(self) -> float | None:
        return self.samples[-1][1] if self.samples else None


@dataclass
class Report:
    run_dir: str | None = None
    log_file: str | None = None
    job_id: str | None = None
    lsf_state: str | None = None
    lsf_exit_reason: str | None = None
    verdict: str = "UNKNOWN"
    reason: str = ""
    exit_code: int = 6
    actions: list[str] = field(default_factory=list)
    suspect_reasons: list[str] = field(default_factory=list)
    heartbeat: Heartbeat | None = None
    stdout_age_s: float | None = None
    stdout_size: int | None = None
    finished: bool = False
    pass_marker: str | None = None
    disk_quota: bool = False
    oom_killed: bool = False
    license_error: bool = False
    runlimit_killed: bool = False
    err_marker: str | None = None
    err_reason: str | None = None
    exit_status: str | None = None
    uvm_errors: int | None = None
    uvm_fatals: int | None = None
    eta_s: float | None = None
    taken_s: float | None = None


def run(cmd: list[str], timeout: int = 30) -> str:
    try:
        return subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=timeout,
            check=False,
        ).stdout
    except (subprocess.SubprocessError, OSError):
        return ""


def read_tail(path: Path, limit: int = 4_000_000) -> str:
    """读日志尾部；大日志也能快速扫描。"""
    try:
        size = path.stat().st_size
    except OSError:
        return ""
    with path.open("rb") as fh:
        if size > limit:
            fh.seek(size - limit)
        return fh.read().decode("utf-8", "replace")


def parse_heartbeat(path: Path) -> Heartbeat:
    hb = Heartbeat(path=str(path))
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return hb
    for line in text.splitlines():
        match = HB_LINE_RE.match(line)
        if match:
            sim_ns = parse_sim_ns(match.group(2))
            if sim_ns is not None:
                hb.samples.append((int(match.group(1)), sim_ns))
            continue
        match = HB_SIM_ONLY_RE.match(line)
        if match and match.group(1):
            sim_ns = parse_sim_ns(match.group(1))
            if sim_ns is not None:
                hb.wall_paced = False
                hb.samples.append((0, sim_ns))
    if hb.samples:
        try:
            hb.age_s = time.time() - path.stat().st_mtime
        except OSError:
            hb.age_s = None
        _compute_heartbeat_metrics(hb)
    return hb


def lsf_lookup(job_id: str) -> tuple[str | None, str | None, str]:
    """单次 bjobs 查询获取 (state, exit_reason, command)，避免折行并降低 LSF 负载。"""
    out = run(["bjobs", "-a", "-noheader", "-o", "stat exit_reason command delimiter='|'", job_id]).strip()
    if out and "|" in out:
        parts = out.split("|", 2)
        state = parts[0].strip() or None
        exit_reason = parts[1].strip() if len(parts) > 1 else ""
        if exit_reason in ("", "-"):
            exit_reason = None
        command = parts[2].strip() if len(parts) > 2 else ""
        return state, exit_reason, command

    # 兼容不支持 delimiter= 的老版 LSF
    st_out = run(["bjobs", "-a", "-noheader", "-o", "stat", job_id]).strip().split()
    state = st_out[0] if st_out else None
    cmd = run(["bjobs", "-a", "-noheader", "-o", "command", job_id]).strip()
    return state, None, cmd


def is_run_dir(path: Path) -> bool:
    """识别仿真运行目录：排除编译目录（VCOMP / simv.daidir）与 .lock，兼容任意项目命名。"""
    if not path.is_dir() or path.name.endswith(".lock"):
        return False
    upper_name = path.name.upper()
    if "VCOMP" in upper_name or upper_name.endswith(".DAIDIR"):
        return False
    return any(
        (path / name).exists()
        for name in ("stdout.log", "sim.log", "vcs.log", "heartbeat.log", "sim.sh")
    )


def find_log_file(run_dir: Path, preferred: str | None = None) -> Path:
    if preferred:
        return run_dir / preferred
    for name in DEFAULT_LOG_CANDIDATES:
        cand = run_dir / name
        if cand.is_file():
            return cand
    return run_dir / "stdout.log"


def resolve_dir_from_command(command: str, regression_root: Path) -> Path | None:
    suffix_match = re.search(r"--dir-suffix[= ]+(\S+)", command)
    if not suffix_match or not regression_root.is_dir():
        return None
    suffix = suffix_match.group(1).strip("\"'")
    candidates = [p for p in regression_root.glob(f"*/*{suffix}") if is_run_dir(p)]
    if not candidates:
        candidates = [p for p in regression_root.glob(f"*{suffix}") if is_run_dir(p)]
    candidates.sort(key=lambda p: find_log_file(p).stat().st_mtime if find_log_file(p).exists() else 0)
    return candidates[-1] if candidates else None


def resolve_dir_from_suffix(suffix: str, worktree: Path | None, regression_root: Path) -> Path | None:
    if not regression_root.is_dir():
        return None
    roots = [regression_root / worktree.name] if worktree else list(regression_root.iterdir())
    candidates: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        candidates += [p for p in root.glob(f"*{suffix}") if is_run_dir(p)]
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0] if candidates else None


STDOUT_HB_RE = re.compile(r"TEST_HEARTBEAT:\s*(?:wall=(\d+)\s+)?sim=([0-9.eE+-]+\s*[a-zA-Z]{1,2}|[0-9.eE+-]+)")


def parse_stdout_heartbeat(path: Path, text: str) -> Heartbeat:
    """heartbeat.log 缺失时的回退：从日志中的 `TEST_HEARTBEAT: wall=<uptime> sim=<time>` 解析。"""
    hb = Heartbeat(path=str(path))
    try:
        hb.age_s = time.time() - path.stat().st_mtime
    except OSError:
        hb.age_s = None
    for match in STDOUT_HB_RE.finditer(text):
        sim_ns = parse_sim_ns(match.group(2))
        if sim_ns is None:
            continue
        wall = int(match.group(1)) if match.group(1) else 0
        if not wall:
            hb.wall_paced = False
        hb.samples.append((wall, sim_ns))
    if hb.samples:
        _compute_heartbeat_metrics(hb)
    return hb


def classify(report: Report, args: argparse.Namespace) -> None:
    run_dir = Path(report.run_dir) if report.run_dir else None
    if run_dir is None or not run_dir.is_dir():
        if report.lsf_state in {"PEND", "PROV"}:
            report.verdict, report.exit_code = "QUEUED", 2
            report.reason = "LSF 仍在排队，尚未产生运行目录"
        elif report.lsf_state in {"RUN", "USUSP", "SSUSP", "PSUSP"}:
            report.verdict, report.exit_code = "WAITING_FOR_RUN_DIR", 2
            report.reason = "作业已开始，但运行目录还没落地（编译/建目录阶段）"
        else:
            report.verdict, report.exit_code = "NO_RUN_DIR", 6
            report.reason = "找不到运行目录（作业可能还没落地或目录名不匹配）"
        return

    log_path = find_log_file(run_dir, getattr(args, "log_name", None))
    report.log_file = str(log_path)
    tail = ""
    if log_path.is_file():
        report.stdout_age_s = time.time() - log_path.stat().st_mtime
        report.stdout_size = log_path.stat().st_size
        tail = read_tail(log_path)
        report.finished = bool(FINISH_RE.search(tail))
        for name, regex in UVM_SEV_RE.items():
            match = None
            for m in regex.finditer(tail):
                match = m
            if match:
                value = int(match.group(1))
                if name == "UVM_ERROR":
                    report.uvm_errors = value
                else:
                    report.uvm_fatals = value
        if HEARTBEAT_TIMEOUT_RE.search(tail):
            report.reason = "日志里已有 HEARTBEAT_TIMEOUT（看门狗判定过心跳停止）"
        report.disk_quota = bool(DISK_QUOTA_RE.search(tail))
        report.oom_killed = bool(OOM_RE.search(tail))
        report.license_error = bool(LICENSE_RE.search(tail))
        report.runlimit_killed = bool(RUNLIMIT_RE.search(tail))

    hb_path = run_dir / "heartbeat.log"
    if hb_path.is_file():
        report.heartbeat = parse_heartbeat(hb_path)
    elif tail:
        report.heartbeat = parse_stdout_heartbeat(log_path, tail)

    for marker, attr in (
        (Path(f"{log_path}.pass"), "pass_marker"),
        (Path(f"{log_path}.err"), "err_marker"),
    ):
        if marker.is_file():
            setattr(report, attr, str(marker))

    if report.err_marker:
        text = Path(report.err_marker).read_text(encoding="utf-8", errors="replace")
        if "Did not find finish" in text:
            report.err_reason = "日志里没有 $finish 签名"
        elif "Error found" in text:
            report.err_reason = "日志命中 error-pattern"
        else:
            report.err_reason = "check_test 判定失败"

    for status_file in sorted(run_dir.glob("exit.status")) + sorted(run_dir.glob("*.exit.status")):
        report.exit_status = status_file.read_text(encoding="utf-8", errors="replace").strip()
        break

    # 结合 exit.status 与 LSF exit_reason 识别 OOM / RUNLIMIT
    lsf_reason = report.lsf_exit_reason or ""
    if report.exit_status == "137" or "TERM_MEMLIMIT" in lsf_reason.upper():
        report.oom_killed = True
    if report.exit_status == "140" or "TERM_RUNLIMIT" in lsf_reason.upper():
        report.runlimit_killed = True

    stall_s = args.stall_s
    post_sim_s = args.post_sim_s
    startup_grace_s = args.startup_grace_s

    if report.pass_marker:
        # Anti-Fake-Pass：即使存在 .pass，也必须交叉核对日志一致性
        if log_path.is_file():
            if report.uvm_errors is not None and report.uvm_errors > 0:
                report.suspect_reasons.append(f"UVM_ERROR={report.uvm_errors}")
            if report.uvm_fatals is not None and report.uvm_fatals > 0:
                report.suspect_reasons.append(f"UVM_FATAL={report.uvm_fatals}")
            if report.disk_quota:
                report.suspect_reasons.append("disk_quota_error_in_log")
            if report.license_error:
                report.suspect_reasons.append("license_error_in_log")
            if not report.finished:
                report.suspect_reasons.append("missing_vcs_finish_signature")
        if report.suspect_reasons:
            report.verdict, report.exit_code = "SUSPECT_PASS", 8
            report.reason = f"存在 .pass 标记但与日志冲突（Fake Pass 风险）：{', '.join(report.suspect_reasons)}"
            report.actions.append("严禁当 PASS 采信：请用 dv-triage-debug / parse_vcs_log.py --strict 复核日志")
        else:
            report.verdict, report.exit_code = "PASSED", 0
            report.reason = "check_test 已写 .pass 且日志核验一致"
    elif report.err_marker:
        report.verdict, report.exit_code = "FAILED", 1
        report.reason = f"check_test 已写 .err：{report.err_reason}"
    elif report.disk_quota:
        report.verdict, report.exit_code = "DISK_QUOTA", 7
        report.reason = (
            "日志里有 VCS 文件写入失败（Disk quota exceeded / FILE_IO_NS）："
            "不是用例问题，先清理回归目录磁盘空间"
        )
    elif report.license_error:
        report.verdict, report.exit_code = "LICENSE_ERROR", 10
        report.reason = "VCS License 检出失败或掉线（非用例功能问题），核查 License 服务器后重跑"
    elif report.oom_killed:
        report.verdict, report.exit_code = "OOM_KILLED", 9
        report.reason = "仿真进程因内存超限被终止（TERM_MEMLIMIT / OOM / exit 137），检查内存泄漏或调高 LSF 内存限额"
    elif report.runlimit_killed:
        report.verdict, report.exit_code = "RUNLIMIT_KILLED", 3
        report.reason = "作业触及 LSF RUNLIMIT 被终止（TERM_RUNLIMIT / exit 140）"
    elif report.exit_status == "124" or (report.reason and "HEARTBEAT_TIMEOUT" in report.reason):
        report.verdict, report.exit_code = "KILLED_BY_WATCHDOG", 3
        report.reason = "看门狗以心跳超时终止（exit 124）"
    elif report.finished:
        stale = report.stdout_age_s if report.stdout_age_s is not None else 0.0
        if stale >= post_sim_s:
            report.verdict, report.exit_code = "POST_SIM_HANG", 4
            report.reason = (
                f"仿真已 $finish（日志 {int(stale)} s 未更新），"
                f"但没有 .pass/.err —— 卡在后处理（check_test/simv 退出）"
            )
        else:
            report.verdict, report.exit_code = "POST_SIM_PROCESSING", 2
            report.reason = f"仿真已 $finish，正在做后处理（{int(stale)} s）"
    elif report.lsf_state in {"EXIT", "DONE"}:
        report.verdict, report.exit_code = "LSF_EXITED_NO_RESULT", 5
        extra = f"（exit_reason={report.lsf_exit_reason}）" if report.lsf_exit_reason else ""
        report.reason = f"LSF 作业已结束，但既没有 .pass/.err，也没有 $finish 签名{extra}"
    elif (
        report.heartbeat
        and report.heartbeat.samples
        and report.heartbeat.wall_paced
        and report.heartbeat.sim_stall_s is not None
        and report.heartbeat.sim_stall_s >= stall_s
    ):
        report.verdict, report.exit_code = "STALLED", 3
        sim_txt = f"{report.heartbeat.last_sim_ns:,.3f} ns" if report.heartbeat.last_sim_ns is not None else "?"
        report.reason = (
            f"仿真时间停滞在 {sim_txt} 已持续 {int(report.heartbeat.sim_stall_s)} s"
            f"（阈值 {stall_s} s，疑似 0-delay delta 死循环）"
        )
    elif (
        report.heartbeat
        and report.heartbeat.samples
        and report.heartbeat.age_s is not None
        and report.heartbeat.age_s >= stall_s
    ):
        what = "心跳" if report.heartbeat.wall_paced else "心跳/日志 mtime"
        report.verdict, report.exit_code = "STALLED", 3
        report.reason = f"{what}已停止 {int(report.heartbeat.age_s)} s（阈值 {stall_s} s），仿真时间不再推进"
    elif report.heartbeat and report.heartbeat.samples:
        report.verdict, report.exit_code = "RUNNING", 2
        rate = report.heartbeat.recent_rate_ns_per_s or report.heartbeat.rate_ns_per_s
        report.reason = f"心跳正常（{int(report.heartbeat.age_s or 0)} s 前）"
        if rate and rate > 0 and args.expect_ns and report.heartbeat.last_sim_ns is not None:
            remain = args.expect_ns - report.heartbeat.last_sim_ns
            if remain > 0:
                report.eta_s = remain / rate
    elif (report.stdout_age_s is not None and report.stdout_age_s <= startup_grace_s) or args.lsf_state_hint:
        report.verdict, report.exit_code = "STARTING", 2
        report.reason = "还没有心跳（编译或早期 start-up），日志仍在更新"
    else:
        report.verdict, report.exit_code = "NO_OUTPUT", 6
        report.reason = f"{startup_grace_s} s 内既没有心跳也没有日志输出"

    if report.verdict in {"STALLED", "POST_SIM_HANG"}:
        if args.kill_on_stall if report.verdict == "STALLED" else args.kill_on_post_sim_hang:
            if not report.job_id:
                report.actions.append("未提供 --job，未执行 bkill（需人工 kill）")
            elif report.lsf_state in {"EXIT", "DONE", "UNKWN"}:
                report.actions.append(f"作业已 {report.lsf_state}，无需 bkill")
            else:
                run(["bkill", report.job_id])
                report.actions.append(f"已 bkill {report.job_id}")
        else:
            report.actions.append("未加 --kill-on-*，只报警不动手")
    if report.verdict == "POST_SIM_HANG" and report.uvm_errors == 0 and report.uvm_fatals == 0:
        report.actions.append(
            "日志 UVM_ERROR/UVM_FATAL=0：可以提取日志统计值，"
            "但按 Anti-Fake-Pass 口径不得当 PASS 证据（缺 .pass）"
        )


def print_report(report: Report, as_json: bool) -> None:
    if as_json:
        payload = asdict(report)
        payload["heartbeat"] = asdict(report.heartbeat) if report.heartbeat else None
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        return

    print(f"verdict   : {report.verdict}  (exit {report.exit_code})")
    print(f"reason    : {report.reason}")
    if report.job_id:
        er = f" exit_reason={report.lsf_exit_reason}" if report.lsf_exit_reason else ""
        print(f"lsf       : job {report.job_id} state={report.lsf_state or '?'}{er}")
    if report.run_dir:
        print(f"run dir   : {report.run_dir}")
    if report.heartbeat and report.heartbeat.samples:
        hb = report.heartbeat
        sim_txt = f"{hb.last_sim_ns:,.0f} ns" if hb.last_sim_ns is not None else "-"
        pace = "" if hb.wall_paced else "（无墙钟列，按 mtime 判定）"
        stall_txt = f", flat={int(hb.sim_stall_s)} s" if hb.sim_stall_s and hb.sim_stall_s > 0 else ""
        print(
            f"heartbeat : {len(hb.samples)} samples, last {int(hb.age_s or 0)} s ago, "
            f"sim={sim_txt}{stall_txt}{pace}"
        )
        if hb.rate_ns_per_s:
            print(
                f"rate      : {hb.rate_ns_per_s / 1e3:,.3f} us/s avg"
                + (
                    f" / {hb.recent_rate_ns_per_s / 1e3:,.3f} us/s recent"
                    if hb.recent_rate_ns_per_s
                    else ""
                )
            )
    if report.eta_s:
        print(f"eta       : {report.eta_s / 3600:,.2f} h (按 --expect-ns 线性外推)")
    if report.stdout_age_s is not None:
        print(
            f"stdout    : {report.stdout_size:,} B, {int(report.stdout_age_s)} s 前更新, "
            f"finished={report.finished}"
        )
    if report.uvm_errors is not None or report.uvm_fatals is not None:
        print(f"uvm       : UVM_ERROR={report.uvm_errors} UVM_FATAL={report.uvm_fatals}")
    if report.pass_marker:
        print(f"marker    : {report.pass_marker}")
    if report.err_marker:
        print(f"marker    : {report.err_marker} ({report.err_reason})")
    for action in report.actions:
        print(f"action    : {action}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VCS 仿真心跳监视器（只读 + 可选 bkill）")
    parser.add_argument("--dir", help="运行目录（含 stdout.log/sim.log/heartbeat.log）")
    parser.add_argument("--log-name", default=None, help="指定主日志文件名（默认自动探测 stdout.log/sim.log/vcs.log）")
    parser.add_argument("--job", help="LSF job id")
    parser.add_argument("--suffix", help="运行目录的 --dir-suffix（如 _run4）")
    parser.add_argument("--worktree", help="worktree 路径，用于把 regression 根定位到 <regression_root>/<worktree 名>")
    parser.add_argument(
        "--regression-root",
        default=f"{os.environ.get('SIMRESULTS', '/nfs/regression').rstrip('/')}/{os.environ.get('USER', '')}",
        help="回归根目录（默认 $SIMRESULTS/$USER 或 /nfs/regression/$USER）",
    )
    parser.add_argument(
        "--stall-s",
        type=int,
        default=DEFAULT_STALL_S,
        help=f"心跳停止或 sim_time 停滞多久判卡死（默认 {DEFAULT_STALL_S} s）",
    )
    parser.add_argument(
        "--post-sim-s",
        type=int,
        default=DEFAULT_POST_SIM_S,
        help=f"$finish 后多久没出 .pass/.err 判后处理挂住（默认 {DEFAULT_POST_SIM_S} s）",
    )
    parser.add_argument(
        "--startup-grace-s",
        type=int,
        default=DEFAULT_STARTUP_GRACE_S,
        help=f"无心跳/无输出宽限（默认 {DEFAULT_STARTUP_GRACE_S} s）",
    )
    parser.add_argument("--expect-ns", type=float, help="预期仿真终点（ns），给了就外推 ETA")
    parser.add_argument("--watch", action="store_true", help="周期性复查")
    parser.add_argument("--interval", type=int, default=300, help="--watch 的周期秒数（默认 300）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--kill-on-stall", action="store_true", help="判 STALLED 时 bkill")
    parser.add_argument("--kill-on-post-sim-hang", action="store_true", help="判 POST_SIM_HANG 时 bkill")
    args = parser.parse_args(argv)

    if not any([args.dir, args.job, args.suffix]):
        parser.error("至少给 --dir / --job / --suffix 之一")

    regression_root = Path(args.regression_root)
    worktree = Path(args.worktree).resolve() if args.worktree else None

    while True:
        report = Report(job_id=args.job)
        if args.job:
            state, exit_reason, cmd = lsf_lookup(args.job)
            report.lsf_state = state
            report.lsf_exit_reason = exit_reason
            if not args.dir and not args.suffix:
                found = resolve_dir_from_command(cmd, regression_root)
                report.run_dir = str(found) if found else None
        if args.dir:
            report.run_dir = str(Path(args.dir).resolve())
        if not report.run_dir and args.suffix:
            found = resolve_dir_from_suffix(args.suffix, worktree, regression_root)
            report.run_dir = str(found) if found else None

        args.lsf_state_hint = bool(args.job and report.lsf_state == "RUN")
        classify(report, args)
        print_report(report, args.json)

        if not args.watch or report.exit_code != 2:
            return report.exit_code
        print(f"--- {time.strftime('%H:%M:%S')} 下一轮 {args.interval}s 后 ---", flush=True)
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
