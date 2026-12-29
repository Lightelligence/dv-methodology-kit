---
name: reset-release-settle-check
description: >
  排查“复位释放/激励端口时序太紧”导致的 gatesim/GLS 独有的初始化故障与激励竞争：
  从 log/波形量出 rstn 释放到第一次 SPI/QSPI/APB/外设激励的时钟周期数，核对 gatesim
  快跑选项（如 `+SKIP_DPLL_LOCK`）压缩复位是否让激励落在复位刚释放窗口内，并系统检查
  激励端口（复位、时钟、片选、SCLK、数据、force 时序）的 setup/hold 与沿相位。
  当 gatesim 用例失败而 RTL 通过、外设 bring-up 后读写返回 0/卡死、需要核对 DV reset
  gating 或排查激励端口时序竞争时使用。
---

# 复位释放与激励端口时序检查（gatesim/GLS 优先）

用于 gatesim/GLS 失败但同 seed RTL 通过、且故障出现在 `dut_init` / 外设 bring-up 之后的场景。
本质是**激励端口的时序竞争**：DUT 在复位释放或采样沿附近收到激励，内部寄存器/FSM 误采样进入坏状态，导致后续读回返回 0 或总线挂死。

## 何时怀疑此类根因

- gatesim 确定性失败，同 test/seed 的 RTL 仿真通过；
- 失败点往往不在第一笔事务，而是在首次 bring-up 访问（如时钟分频切换、复位释放、模式配置）之后的读写比对；
- gatesim 使用了加速初始化 plusargs（如 `+SKIP_DPLL_LOCK`、缩短复位脉宽）压扁了原本 RTL 中被 PLL 锁定自然覆盖的复位流水线时间；
- 日志或波形显示目标域 `rstn` 释放时刻与第一笔外设激励（如 `CS_N` 下降、`SCLK` 首沿、`PSEL` 拉高）间隔为 0~几个 cycle。

## 核查步骤

1. **锁定精确 run / 网表 / 日志**（不按 `latest` 或 mtime 猜）：
   - 核对运行目录的 `stdout.log`、`rerun.sh` / `sim.sh`（plusargs、seed、netlist/VCOMP 版本）。
2. **量出复位释放到首笔事务的时间间隔**：
   - 在 `stdout.log` 中提取目标域 reset release、settle、初始化完成、首笔外设访问和首错时间戳。
   - 若 release 与首笔事务时间戳几乎重合（0~数个 cycle），高度可疑。
3. **系统核查产生激励的所有端口**：
   - 列出激励源、端口信号、目标域时钟与同步复位（例如 QSPI/SPI 的 `CLK`/`CS_N`/`MOSI`/`Q*`、APB 的 `PSEL`/`PENABLE`/`PADDR`/`PWDATA`/`PRESETN`、时钟切换、以及 `uvm_hdl_force`/`release`）。
   - 逐项检查：
     - **复位释放 → 首笔激励**：按目标域时钟计数，确保落在显式 settle 窗口之后；释放瞬间不得有片选/时钟/数据边沿。
     - **控制与时钟沿关系**：如 `CS_N` 下降到首 `SCLK` 沿的 setup、末 `SCLK` 沿到 `CS_N` 上升的 hold，不得同 timestamp。
     - **数据端口 setup/hold**：考虑 gatesim 单元延迟/SDF，数据变化与采样沿不得同 delta；多线接口（如 QSPI Q0..Q3）无 lane skew。
     - **时钟切换/分频**：目标域时钟在复位释放前已稳定；时钟源/分频切换不与事务或复位释放重叠。
     - **同步器延迟**：有 2-flop/多级同步器的输入，脉宽/保持时间需远大于同步延迟（bit-bang 按 DUT 域时钟计数）。
     - **force/release 时序**：避开 DUT 采样沿和 reset 释放点；严禁 force 被网表折叠的内部 reset 网络（易产生 X）。
     - **同 timestamp 判据**：任意两个关键事件（reset release、时钟沿、片选沿、数据变化、VIP drive）落在同一仿真时间戳即视为可疑，必须用更高精度或波形确认先后。
4. **用波形 (`xverif`) 精确量取边沿差值**：
   - 按 [xverif 插件接入说明](../../integrations/xverif.md)核实会话，用 `value.at` / `signal.changes` 量出 `rstn` 上升沿 → 控制沿 → 时钟首沿 → 数据沿 → 结束沿的精确时间差，并与日志交叉印证。
   - 同步扫描日志中的时序/SDF 违例（`Timing violation`、`$setuphold`、glitch）。
5. **列出 RTL vs gatesim 的全部差异项**：
   - 复位保持周期（如 gatesim 压缩 vs RTL 随机）、PLL 锁定等待是否被跳过、时钟源（bypass/ref_clk vs PLL div）、`--xprop`、网表复位极性或 scan-mux。
6. **确认换算间隔所用的时钟**：
   - gatesim 网表中某些内部/空连探测时钟可能不翻转，换算 settle 周期时确认所选 TB/参考时钟确实在翻转。
7. **核查 DV gating 是否真正等待了 settle**：
   - 仅轮询 `rstn === 1'b1` 只能保证“不早于释放”（gap = 0），必须在 release 后显式等待足够的目标域时钟周期（例如 50–100 cycles）并打印 release / settled 时间戳证据。
8. **受控实验验证修复**：
   - 对比 `settle=0`（复现失败）与 `settle=N`（通过）在同一网表下的 log/波形，确认首笔激励满足全部端口时序约束。

## 常见陷阱

- **不要用 `force` 拉 DUT 内部 reset**：综合/PD 网表可能折叠或重命名复位网络，force 易产生 `X` 污染整个时钟域。
- **不要在 `apply_reset` 之前加 `#delay` 当修复**：那只推迟复位施加，未拉开“释放 → 首笔访问”的间隔。
- **不要只看报错时刻**：报错可能在 `dut_init` 后几十 us 才显现，必须回溯到初始化阶段的第一笔外设访问。
- **不要过早下网表结构断路结论**：扁平化网表端口名易造成误读，务必先做 settle 受控对比实验再判断是否为结构缺陷（结构核查配合 `netlist-structural-check`）。

## 审查清单（新增/修改外设激励 sequence 时）

- [ ] 驱动前等待目标域 reset 释放并留出显式 settle 窗口（按域时钟 cycle 计数）
- [ ] 首笔控制/时钟/数据沿与 reset 释放不同刻且间隔充足
- [ ] 控制、时钟、数据满足 setup/hold（含 SDF/单元延迟）且多线无 skew
- [ ] 时钟源/分频切换不与事务或 reset 释放重叠
- [ ] `force`/`release` 避开 DUT 采样沿，且不 force 网表内部 reset
- [ ] monitor/checker 在稳定沿采样，不与 driver/DUT 同 delta 竞争
- [ ] 日志或断言记录 release、settle、首笔激励时间戳，便于复核
- [ ] RTL 与 gatesim 差异项（复位脉宽、PLL 跳过、时钟源、`--xprop`）已核对
