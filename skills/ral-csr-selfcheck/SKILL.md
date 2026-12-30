---
name: ral-csr-selfcheck
description: >
  Dual-track CSR verification covering both CSR RTL (Formal CSR / VC Formal)
  and DV code (UVM-1.2 RAL static audit + frontdoor verification ladder). Use
  when auditing UVM map alias warnings ("maps to same address"), validating
  .rdl/.yaml/.ralf changes, checking RAL model integrity, planning Formal CSR
  vs dynamic frontdoor sign-off, or debugging CSR-to-datapath disconnects.
---

# Dual-Track CSR Verification (`ral-csr-selfcheck`)

CSR 验证同时面对两个并重对象：**CSR RTL code** 与 **DV code（UVM RAL 模型 + Adapter/Predictor + Frontdoor 通路）**。
- **Track 1（CSR RTL 正确性）**：优先通过 **Formal CSR**（如 VC Formal CSR App）直接针对 CSR RTL 做数学穷尽证明（Reset、全读写属性、`WSTRB`、地址空洞/非法访问响应、无串扰、Lock/Sticky、HW/SW 并发优先级）。
- **Track 2（DV Code 与系统集成正确性）**：Formal CSR **不验证 UVM RAL 和 DV code**；必须由 `audit_ral.py` 静态自检 + Frontdoor 动态 DV testcase 闭环验证 **真源 `.rdl` ↔ UVM RAL ↔ Adapter/Predictor ↔ Subsystem/Top 总线 ↔ CSR RTL ↔ 下游硬件功能**。

## 0. 先盘点真源与生成链（锁定同源同版本）

| 来源 | 典型生成链 | 治理边界 |
| --- | --- | --- |
| 自研块（In-House `.rdl` / `.yaml`） | 真源 → 同时生成 **CSR RTL** 与 **DV UVM RAL** | 唯一真源；严禁手改生成物；Formal CSR 与 UVM RAL 必须锁定**同一真源 SHA** |
| 外部 Vendor IP（`.ralf` / IP-XACT） | Vendor 交付 RTL + `ral_*_pkg.sv` | 只读审计并走 vendor 交付流程，严禁就地魔改 |

## 1. Track 1：CSR RTL 验证（Formal CSR 优先 + 防假证明）

若模块已接入或计划引入 **VC Formal CSR**，按 [formal-csr-checklist.md](references/formal-csr-checklist.md) 核查：
1. 覆盖全部 6 项 RTL 语义：POR/Soft Reset、全访问属性、`WSTRB` 子字写不误清相邻字节、地址译码唯一性与空洞/非法响应、Lock/Sticky、HW/SW 并发写优先级。
2. 严守 6 条防假证明红线：
   - 只接受 **`Proven`**（`Bounded`/`Undetermined` 不算关闭）；
   - 审查所有总线 `assume` 未 over-constrain 且 companion cover 均 `Covered`；
   - 不遗漏 HW 侧写回（`hw_we`/`hwset`/`hwclr`）；
   - 锁定 Formal CSR 与 UVM RAL 使用**同一份 `.rdl` 版本**；
   - 不以块级 Formal 替代顶层集成连通性与下游硬件功能联动测试。

## 2. Track 2A：UVM RAL 静态自检与 Map Alias 审计（零 License、零临时文件）

无论是否跑了 Formal CSR，都必须先用确定性脚本 [audit_ral.py](scripts/audit_ral.py) 证明 **UVM RAL 模型本身可信**（详细命令见 [ral-checks.md](references/ral-checks.md)）：

```bash
python3 skills/ral-csr-selfcheck/scripts/audit_ral.py \
  --ral <path/to/ral_pkg_or_dir> \
  [--log <exact_run_dir>/stdout.log] \
  --strict
```

