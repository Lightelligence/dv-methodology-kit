---
name: ral-csr-selfcheck
description: >
  RAL/CSR 模型自检与寄存器级验证：从 UVM map alias 警告定位生成缺陷，静态检查地址唯一性、
  字段位宽覆盖、访问属性与 reset 值，再按阶梯做 frontdoor CSR 测试。当出现
  "maps to same address as register" 警告、.rdl/ralf 变更后需要验证寄存器模型一致、
  需要新增 CSR 读写语义测试、或寄存器写得进去但功能通路无反应需要区分层次时使用。
---

# RAL / CSR 自检

目标是先证明**寄存器模型本身可信**，再用它证明 DUT。模型错了，后面所有 CSR 测试都在验证一个错误的期望值。

## 0. 先盘点项目的 RAL 来源

通常有两条独立来源，不要混为一谈（以当前项目 Adapter / `BUILD` 为准）：

| 来源 | 典型生成链 | 典型产物 |
| --- | --- | --- |
| 自研块（RDL / YAML） | `*.rdl` / `*.yaml` → 寄存器生成规则（如 `env/sysrdl.bzl`、`yml2reg`） | 生成的 RTL regfile 与 DV RAL package/filelist |
| 外部 Vendor IP（RALF / IP-XACT） | `*.ralf` / vendor 生成器 | 外部交付的 `ral_*_pkg.sv` |

- 确认顶层根模型实例（如 `sys_rm`）及其在 env reset 阶段的 `reset()` 调用路径。
- **生成物不手改**：`.rdl`/`.ralf`/`.yaml` 是唯一真源；修改必须在源文件上完成并重新生成。外部交付的 vendor RAL 若存在缺陷，应走 vendor 交付流程而不是就地打补丁。

## 1. 先读 UVM Map 警告

UVM 在 `build_phase` 就会报同址寄存器，`t=0` 即可看到，无需跑完仿真：

```text
%W-(...uvm_reg_map.svh:...)[reporter]{...0.000} In map '<map path>' register
'<reg A>' maps to same address as register '<reg B>': 'h....
```

从精确匹配的运行目录 `stdout.log` 抓取并按地址聚合（命令见 `references/ral-checks.md`）。

**判定顺序**：

1. 在生成包里定位这两个寄存器的 `add_reg(this.<name>, 'h<off>, ...)`，确认是真实同偏移，而非显示地址加基址后的错觉。
2. 按同址分组：如果一组是同名加 `_N` 后缀且字段完全相同，几乎必然是数组 `stride` 丢失。
3. 分三类处置：
   - **有意 alias / 影子寄存器**（同址由索引寄存器切换 bank）：保留，补充注释与 exclusion，并在测试中显式覆盖 bank 切换语义。
   - **生成缺陷**（stride 丢失）：修生成输入后重生成，不手改生成物。
   - **手工编辑污染**：回退到干净生成版本。
4. **禁止**用 `NO_REG_TESTS` / `NO_REG_BIT_BASH_TEST` 掩盖上述任何一类缺陷。

> **后果说明**：alias 不只是日志噪音。UVM `predict`/`mirror` 按地址索引，写一个寄存器会污染同址其它寄存器的 mirror，导致 CSR 测试出现假 PASS 或假 FAIL。

## 2. 静态检查（只读，不跑仿真）

| 检查项 | 判据 |
| --- | --- |
| 地址唯一性 | 同 map 内 `add_reg` 偏移不重复；重复必须有 §1 结论背书 |
| 地址对齐 | 32-bit 寄存器按 4 字节对齐（64-bit 按 8 字节）；非对齐需单独说明 |
| 数组 stride | 元素偏移 = `base + n * stride`，与 RDL/Spec 一致 |
| 字段覆盖 | 同寄存器内字段位不重叠，`max(lsb + width) <= reg_width` |
| 访问属性 | RAL 的 `"RW"/"RO"/"WO"/"W1C"` 与 RDL 的 `sw`/`hw` 属性一致 |
| reset 值 | `configure(..., reset_value, ...)` 与 RDL 默认值一致；`set_reset(..., "SOFT")` 仅用于确需软复位的字段 |
| backdoor | 关键寄存器有 `hdl_path`，否则只能走 frontdoor（需评估回归时间成本） |

字段覆盖与 reset 抽查脚本骨架见 `references/ral-checks.md`。

## 3. 运行期 CSR 测试阶梯

前一级未通过不进入下一级：

1. `hw_reset`：硬复位后 mirror 与 reset 值比对（比 RW/RO，跳过 WO 与 volatile）
2. `rw`：写随机值读回
3. `ro`：写入无效，读回原值
4. `w1c` / `w0c`：先置位再逐位写 1/0 清除
5. `bit_bash`：逐位翻转，检测相邻位串扰
6. `mem walk`：连续地址遍历，检测地址译码串扰
7. `alias`：对 §1 确认的有意 alias 组做显式切换语义测试

落位与通路纪律：
- 测试注册与 sequence 位置遵循当前项目 Adapter（如 XinAnRiver 见 `adapters/xinanriver/profile.json` 中的 `iod_tests_bzl` 与 `iod_seq_dir`）。
- 通过 `default_map` 走真实总线 frontdoor（APB/AXI），backdoor 仅用于 preload 与 compare。
- **禁止**用 CPU 直写地址替代 frontdoor CSR 模型测试来“顺便”宣称寄存器已验。

## 4. 证据分级

| 级别 | 来源 | 能证明 | 不能证明 |
| --- | --- | --- | --- |
| 结构 | 生成包静态分析、`BUILD`/filelist | 模型与 RDL/RALF 一致 | DUT 硬件行为 |
| 日志 | 选定仿真的 console（警告/计数） | 该次 run 的模型构建状态 | 功能通路正确 |
| 波形/backdoor | 选定仿真的采样 | 具体地址的实际值 | 其它地址与下游功能 |

- **硬规则**：`maps to same address` 清零不等于寄存器功能正确，只说明模型内部自洽。
- **分层报告**：CSR 读写通 ≠ 下游功能通路通（例如中断寄存器写读正确只证明总线→CSR 通路，ISR 未执行属于中断控制器/CPU 侧问题）；报告必须分层说明。

## 5. 边界

- 只读分析不改生成物；要修就改 `.rdl`/`.ralf`/`.yaml` 并重新生成。
- 发起 CSR 仿真属于 DV 验证菜单项，须由工程师显式确认，本 skill 不擅自跑仿真。
