---
name: eda-env
description: >-
  Bootstrap and verify the RHEL/LSF EDA shell environment in a checkout or worktree
  (checking `PROJ_DIR` alignment, `VCS_HOME`/`VERDI_HOME`, `$SIMRESULTS` disk space,
  and `XVERIF_MCP_BACKEND=lsf` via `scripts/check_eda_env.py`) and run license-consuming
  EDA tools (vcs, vlogan, simv, verdi, urg, vcf) strictly under the licensed LSF queue
  with proper resource limits and no double-submission. Use when entering a new worktree,
  when an EDA tool is 'command not found', before invoking licensed EDA commands, or when
  diagnosing `No license key` / `Disk quota exceeded` failures.
---

# EDA Environment & LSF Execution Mechanics (`eda-env`)

RHEL/LSF 环境下 ASIC DV 工作区的环境初始化、只读体检与 LSF 作业提交规范。项目级默认值（环境脚本、队列名、内存/核数限额）从芯片项目仓库内的 `.dv-kit/profile.json`（模板见 `templates/project_profile.example.json`）读取，不在插件中硬编码任何具体项目。

---

## Step 0：零 License 一键环境体检（先查再跑）

进入新 worktree、遇到 `command not found` / `No license key` / `Disk quota exceeded`、或怀疑环境变量错位时，先执行只读体检脚本（纯 Python 3 stdlib，不调用任何 EDA 工具、不消耗 license）：

```sh
python3 "${DV_KIT_ROOT:-${PLUGIN_ROOT:-.}}/skills/eda-env/scripts/check_eda_env.py" \
  --cwd . \
  --profile .dv-kit/profile.json \
  --require-xverif-lsf \
  --strict
```

重点检查 5 项高频坑：
1. **Worktree `PROJ_DIR` 错位**：切换 git worktree 后忘记重新 `source` 环境脚本导致 `$PROJ_DIR != git rev-parse --show-toplevel`（`proj_dir_mismatch`）；
2. **Python 版本**：要求 `>= 3.7`（避免落回系统旧版 `/usr/bin/python3` 3.6）；
3. **EDA 路径**：`VCS_HOME`、`VERDI_HOME`、`VC_STATIC_HOME`、`SIMRESULTS` 与 `PATH` 工具是否就绪；
4. **`xverif` MCP LSF 放置**：`XVERIF_MCP_BACKEND=lsf` 与 `XVERIF_LSF_SESSION_QUEUE=<queue>`；
5. **共享存储空间与 `/tmp` 陷阱**：检查 `$SIMRESULTS` / 目标输出目录可用空间（默认 `< 5 GB` 告警）以及是否误落在登录节点 `/tmp`。

---

## Step 1：初始化 Worktree 环境（注意 Agent 非持久子 Shell！）

在项目根目录执行项目环境脚本（如 `env/digital_env.sh` 或 `.dv-kit/profile.json` 中配置的 `env_script`）：

```sh
source env/digital_env.sh
```

### 两条关键环境铁律
1. **AI Agent 子 Shell 不持久化**：Coding Agent 每次命令调用都是全新子 shell，单独跑一次 `source env/digital_env.sh` **不会在下一条命令生效**。凡依赖 EDA 环境的命令必须在**同一条命令内**串行执行：
   ```sh
   source env/digital_env.sh && <command>
   ```
2. **`xverif` 环境变量必须注入到 Agent Host 父进程**：`XVERIF_MCP_BACKEND=lsf` 与 `XVERIF_LSF_SESSION_QUEUE=<queue>` 必须在启动 Agent Host 之前就 `export`（或在 plugin 进程环境配置好），否则 `xverif` MCP 默认在登录节点本地直跑 Verdi/NPI。

---

## Step 2：License 工具必走受权 LSF 队列（附资源限额与防双提）

EDA License 仅在受权计算队列（默认 `syn`，详见 `profile.json` `lsf.queue`）可见。**严禁**在登录节点直跑消耗 license 的 EDA 工具，也不要投递到无 license 队列（`interactive`/`sim` 会报 `No license key`）。

### 2.1 先判断是否已在计算节点，杜绝嵌套与双提
- **已在计算节点**：若 `$LSB_JOBID` 已设置（如已在 `bsub -Is` 交互计算会话中），**不要再嵌套 `bsub`**。
- **禁止双提（Double-Submission）**：凡本身已内置 `bsub` 调度的项目 wrapper 或 `XVERIF_MCP_BACKEND=lsf` 的 MCP 调用，严禁外面再包一层 `bsub`。

### 2.2 标准提交范式（显式核数 / 内存 / 时限 / 共享盘日志）

核数与内存限额参照项目 `profile.json`（示例：编译 `8 slots / 32G`，仿真 `4 slots / 16G / 4h`）：

| 工具类别 | 工具 | 批处理提交范式 | 交互 / GUI |
| :--- | :--- | :--- | :--- |
| **DV 主力（VCS/Verdi/URG）** | `vcs` / `vlogan` | `bsub -q syn -n 8 -R "rusage[mem=32000]" -W 4:00 -oo "$SIMRESULTS/comp.log" vcs ...` | `bsub -Is -q syn -n 8 -R "rusage[mem=32000]" ...` |
| **DV 主力（仿真）** | `simv` | `bsub -q syn -n 4 -R "rusage[mem=16000]" -W 4:00 -oo "$SIMRESULTS/sim.log" ./simv ...` | `bsub -Is -q syn -n 4 -R "rusage[mem=16000]" ...` |
| **DV 主力（覆盖率/形式）** | `urg` / `vcf` | `bsub -q syn -n 4 -R "rusage[mem=16000]" -oo "$SIMRESULTS/urg.log" urg ...` | `bsub -Ip -q syn verdi ...` / `vcf ...` |
| **RTL/PD 关联（按需）** | `dc_shell` / `spyglass` | `bsub -q syn -n 8 -R "rusage[mem=32000]" ...` | `bsub -Ip -q syn ...` |

### 2.3 无害只读诊断命令（可在登录节点执行）
- 查队列状态与可用槽位：`bqueues syn`、`bhosts -w`
- 查本人在跑作业：`bjobs -u "$USER" -o "jobid stat queue slots mem run_time job_name"`
- 查共享回归盘空间与配额：`df -h "$SIMRESULTS"`、`quota -s`

---

## Step 3：强制存储、VCOMP 并发与权限红线

1. **严禁对 LSF 作业使用登录节点 `/tmp`**：计算节点看不到登录节点 `/tmp`；VDB、工作目录、cache、`-oo` 日志与报告必须使用共享 NFS 绝对路径。
2. **共享 VCOMP 并发安全**：有仿真在排队或运行时，严禁给共享 VCOMP 传 `--dir-suffix` 分叉 `<bench>__VCS_VCOMP`，严禁删除或重编正在被复用的 VCOMP。
3. **遵循 Check-Menu 与 `xverif` 分工**：本 skill 仅定义壳层与 LSF 机制；波形与 VDB 查询统一走独立安装的 `xverif` MCP 插件（通过 `Lightelligence/dv-plugins` 安装），严禁在未经工程师明确指令时自动发起仿真、回归、覆盖率合并、综合或 CDC 任务。