检查并处置以下全部输出：
- **字段模型缺陷**：`bit_overlaps`（位重叠）、`width_overflows`（按每个寄存器真实 `super.new(name, N, ...)` 位宽校验，兼容 32/64-bit）、`reset_overflows`（reset 值超出字段位宽）、`unknown_policies`。
- **地址映射缺陷**：`duplicate_offsets`（同址冲突，自动标识 `suspected_stride_loss` 数组步长丢失）与 `misaligned_offsets`；联合 `--log` 聚合 `t=0` 的 `maps to same address` 告警。
  - **有意 alias / 影子寄存器**：保留，补注释并在测试中显式验证 bank 切换。
  - **生成缺陷（stride 丢失）**：修真源 `.rdl`/`.yaml` 后重新生成，不手改产物。
- **反假 Pass 红线**：
  - `reg_test_bypasses`：**严禁**用 `NO_REG_TESTS` / `NO_REG_HW_RESET_TEST` / `NO_REG_BIT_BASH_TEST` 掩盖缺陷（会导致 UVM 内置序列静默跳过全部寄存器却报 `0 UVM_ERROR` 假通过！）。
  - `auto_predict_hits`：检查 `set_auto_predict(1)` 是否绕过了真实 bus predictor 导致 mirror 自己比自己。

## 3. Track 2B：Hybrid Frontdoor 动态验证阶梯（防假 Pass）

根据该模块是否已完成 Track 1 Formal CSR `Proven` 选择验证深度：

- **路径 A（Block 已完成 Formal CSR `Proven` — 推荐全芯片分工）**：
  - 免去在 Subsystem/Top 对上千寄存器重复跑昂贵的全量 `bit_bash` / `mem_walk`；
  - 聚焦端到端集成闭环：**首尾寄存器 & 跨桥地址边界连通性** + **Adapter `WSTRB`/字节序 & Predictor 同步** + **有意 Alias bank 切换** + **写 CSR 触发下游硬件功能（中断/DMA/门控/模式）的 DV testcase**。
- **路径 B（尚未接入 Formal CSR 或 Vendor IP — 完整 9 级 Frontdoor 阶梯）**：
  1. `hw_reset`（硬复位后比对 RW/RO，跳过 WO/volatile）
  2. `rw`（写随机值读回）
  3. `ro`（写无效、读回原值）
  4. `w1c` / `w0c`（置位后逐位写 1/0 清除）
  5. `wstrb`（按字节/子字写，验证未使能字节与相邻 W1C 位不被误改）
  6. `illegal / hole`（写保留位、访问地址空洞、写 RO / 读 WO 的总线响应与防挂死）
  7. `soft_reset / lock`（POR vs Soft Reset 区分、Sticky 保持、Lock 位上锁阻断）
  8. `bit_bash` & `mem_walk`（相邻位串扰与地址译码串扰）
  9. `alias`（有意 alias 组的 bank 切换语义）

**动态 CSR 假 Pass 核查**：
- 必须确认真实总线 frontdoor 交易数 > 0 且非跳过寄存器数 > 0（结合 `parse_vcs_log.py --strict`）；
- **禁止**用 CPU 直写物理地址替代 UVM RAL `default_map` frontdoor 来宣称 RAL 已验；backdoor 仅用于 preload 与 compare。

## 4. 分层证据与边界

| 证据层 | 验证对象 | 能证明 | 不能证明 |
| --- | --- | --- | --- |
| Formal CSR (`Proven`) | Spec ↔ CSR RTL | 单块 CSR RTL 语义穷尽正确 | UVM RAL/Adapter 正确、顶层跨桥集成、下游功能生效 |
| `audit_ral.py` 静态审计 | UVM RAL 模型 | 生成包内部位宽/地址/跳过项自洽 | DUT 硬件行为 |
| Frontdoor DV Testcase | RAL ↔ 总线 ↔ CSR RTL | 软件模型、总线桥接与寄存器读写闭环 | 未测下游硬件功能（需独立功能用例证明） |

- 只读审计不修改生成物；发起任何 VCS / Formal 运行须经工程师显式确认（遵循 `dv-dev` Check Menu 纪律）。
