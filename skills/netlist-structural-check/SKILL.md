---
name: netlist-structural-check
description: >
  Targeted read-only VCS Gate-Level Simulation (GLS) debug workflow for "RTL Pass, GLS Fail"
  triage. NEVER replaces Conformal/Formality LEC; instead investigates LEC blind spots
  (Conformal pin-constraint vs GLS TB mismatch, 4-state X-prop/unreset flops/SDF notifiers,
  compiled stdcell.v UDP vs .lib skew, UPF/DFT side-inputs, and pre-LEC/ECO netlist wiring)
  using deterministic cross-hierarchy tracing (`scripts/trace_netlist.py`) and waveform phase
  anchors. Strictly distinguishes waveform measurements from structural inference.
---

# 网表结构定向排障（VCS GLS Debug）

本 skill **不是**全芯片静态网表 Lint，也**绝不替代** Conformal / Formality LEC。
它仅在 **RTL 仿真通过、但 VCS GLS（0-delay 或 SDF）失败** 时，对**具体的失效 flop / 失效模块**做只读定向结构分析，用于快速定位 **LEC 盲区** 或 **未过 LEC 中间网表 / ECO** 的缺陷归属。

> **铁律**：只读分析既有网表、库源码与运行日志——**不编译、不仿真、不碰 VCOMP、不写大临时文件、不就地修改发布网表**。结论必须严格区分「波形实测」「结构推断」「库源码原文」。

## 适用与不适用

**适用：**
- 同一个 DV testcase **RTL Pass、VCS GLS Fail**，需要判断是 DV 环境/约束问题、4 态 X-Prop/SDF 问题，还是网表/库/ECO 缺陷；
- 波形上定位到某个 flop 复位后异常（Q 恒 0、恒 1、恒 X、状态机卡死），需要跨层次追清其异步 clear/set、clock 或 `SE`（Scan Enable）驱动链；
- 怀疑某个网表网络无驱动、空连、多驱动、或被 DFT/UPF 侧路信号切偏；
- 需要给 PD/综合/FE 提供精确到 **网表路径、实例名、行号、stdcell.v UDP 原文、波形时间戳** 的可复算证据单。

**不适用：**
- 替代 Conformal / Formality 做 RTL vs Netlist 全芯片功能等价性签核；
- RTL 本身也失败的功能 bug（先用 `dv-triage-debug` 在 RTL 仿真定位）；
- 纯 STA 时序收敛问题（交给 PD/STA）。

---

## Step 0：先核对编译真源与 Conformal / Formality 状态（先分流）

门级仿真与 PD 发布常并存多份同名网表和多个工艺库变体，**查错文件会直接得出相反结论**：

1. **确认本次 VCS GLS 实际编译的真源**（严禁按目录名猜测）：
   - 从本次运行目录的 VCS 编译命令/日志（`compile.log` / `sim.sh` / `-f` filelist / `simv.daidir` / Bazel runfiles）提取实际编译的 **netlist `.v`/`.v.gz` 路径**、**`stdcell.v` 仿真库路径**、**SDF 文件与 `-sdf` 选项**，以及是否携带 `+notimingcheck` / `+nospecify` / `tcheck_file`。
2. **先问并记录该版网表的 LEC（Conformal / Formality）状态**，决定排查优先级：
   - **若已通过 LEC**：**不要浪费时间怀疑纯组合逻辑不等价**，直接按 **Step 1 的 4 大 LEC 盲区** 排查（TB 约束脱节、4 态 X-Prop/无复位 flop/SDF notifier、`stdcell.v` UDP 与 `.lib` 错配、UPF/ISO）。
   - **若尚未通过 LEC（早期试跑网表 / 手动 ECO）**：按 **Step 2** 做跨层次驱动链与反相奇偶追踪，定位后同步给 PD/FE 用 Conformal 闭环。

---

## Step 1：Conformal Pass 但 GLS 仍 Fail 的 4 大盲区

