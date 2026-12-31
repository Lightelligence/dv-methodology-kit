# 复位释放、归属判定与可移植 UVM / SVA 范式

以下编码范式面向 **SystemVerilog (IEEE 1800) / UVM（兼容 UVM-1.2 及更高 IEEE 1800.2 版本）** 与 **VCS**，避免 UVM-1.1 废弃接口，也不写死某一 UVM 小版本的私有实现。

---

## 1. DV TB 竞争 vs. 真 RTL Bug 归属判定矩阵（防盲加 `#delay` 假通过）

在“加大 settle 周期后 GLS 通过”时，**严禁直接把 `#delay` 当最终修复**，必须按以下判据确认根因归属：

| 观察现象 | 根因归属 | 正确处理 | 严禁做法 |
| :--- | :--- | :--- | :--- |
| TB 仅轮询快域 `rstn === 1`，随后在 0~2 cycle 内发激励，而 RTL Spec 明确规定复位释放后需等 `N` 个目标域（或最慢域）周期 | **DV TB 激励竞争** | 按目标域最慢时钟计数显式等待 `N` cycles，打印 release/settle 时间戳 | 随意加固定绝对时间 `#100us` 而不按时钟周期对齐 |
| `+SKIP_DPLL_LOCK` / 缩短复位把复位脉宽压到 **短于最慢时钟域同步器最小脉宽（如 `< 2~3` slow cycles）** | **DV/GLS 加速配置违规** | 修正加速宏/plusarg 最小复位脉宽，确保最慢域至少打满 `>= 4` 个时钟沿 | 保留过短脉宽并靠 force 清内部寄存器 |
| 驱动在 `@(posedge clk)` 用阻塞赋值 `=` 或同 timestamp 驱动片选/数据，GLS 因单元延迟出现 `$setuphold` | **DV Driver/BFM 驱动竞争** | 使用 `clocking` block（带非零 `output #1step` / skew）或非阻塞赋值 `<=` | 开全局 `+notimingcheck` / `+nospecify` |
| 异步复位释放沿踩在 **Reset Synchronizer 首级 flop** 的 `$recovery`/`$removal` 窗口并传播 X | **GLS SDF 同步器首级配置**（需核对是否真是首级同步器） | 仅对经设计确认的同步器首级在受审 `tcheck_file` 中关闭 recovery/removal；**严禁对功能 flop 豁免** | 全局关闭 timing check 或 force 同步器输出 |
| 软件/固件按 Spec 轮询 `reset_done` / `ready` CSR 为 1 后立刻发起访问，DUT 仍进入坏状态或返 0 | **真 RTL Bug（握手过早置位或跨时钟域同步缺失）** | 提 RTL Bug（附波形时间戳与受控复现证据） | 在 TB 里偷偷多等 100 cycles 绕过去（**Fake Pass**） |
| 同一 `always_ff` 复位后部分 bit 未清零或释放后持续被清零 | **网表/库/RTL 缺陷** | 转 `netlist-structural-check` 核对网表驱动链与 `stdcell.v` UDP | 强行 `uvm_hdl_force` |

---

## 2. 可移植 UVM Reset-Aware 范式（兼容 UVM-1.2+）

### 2.1 多复位域按最慢目标时钟域等待 Settle（带时间戳证据）

```systemverilog
task automatic wait_reset_release_and_settle(
  ref    logic target_clk,
  ref    logic target_rst_n,
  input  int unsigned settle_cycles = 32,
  input  string domain_name = "target_domain"
);
  // 1. 若尚未进入复位，确保先观测到有效复位或确认已释放
  wait (target_rst_n === 1'b1);
  `uvm_info("RST_SETTLE", $sformatf("[%s] rst_n released @ %0t", domain_name, $realtime), UVM_LOW)

  // 2. 按目标（最慢）时钟域显式计数，绝不只等 1 个 delta 或绝对 #delay
  repeat (settle_cycles) @(posedge target_clk);
  `uvm_info("RST_SETTLE",
    $sformatf("[%s] reset settled after %0d clk cycles @ %0t", domain_name, settle_cycles, $realtime),
    UVM_LOW)
endtask
```

> **多域要点**：若事务跨越快域（如 APB `pclk`）和慢域（如外设内核 `core_clk`），必须用 `fork ... join` 同时等待**两个域各自的同步复位释放与 settle 周期**全部完成后，才允许发起首笔事务。

### 2.2 使用 Clocking Block 避免与 GLS 单元延迟同 Delta 竞争

```systemverilog
interface periph_if (input logic clk, input logic rst_n);
  logic cs_n, sclk, mosi, miso;

  clocking drv_cb @(posedge clk);
    default input #1step output #1ns; // 避开 0-delay delta race 与 GLS hold 边界
    output cs_n, sclk, mosi;
    input  miso;
  endclocking

  clocking mon_cb @(posedge clk);
    default input #1step;
    input cs_n, sclk, mosi, miso;
  endclocking
endinterface
```

### 2.3 On-the-fly（运行中）软/热复位恢复顺序

对运行中途施加 Warm/Soft Reset 的用例，TB 各组件必须按确定性顺序协同（适用于 `run_phase` 内复位监视，兼容 UVM-1.2 与 IEEE 1800.2）：

1. **观测到复位拉起**：停止或排空对应域 sequencer 新激励（`stop_sequences()` 或设置 reset gate），标记 in-flight 事务状态；
2. **清理预测器与参考模型**：在复位生效窗口调用 `reg_model.reset("HARD")` / `reg_model.reset("SOFT")` 及 scoreboard 队列清理（严禁在复位释放后才清，以免清掉新事务）；
3. **等待目标域复位释放 + Settle**：复走 §2.1 的 `wait_reset_release_and_settle`；
4. **首笔恢复事务检查**：优先读关键状态/复位值寄存器验证 DUT 确实回到干净态，再恢复正常流量。

---

## 3. SVA 复位释放与最小脉宽保护模板

```systemverilog
// 1. 复位有效期间不允许发起总线/外设片选（如 active-low cs_n）
property p_no_cs_during_reset;
  @(posedge clk) (!sync_rst_n) |-> (cs_n === 1'b1);
endproperty
a_no_cs_during_reset: assert property (p_no_cs_during_reset)
  else `uvm_error("SVA_RST", "CS_N asserted while target domain sync_rst_n is low");

// 2. 复位释放后至少保留 N 个稳定周期（以 4 cycle 为例，可参数化）
property p_settle_after_rst_release;
  @(posedge clk) $rose(sync_rst_n) |-> (cs_n === 1'b1) [*4];
endproperty
a_settle_after_rst_release: assert property (p_settle_after_rst_release)
  else `uvm_error("SVA_RST", "Stimulus driven within post-reset settle window");

// 3. 最小复位脉宽保护（确保最慢时钟域打满至少 MIN_RST_CYC 个沿）
property p_min_reset_pulse;
  @(posedge slow_clk) $fell(async_rst_n) |-> (!async_rst_n) [*4];
endproperty
a_min_reset_pulse: assert property (p_min_reset_pulse)
  else `uvm_error("SVA_RST", "Reset pulse shorter than slow-clock synchronizer requirement");
```

> **SVA `disable iff` 提示**：功能断言的 `disable iff (!sync_rst_n)` 应尽量使用**已同步到当前断言时钟域的复位信号**，避免异步复位刚拉起/释放瞬间与时钟沿竞争导致误触发或漏报。
