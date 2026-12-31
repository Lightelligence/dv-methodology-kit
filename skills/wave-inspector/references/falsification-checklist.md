# 波形证伪与反作弊速查清单（Wave Falsification Checklist）

供 `wave-inspector` 在 **Step 1 拆解物理断言** 与 **Round 2 Devil's Advocate 红队复核** 时按场景逐项对照，专门捕捉“日志 PASS、波形假通过”的隐藏缺陷。

---

## 1. 按 DV 场景分类的必查物理断言与高频假 PASS 特征

### 1.1 数据通路与协议握手（AXI / CHI / UCIe / Ethernet / PCIe / FIFO）
- **推荐 `xverif` 原语**：`protocol.handshake.inspect`、`signal.changes`（窄窗 timeline）、`value.at`
- **必查物理断言**：
  1. 激励真实穿过 TB/VIP 边界进入 DUT 端口（`valid && ready` 真实握手，非单侧 `valid` 悬空）；
  2. 数据 beat 数、SOP/EOP、burst length、地址对齐与 payload 校验在 DUT 输入/输出两端均成立；
  3. 背压/流控场景下 `ready` 确实拉低并产生 stall 周期，且 stall 期间 `valid`/`payload` 保持稳定；
  4. 结束前 DUT 内部队列/信用/流水线已真实排空（非发完激励立刻 `$finish`）。
- **高频假 PASS 特征**：Scoreboard 期望队列为 0 直接通过；只发了 1 beat 或最小包长；背压开关未生效导致 `ready` 全程恒 1。

### 1.2 CSR 与中断（APB / AXI-Lite / RAL / Interrupt）
- **推荐 `xverif` 原语**：`signal.changes`（总线访问窗口）、`value.at`（写前/写后/复位后内部 flop）
- **必查物理断言**：
  1. Frontdoor 总线写读交易真实到达目标 CSR 模块（`psel && penable && pready` 且地址译码命中）；
  2. 写操作后，DUT 内部寄存器 flop 值确实改变（或 RO 字段确实拒绝改写、W1C 确实写 1 清零）；
  3. 中断测试中，中断源事件 → 中断状态寄存器置位 → 中断输出引脚拉高 → SW 写清除 → 引脚拉低，全链闭环。
- **高频假 PASS 特征**：读回值恰巧与复位值 0 一致而被漏判；`NO_REG_*` 静默跳过目标寄存器；只走 backdoor 没走真实总线路径。

### 1.3 错误注入与异常恢复（ECC / CRC / Parity / Timeout / Poison）
- **推荐 `xverif` 原语**：`signal.changes`（注错脉冲窗口 + 恢复后首笔干净流量窗口）
- **必查物理断言**：
  1. 错误脉冲/坏包确实进入 DUT 检测点（非在 TB 侧被过滤掉）；
  2. DUT 错误状态位、错误计数器、错误响应（如 `SLVERR`/`DECERR`）或中断按规格触发；
  3. 清除错误或完成恢复后，**后续干净流量**能正常通过且不再误报残留错误。
- **高频假 PASS 特征**：用例用 `uvm_report_catcher` 把预期的 `UVM_ERROR` 吞掉了，但根本没检查预期错误是否真的发生过（0 次触发也 PASS！）。

### 1.4 复位、低功耗与 GLS（POR / Soft Reset / Clock Gating / UPF）
- **推荐 `xverif` 原语**：`signal.changes`（复位释放沿 + settle 窗口）、`value.at`（复位前/中/后多信号对照）
- **必查物理断言**：
  1. 所有涉及时钟域（含最慢时钟域）同步复位释放后均经过合法 settle 窗口再出现首笔激励；
  2. 复位后关键状态机与寄存器回到规格值且无残留 `X`/`Z`；
  3. 低功耗进入/退出时，Isolation clamp、Clock Gating 关闭/恢复、Retention 保持值在波形上真实按序发生。
- **高频假 PASS 特征**：TB 用 `uvm_hdl_force` 强压内部复位/清 X 态；GLS 误开 `+notimingcheck`/`+nospecify` 掩盖时序违例；复位脉冲短于慢时钟域同步器周期。

### 1.5 多通道并行与性能门控（Multi-Lane / Contention / `dv-perf-review`）
- **推荐 `xverif` 原语**：批量 `value.at`（并行全通道采样）、`signal.changes`（窗口起止与突发重叠）
- **必查物理断言**：
  1. **全通道非空覆盖**：若测试点声称覆盖 `N` 个 lane/port/VC/initiator，**必须并行核查全部 `N` 路**，严禁只看 lane 0 放行；
  2. **真实并发重叠**：Contention 场景下多 initiator 必须在**同一时间窗内同时活跃**（而非串行轮流跑）；
  3. **稳态窗口与有效负载**：实测采样点确实落在 warmup 之后且负载达到协议要求（配合 `dv-perf-review` 反假通过核查）。

---

## 2. Round 2（Devil's Advocate 红队复核）专用追问清单

第 2 轮独立盲审切换为**证伪视角（假设该 PASS 不可信，寻找反证）**，必须逐项核查：

1. **漏路检查**：测试点覆盖的所有通道、方向（TX+RX）、优先级/VC、边界值（0 / max / wrap-around）是否都在波形中实测到？
2. **源码反作弊检查**：用只读检索核对 testcase / sequence / env 源码是否存在：
   - 对 DUT 内部信号的 `force` / `uvm_hdl_force`；
   - `uvm_report_catcher` / `set_report_severity_override` 吞错或降级且未断言“必发次数 >= 1”；
   - 关闭 scoreboard / assertion / coverage 或设置 `NO_REG_*` 绕过；
   - 空队列 / 0 样本直接退出。
3. **版本与一致性检查**：确认本次核查的 `.fsdb` 的 `source_stat`（`bytes`、`mtime_ns`）与 Round 1 以及 `stdout.log` 中记录的 FSDB 路径完全一致。
4. **反证阈值**：只要发现任意一条核心物理断言在波形上被直接证伪（平线、未触发、数值/时序超标、漏测必测通道、非法 `force`），本轮必须判 **`SUSPECT_FALSE_PASS`**，绝不因“日志已 PASS”妥协。