| 盲区 | 为何 Conformal 看不见 | 定向排查动作 |
| :--- | :--- | :--- |
| **1. LEC 约束 vs GLS TB 脱节** | LEC 脚本常配 `add_pin_constraints`（绑死 `SE=0`/`TEST_MODE=0`/`MBIST=0` 或设 Blackbox），但 GLS TB 未绑或驱动不同 | 对失效模块跑 `scan-flops` 查 `SE`/`TE`/`SM` 非 0 连线；用 `trace` 追到 DFT MUX / 复合门控制脚并在波形核对实测值 |
| **2. 4 态 X-Prop & 无复位 Flop / SDF Notifier** | LEC 为 2 态比较（把未初始化 `X` 当 don't-care）；GLS 为 4 态，无复位 flop 或 SDF `$setuphold`/`$recovery` notifier 产生 `X` 并扩散 | 对失效模块跑 `scan-flops` 定位无异步复位 flop 及空连引脚；对照 VCS 日志 timing violation 与 `tcheck_file`（Reset Synchronizer 首级等） |
| **3. `stdcell.v` UDP 模型与 `.lib` / 版本错配** | Synth/LEC 读 `.lib`，VCS GLS 编译 `stdcell.v` Verilog/UDP；若编译了错误库变体或 `.lib` 与 UDP 极性不一致（如 `CD` 高有效 vs `CDN`/`CN` 低有效），GLS 会挂 | 用 `lib-check` 直接引用本次编译的 `stdcell.v` 中 `module` 与 `primitive` UDP 原文，绝不凭记忆套用引脚极性 |
| **4. UPF / ISO / Retention 侧路** | 若未完成 Low-Power LEC（CLP）签核，Isolation clamp 极性（0 vs 1）或 Retention 控制信号极性可能出错 | 用 `trace` 追到 `ISO`/`LVL`/`RDFF` 单元，检查 clamp 使能脚连接与波形相位 |

---

## Step 2：定向结构追踪（使用 `scripts/trace_netlist.py`）

**严禁**再手写单行 `zcat | awk` 按 `.ZN=`INV / `.Z=`BUF 猜门类型（会误把 `NAND2`/`NOR2`/`MUX2`/`TIE` 当纯 `INV`/`BUF` 算错奇偶，且漏掉多行实例与 `assign`），也**严禁**在 `out/logs/` 生成 GB 级 `drv_map.tsv`。

统一使用只读纯 Python 脚本 `scripts/trace_netlist.py`（透明流式读取 `.v` / `.v.gz`，零临时文件）：

1. **跨层次定向反追（`trace`）**：
   - 从失效 flop 的目标引脚（支持多工艺库引脚命名：`.CDN`/`.CD`/`.CN`/`.RN`/`.R`/`.CLRN`/`.CLR`/`.RSTN`/`.RST`/`.RDN`、`.SDN`/`.SD`/`.SN`/`.SETN`/`.SET`、`.CP`/`.CK`/`.CLK`、`.SE`/`.TE`/`.SM`；可用 `--clk-pins` 覆盖，**严禁盲猜单字母 `.C`/`.S`**）跨多行与模块层次向上回溯到源头。
   - **按单元类型严格分类**：
     - `INV`（+1）、`BUF`（+0）、`ASSIGN`（透明穿透）、`HIER_PORT_UP` / `HIER_PORT_DOWN`（自动跨层次累加反相奇偶）；
     - 遇到 `COMPLEX_COMB`（NAND/NOR/AND/OR/MUX/AOI/OAI/ISO）、`SEQ`（同步器 flop / ICG）、`UNKNOWN_CELL` 时**主动停止并列出全部输入/控制引脚**，把 `parity` 标为 `indeterminate`，绝不伪造奇偶结论。
2. **失效模块定向 Flop 巡检（`scan-flops`）**：
   - 仅针对**已定位的失效模块**扫描 flop：列出无异步复位 flop（X-Prop 候选）、空连引脚（如 `.CN()`/`.CDN()`）、异步 clear/set 网络分组（检查同一模块是否复位网络分裂）以及 `SE`/`TE`/`SM` 未绑 0 的 scan flop。
   - 支持 `--clear-pins` / `--set-pins` / `--clk-pins` / `--se-pins` 按当前项目工艺库覆盖默认值。
3. **标准单元库真源核查（`lib-check`）**：
   - 直接从本次 GLS 编译的 `stdcell.v` 提取目标 cell 的 `module` 与 `primitive` UDP 原文和行号，作为引脚功能与有效极性的**最终真源**。

详细命令范式见 `references/netlist-recipes.md`。

### 三个高频结构陷阱
1. **搜不到本地 cell driver ≠ 无驱动**：可能是模块 `input` 端口由父层驱动，或是子模块 `output` 端口、`assign`、或宽总线位选驱动。`trace_netlist.py` 会自动检查端口方向并跨层上溯；若报 `NO_LOCAL_DRIVER`，仍需核对父层连接与总线位选。
2. **反相奇偶必须跨层次全链累加**：复位链跨越多层模块时，单层看似奇数、全链可能为偶数；且任何经过复合门（如 DFT MUX / NAND 合并门）的路径不能简化为纯奇偶。
3. **引脚名只能作线索，`stdcell.v` 原文才是真源**：不同 Foundry 的 `.CN`/`.CDN`/`.CD`/`.RN`/`.SN`/`.SDN` 极性必须核对本次实际编译的 `stdcell.v` UDP 源码（如 `not(CD_i, CD)` 表示高有效 clear）。

