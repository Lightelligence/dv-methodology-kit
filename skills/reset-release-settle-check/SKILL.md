---
name: reset-release-settle-check
description: >
  排查与预防复位释放、跨时钟域同步复位及运行中复位恢复引发的 VCS RTL/GLS 激励竞争：
  使用确定性日志分析脚本 (`scripts/check_reset_timing.py`) 自动量出 reset assert/release 到首笔激励的
  时间与周期数、对比 RTL vs GLS 加速 plusargs（如 `+SKIP_DPLL_LOCK`）并关联 `$recovery`/`$removal`/
  `$setuphold` 违例；系统核查多域复位释放、外设端口时序、on-the-fly reset 恢复与 Anti-Fake-Pass 归属判定。
  当 VCS GLS 失败而 RTL 通过、外设 bring-up 或软/热复位恢复后读写返回 0/卡死、或评审新增/修改复位与激励
  sequence 时使用。
---

# 复位释放与激励端口时序检查（VCS RTL & GLS）

面向 **VCS RTL 与 GLS（0-delay / SDF）** 中与复位释放、跨时钟域同步释放、激励端口沿竞争及运行中软/热复位恢复相关的排障与防回归检查。
本质往往是**激励落在复位释放或采样沿脆弱窗口内**（DUT 误采样进入坏状态或 SDF notifier 翻出 `X`），或**加速选项压扁了最慢时钟域所需的最小复位脉宽**。

> **核心纪律（Anti-Fake-Pass）**：
> - **严禁**未经归属判定就靠在 TB 里盲加 `#delay` 把真 RTL 复位同步器/握手 bug 掩盖成假通过；
> - **严禁**用全局 `+notimingcheck`/`+nospecify` 或 `uvm_hdl_force` 强绑 DUT 内部复位/X 态换取通过。

## 适用场景

- **冷复位 Bring-up 竞争**：GLS 确定性失败而同 seed RTL 通过；失败常发生在首次外设/总线配置（SPI/QSPI/APB/AXI/PLL 分频切换）之后的读回比对；
- **加速选项压缩复位**：GLS 使用 `+SKIP_DPLL_LOCK`、`+FAST_*`、`+SHORT_RST*` 等压扁了原本被 PLL 锁定自然覆盖的复位流水线时间，甚至压短到低于最慢时钟域同步器脉宽；
- **多复位域 / 跨时钟域同步释放错位**：TB 仅等了快域（如 `sys_clk`/`apb_clk`）`rstn === 1`，下游慢域（如分频域 / `ref_clk` / 2-flop 同步器）尚未完成同步释放；
- **运行中复位恢复（On-the-fly Warm/Soft Reset）**：带载中途施加软/热复位后，in-flight 事务未排空、UVM RAL/Scoreboard 复位时机错位或恢复后首笔事务贴着释放沿；
- **端口同 Delta / `$recovery` / `$removal` / `$setuphold` 竞争**：Driver 用阻塞赋值或 0-delay 驱动导致与 GLS 单元延迟/采样沿重叠。

---

## 核查步骤

### Step 1：锁定精确 Run 并运行确定性日志分析（`scripts/check_reset_timing.py`）

不按 `latest` 或 mtime 猜目录，先确认精确运行目录的 `stdout.log`、`sim.sh`/`rerun.sh`（plusargs、seed、netlist/SDF 版本），然后执行只读分析脚本（纯 Python 3 stdlib，零临时文件）：

```sh
# 单日志分析（提供目标域最慢时钟周期 --clk-period-ns 换算 cycle 数）
python3 skills/reset-release-settle-check/scripts/check_reset_timing.py \
  --log "$GLS_RUN/stdout.log" \
  --clk-period-ns 10.0 \
  --min-settle-cycles 16 \
  --strict

# RTL vs GLS 双日志对比（自动 diff 加速 plusargs、settle 间隔与 SDF 违例）
python3 skills/reset-release-settle-check/scripts/check_reset_timing.py \
  --rtl-log "$RTL_RUN/stdout.log" \
  --gls-log "$GLS_RUN/stdout.log" \
  --clk-period-ns 10.0 \
  --strict
```

重点核对输出的 4 类信号：
1. `rtl_vs_gls_diff.gls_only_acceleration_plusargs`：GLS 是否独有 `+SKIP_DPLL_LOCK` / `+FAST_*` / `+SHORT_RST*`；
2. `timing_gaps`：`reset_pulse_cycles` 是否满足最慢时钟域同步器要求，`release_to_first_tx_ns` 是否存在 `zero_timestamp_collision` 或 `insufficient_settle_cycles`；
3. `timing_violations.near_reset_release_count`：复位释放窗口附近是否爆发 `$recovery` / `$removal` / `$recrem` / `$setuphold` 违例；
4. `flags`：是否触发 `dangerous_gls_bypass`（`+notimingcheck`/`+nospecify`）或 `hdl_force_detected`。

若项目日志关键字不同，可用 `--assert-re` / `--release-re` / `--settle-re` / `--first-tx-re` 显式覆盖。

### Step 2：系统核查所有复位域与激励端口

1. **多复位域与时钟确认**：
   - 列出涉及的全部时钟域（快域 + 慢域 + 分频/切换域）及其各自同步复位信号；
   - 确认换算 settle 周期所用的时钟在 GLS 网表中确实在翻转（警惕空连/未起振的探测时钟）；
   - 确认时钟源/分频切换不与复位释放或首笔事务重叠。
