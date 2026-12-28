---
name: sim-heartbeat-monitor
description: >
  判定一个 VCS 仿真作业（或任意一次回归运行目录）现在是在正常跑、已经卡死、
  跑完但后处理挂住，还是已出 .pass/.err 结果，并给出处置建议与可选 bkill。
  当作业长时间 RUN、夜间回归超时、stdout.log 不再增长、$finish 之后迟迟没有
  .pass、或需要区分「慢」和「卡死」时使用。
---

# Simulation Heartbeat Monitor (`sim-heartbeat-monitor`)

只读检查 LSF 作业状态 + 运行目录文件（心跳日志、stdout mtime、`.pass`/`.err`），回答核心问题：**这个作业还能不能自己结束？**
不占 license、不连仿真进程、不改任何源码；仅在显式传入 `--kill-on-stall` / `--kill-on-post-sim-hang` 时才执行 `bkill`。

依赖：Python >= 3.7（若系统默认 `/usr/bin/python3` 为 3.6，先激活项目环境如 `source env/digital_env.sh` 或用 `PYTHON=<path>` 指定解释器）。

## 常用命令

```bash
S="${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/sim-heartbeat-monitor/scripts/sim_watch.py"

python3 "$S" --job <job_id>                                       # 通过 LSF job 反查运行目录
python3 "$S" --dir <regression_root>/<worktree>/<run_dir>         # 离线复查已知运行目录
python3 "$S" --suffix <dir_suffix> --worktree <worktree_path>     # 按 suffix 定位运行目录
python3 "$S" --job <job_id> --watch --interval 300 --expect-ns <N> # 周期追踪并外推 ETA
python3 "$S" --dir <run_dir> --json                               # 输出结构化 JSON
```

`--watch` 遇到终态（`PASSED`/`FAILED`/`STALLED`/`POST_SIM_HANG`/`DISK_QUOTA`/`LSF_EXITED_NO_RESULT`/`NO_OUTPUT`/`NO_RUN_DIR`）自动退出；仅在 `RUNNING`/`STARTING`/`QUEUED`/`WAITING_FOR_RUN_DIR`/`POST_SIM_PROCESSING` 时继续轮询。

## 判定表

| verdict | exit | 含义 | 处置建议 |
| :--- | :---: | :--- | :--- |
| `PASSED` | 0 | 存在 `stdout.log.pass`（后处理已确认 `$finish` 且无错误模式） | 可作为 PASS 证据 |
| `FAILED` | 1 | 存在 `stdout.log.err` | 交给 `dv-triage-debug` / `parse_vcs_log.py` 提取首错 |
| `RUNNING` | 2 | 心跳在 `--stall-s` 内且仿真时间推进 | 继续等待；给 `--expect-ns` 可看 ETA |
| `STARTING` | 2 | 尚无心跳但日志在 `--startup-grace-s` 内更新 | 编译/启动阶段，别误杀 |
| `QUEUED` | 2 | LSF `PEND`/`PROV` | 等待调度 |
| `WAITING_FOR_RUN_DIR` | 2 | 作业已 RUN 但运行目录未落地 | 等待编译/目录初始化 |
| `POST_SIM_PROCESSING` | 2 | 已 `$finish`，仍在 `--post-sim-s` 宽限内 | 正常后处理，再等一轮 |
| `POST_SIM_HANG` | 4 | 已 `$finish`，超过 `--post-sim-s`（默认 120s）仍无 `.pass/.err` 且日志停写 | 后处理或 `simv` 退出卡死；先记录日志数据，再决定 `bkill` |
| `STALLED` | 3 | 心跳停滞超过 `--stall-s`（默认 1800s）且无 `$finish` | 真卡死；确认后 `--kill-on-stall` 或 `bkill` |
| `KILLED_BY_WATCHDOG` | 3 | `exit.status=124` 或日志含 `HEARTBEAT_TIMEOUT` | 看门狗已终止，查卡死原因 |
| `DISK_QUOTA` | 7 | 日志命中 `Disk quota exceeded` / `FILE_IO_NS` / `No space left` | 非用例问题：先清理回归盘空间再重跑 |
| `LSF_EXITED_NO_RESULT` | 5 | LSF 已 `EXIT`/`DONE`，无 `.pass/.err` 且无 `$finish` | 编译/启动/环境异常，查 stderr 与 LSF 输出 |
| `NO_OUTPUT` | 6 | 超过 `--startup-grace-s` 无心跳也无日志更新 | 核查作业是否卡启动 |
| `NO_RUN_DIR` | 6 | 找不到运行目录 | 改用 `--dir` 显式指定 |

## 心跳机制与硬规则

- **心跳来源**：`heartbeat.log`（每 `HB_PERIOD_S` 墙钟秒记录 `<uptime> <sim_time>`）；缺失时自动回退到 `stdout.log` 尾部的 `TEST_HEARTBEAT:` 行及文件 mtime。
- **默认阈值**：`--stall-s 1800`、`--post-sim-s 120`、`--startup-grace-s 2700`、`--regression-root` 默认取 `$SIMRESULTS/$USER`（未设置时回退 `/nfs/regression/$USER`）。
- **缺 `.pass` 不算 PASS 证据**：看到 `$finish` 和 `UVM_ERROR=0` 仅证明仿真本体结束；若处于 `POST_SIM_HANG` 可提取统计值，但必须标注“无 `.pass` 标记，不作 PASS 证据”。
- **默认只读不杀作业**：仅在工程师确认释放槽位时才传 `--kill-on-stall` / `--kill-on-post-sim-hang`。
- **区分「慢」与「卡死」**：只要心跳持续推进且 `--expect-ns` 外推 ETA 合理，属于慢而非卡死。

## 批量巡检在跑作业

```bash
S="${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/sim-heartbeat-monitor/scripts/sim_watch.py"
for j in $(bjobs -u "$USER" -noheader -o "jobid stat" | awk '$2=="RUN"{print $1}'); do
  printf '== %s\n' "$j"
  python3 "$S" --job "$j" | sed -n '1,2p'
done
```

## 与其它 Skill 的边界

- 实时介入运行中仿真（UCLI 断点/变量）：用 `xsimdebug`。
- 失败日志首错与波形反推：用 `dv-triage-debug` + `xverif`。
- 验证脚本自身回归：`bash "${PLUGIN_ROOT:-/nfs/workspace/XinAnRiver/lwang/dv-methodology-kit}/skills/sim-heartbeat-monitor/scripts/selftest.sh"`。
