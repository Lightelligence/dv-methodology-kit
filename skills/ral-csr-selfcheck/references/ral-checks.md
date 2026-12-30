# RAL / CSR 只读自检命令参考

优先使用零依赖、零临时文件的确定性脚本 `scripts/audit_ral.py`，避免手工拼装 `grep`/`sed`/`awk` 管道或污染 `out/logs/`。

## 1. 静态审计 UVM RAL 模型（支持 8/16/32/64/128-bit）

```bash
python3 skills/ral-csr-selfcheck/scripts/audit_ral.py \
  --ral <path/to/ral_pkg_or_dir> \
  --strict
```

一次性输出结构化 JSON，自动检查：
- 每个 `uvm_reg` 真实位宽（`super.new(name, N, ...)`）、字段位重叠（`bit_overlaps`）、位宽越界（`width_overflows`）、reset 溢出（`reset_overflows`）与未知访问属性；
- 每个 `uvm_reg_block` 中 `add_reg` 的同址冲突（`duplicate_offsets`，并自动标记疑似数组 `stride` 丢失组）与字节对齐违例（`misaligned_offsets`）；
- 静默跳过测试的 `NO_REG_TESTS` / `NO_REG_HW_RESET_TEST` / `NO_REG_BIT_BASH_TEST` / `NO_REG_ACCESS_TEST`（`reg_test_bypasses`）；
- `set_auto_predict(1)` 假预测风险（`auto_predict_hits`）与 `hdl_path` backdoor 覆盖计数。

## 2. 联合仿真日志聚合 `maps to same address` 告警

```bash
python3 skills/ral-csr-selfcheck/scripts/audit_ral.py \
  --ral <path/to/ral_pkg_or_dir> \
  --log <exact_run_dir>/stdout.log \
  --strict
```

`run_dir` 必须按 target/DV testcase/seed/run ID 精确定位，严禁按 `latest` 或 `mtime` 猜测。

## 3. 核对真源与生成链（确认 RTL 与 RAL 同源同版本）

```bash
rg -n "rdl|ralf|ral_srcs|sysrdl|yml2reg" <register_dir>/BUILD
git log -n 5 --oneline -- <path/to/spec.rdl> <path/to/generated_ral_pkg.sv>
```

- 自研块：`.rdl` / `.yaml` 是唯一真源；生成出来的 CSR RTL 与 `ral_*_pkg.sv` 均不得手改，修复必须落在真源并重新生成。
- 外部 Vendor IP：`.ralf` / `ral_*_pkg.sv` 走只读报告与 vendor 交付流程，严禁就地魔改。