2. **激励端口边沿与 Setup/Hold 核查**：
   - **复位释放 → 首笔激励**：所有相关域均已释放且走满显式 settle 周期；释放瞬间不得有片选/时钟/数据沿；
   - **控制与时钟沿**：如 `CS_N` 下降到首 `SCLK` 沿的 setup、末 `SCLK` 沿到 `CS_N` 上升的 hold，不得同 timestamp；
   - **数据与多线接口**：考虑 GLS 单元延迟/SDF，Driver 应通过 `clocking` block / NBA 驱动（避免同 delta 竞争），多线接口（如 QSPI Q0..Q3）无 lane skew；
   - **同 timestamp 判据**：任意两个关键事件（reset release、时钟沿、片选沿、数据变化、VIP drive、`force`/`release`）落在同一仿真时间戳即视为高度可疑，必须用波形确认精确先后。
3. **On-the-fly（运行中）软/热复位恢复专项**：
   - 核查复位施加期间 sequencer/driver 是否正确停发/排空 in-flight 事务；
   - 核查 `reg_model.reset(...)`、Scoreboard 队列清理与 Coverage/SVA `disable iff (!sync_rst_n)` 是否与 DUT 实际复位窗口对齐（兼容 UVM-1.2 及更高 IEEE 1800.2 版本，写法见 `references/reset-timing-patterns.md`）。

### Step 3：用波形（`xverif`）精确量取边沿差值

按 [xverif 插件接入说明](../../integrations/xverif.md) 核实会话，用 `value.at` / `signal.changes` 量出：
- 各时钟域 `rst_n` 释放沿（特别是**最慢域同步复位**释放沿）→ 控制沿 → 时钟首沿 → 数据沿 → 结束沿的精确时间差；
- 对照 Step 1 日志中的 `$recovery` / `$removal` / `$setuphold` 违例时间戳，确认首个 `X` 或坏状态是否由该边沿触发。

### Step 4：受控对比实验 + DV vs. RTL 归属判定（关键防假通过）

1. 先做受控对比（同网表、同 seed）：对比 `settle=0`（复现失败）与 `settle=N`（通过）的 log 与波形；
2. **必须对照 `references/reset-timing-patterns.md §1` 归属矩阵判定根因**：
   - 若 Spec 明确要求复位后等待 `N` cycles、或 TB 仅等快域未等慢域、或 Driver 阻塞赋值导致同 delta 竞争 → **DV TB 缺陷**，按域时钟计数显式等待 settle 并改用 clocking block；
   - 若 Spec 规定轮询 `reset_done`/`ready` 即可访问、或软复位期间 RTL 同步器/握手过早置位 → **真 RTL Bug**，绝不允许靠 TB 偷加 `#delay` 绕过；
   - 若仅同步器首级 flop 报 `$recovery`/`$removal`，经设计确认后仅对该首级实例配置受审 `tcheck_file`（禁止对功能 flop 豁免或全局 `+notimingcheck`）；
   - 若怀疑网表复位极性、无复位 flop 或 `SE` 约束脱节，转交 `netlist-structural-check` 核查。

---

## 常见陷阱

- **不要用 `uvm_hdl_force` 拉 DUT 内部 reset**：综合/PD 网表可能折叠或重命名复位网络，force 易产生 `X` 污染整个时钟域，且属于 Fake Pass 风险。
- **不要在 `apply_reset` 之前加 `#delay` 当修复**：那只推迟复位施加，未拉开“释放 → 首笔访问”的间隔。
- **不要只等 `rstn === 1'b1`**：那只能保证“不早于释放”（gap = 0），对 2-flop 同步器和慢时钟域完全不够。
- **不要只看报错时刻**：报错可能在 `dut_init` 或软复位恢复后几十 us 才显现，必须回溯到释放后的第一笔访问。
- **不要过早下网表结构断路结论**：扁平化网表端口名易造成误读，先跑 `check_reset_timing.py` 和受控 settle 实验，再决定是否联动 `netlist-structural-check`。

---

## 审查清单（新增/修改复位或激励 Sequence 时）

- [ ] 驱动前等待**所有相关时钟域（含最慢域）**同步复位释放，并按域时钟 cycle 显式计满 settle 窗口
- [ ] 首笔控制/时钟/数据沿与复位释放不同刻且间隔充足（`check_reset_timing.py --strict` 无告警）
- [ ] Driver 使用 `clocking` block / NBA 驱动，控制/时钟/数据满足 setup/hold（含 SDF/单元延迟）且多线无 skew
- [ ] 加速 plusargs（如 `+SKIP_DPLL_LOCK`）未将复位脉宽压短到低于最慢时钟域同步器最小周期数
- [ ] 时钟源/分频切换不与事务或复位释放重叠
- [ ] On-the-fly 软/热复位时，Sequencer、Scoreboard、RAL (`reset()`) 与 SVA `disable iff` 同步清理且无假报/漏报
- [ ] 未用全局 `+notimingcheck`/`+nospecify` 或非法内部 `force` 掩盖时序问题；归属判定确认非真 RTL Bug
- [ ] 日志或 SVA 记录 release、settle、首笔激励时间戳，便于自动化复核