---

## Step 3：波形相位锚点与三级证据分级

对带异步 clear/set 的异常 flop，配合 `xverif` / `wave-inspector` 用 POR 期间波形相位交叉验证：

| 相位 | POR 期间 | 正常工作 | 含义（以 active-high clear 单元为例；active-low 单元反向解读） |
| :--- | :--- | :--- | :--- |
| A | 1 | 0 | 正常：POR 期间复位、正常工作释放 |
| B | 0 | 1 | 缺陷：正常工作期间持续 clear（极性反转或侧路门控错误） |

配套核对：
- 同一 `always_ff` 综合出的多个 flop，其异步 clear/set 脚**必须同相**；出现互补直接判缺陷；
- `CP`/`CK` 翻转、`D` 翻转而 `Q` 恒定 → 高度怀疑异步 clear/set 持续断言或 `SE` 被误拉高；
- 找同源且功能正常的数百个 flop 作为**相位锚点**对比，远比单点分析更有说服力。

### 三级证据分级（不可混写）

| 级别 | 成立条件 | 报告强制措辞 |
| :--- | :--- | :--- |
| **波形实测** | 在本次 GLS FSDB 波形上有明确时间戳采样 | 「波形实测，t=... 为 ...」 |
| **结构推断** | 仅基于 `trace_netlist.py` 连通性与门级数分析 | 「结构推断（依据：file:line ...）」 |
| **库语义原文** | 经 `lib-check` 读取了本次编译的 `stdcell.v` 原文 | 引用 `stdcell.v:L1-L2` 原文片段 |

- **严禁**把「结构推断」写成「波形已确认」或「实测确认」；未做波形采样必须明示「未做波形采样」。

---

## Step 4：GLS Anti-Fake-Pass 门禁

在给出“GLS 已通过 / 该复位链正常”结论前，必须同时核查 3 项 GLS 假通过风险（若发现任意一项，直接标为 **SUSPECT_PASS / 无效验证**）：
1. **全局关闭时序检查**：VCS 编译/运行参数是否误加了全局 `+notimingcheck` 或 `+nospecify`（合法做法只允许通过受审的 `tcheck_file` 对特定异步同步器首级豁免）；
2. **SDF 反标大面积漏标**：检查 VCS 日志是否存在大量 `SDFCOM_IANE` / `SDFCOM_NT` / `SDFCOM_SWC`（实例名不匹配导致实际按 0-delay 跑完）；
3. **非法 `force` 掩盖**：检查 GLS TB/wrapper 是否存在 `force` 强绑 DUT 内部复位网络、清零 X 态或强行覆盖失败信号（经批准的初始化豁免须有明确记录）。

---

## Step 5：上下游交接与报告结构

- **上游触发**：`dv-triage-debug` 遇到 `RTL Pass / GLS Fail`、`gls_timing_violation` 或网表 X-Prop 时路由至此；
- **横向协作**：复位释放先后与 settle 窗口核查交给 `reset-release-settle-check`；FSDB 波形采样与多信号相位比对交给 `xverif` / `wave-inspector`。

### 标准报告结构（8 段）
1. **摘要表**：用例、运行目录、实际编译网表路径、stdcell 库路径、SDF/timing-check 状态、**LEC（Conformal/Formality）状态**、波形路径 + 结论 + 缺陷归属（DV 环境 / 4 态 X-Prop / PD-网表 / 库模型）
2. **失效链**（一行一步，标明模块、实例、cell 类型、行号）
3. **证据链**（库语义原文 → 波形实测 → 局部连通性 → 跨层次追踪结果）
4. **极性/侧路核对表**（逐行标「波形实测 / 结构推断 / 库原文」）
5. **影响面**（同模块 `scan-flops` 受影响网络、无复位 flop 或 `SE` 异常列表）
6. **GLS Anti-Fake-Pass 核查结果**（`+notimingcheck`/`+nospecify`、SDF 注解、内部 `force`）
7. **更正记录与修复建议**（精确到实例名/行号，交给对应 Owner；绝不就地改发布网表）
8. **检查状态表**（已做/未做，明确未触发新 EDA 编译或仿真）
