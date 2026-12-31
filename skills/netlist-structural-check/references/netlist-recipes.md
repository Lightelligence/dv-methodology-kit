# VCS GLS 网表只读排障命令范式

以下命令均在项目根目录或只读运行目录执行，不写死任何项目路径，也不在 `out/logs/` 落盘大临时文件。

```sh
RUN=<regression_root>/<project>/<run_dir>
NL=/path/to/compiled_netlist.v.gz     # 必须按 Step 0 从本次运行编译清单确认
LIB=/path/to/compiled_stdcell.v       # 必须确认是本次 VCS GLS 实际编译的库
TRACE=skills/netlist-structural-check/scripts/trace_netlist.py
```

---

## 1. 确认本次 VCS GLS 实际编译的网表、标准单元库与 SDF/Timing 参数

优先查实际运行目录的编译日志、filelist 或 wrapper（兼容常规 VCS `-f` 流程与 Bazel runfiles）：

```sh
# 查编译清单里的网表与标准单元库（先用 rg，无 rg 再退回 grep）
rg -n "_VCOMP|\.v\.gz|netlist|stdcell|tsmc|sc[0-9]" "$RUN"/sim.sh "$RUN"/compile.log "$RUN"/*.f "$RUN"/bazel_runfiles_main/**/gatesim*.f 2>/dev/null | head -n 40

# 查 GLS Anti-Fake-Pass 关键参数：+notimingcheck / +nospecify / -sdf / tcheck_file
rg -n "notimingcheck|nospecify|-sdf|sdf_annotate|tcheck|SDFCOM_" "$RUN"/sim.sh "$RUN"/compile.log "$RUN"/sim*.log 2>/dev/null | head -n 40
```

---

## 2. 跨层次定向反追驱动链（`trace`）

直接从报错 flop 的指定引脚向上回溯（支持多行实例、escaped identifier、`assign` 穿透与父模块端口自动上溯，遇到 `NAND`/`MUX`/`ISO`/`SEQ` 自动停止并列出所有侧路输入引脚）：

```sh
# 从指定 flop 实例的异步复位引脚（如 .CDN / .CD / .CN / .RN）跨层反追
python3 "$TRACE" trace \
  --netlist "$NL" \
  --module u_sub_blk \
  --inst u_fsm_state_reg_0 \
  --pin CN \
  --max-hops 40

# 若需追踪 Scan Enable (.SE / .TE) 或 Clock (.CP / .CK)
python3 "$TRACE" trace --netlist "$NL" --module u_sub_blk --inst u_fsm_state_reg_0 --pin SE

# 若追踪到 Reset Synchronizer flop 且需要继续穿过其 .D 脚上溯
python3 "$TRACE" trace --netlist "$NL" --module u_sub_blk --inst u_fsm_state_reg_0 --pin CDN --through-seq
```

关键字段解读：
- `termination`：
  - `top_level_port` / `constant_tie`：已完整追到顶层端口或常量源；
  - `complex_comb_gate`：遇到复合门（如 DFT `MUX2` / `NAND2` / `ISO`），务必查看 `hops[-1].inputs` 中的控制脚并在波形实测；
  - `sequential_boundary`：遇到时序单元（如 Reset Synchronizer 或 ICG）；
  - `unknown_cell_check_lib`：遇到非标准命名单元，立刻用下方 `lib-check` 查 `stdcell.v` 原文；
  - `unconnected_empty_pin` / `no_local_driver_found` / `multi_driver_conflict`：加 `--strict` 时返回退出码 1。
- `parity`：仅当整条链全由纯 `INV`/`BUF`/`ASSIGN`/端口构成时才给出 `even`/`odd`，否则标 `indeterminate`（杜绝误算）。

---

## 3. 失效模块定向 Flop 巡检（`scan-flops`）

仅对**已定位的失效模块**检查无复位 flop（GLS X-Prop 重点候选）、空连引脚、异步复位网络分裂以及 `SE`/`TE`/`SM` 非 0 连线：

```sh
# 使用内置多工艺库默认引脚集（含 CDN/CD/CN/RN/SDN/SD/SN/CP/CK/SE/TE）
python3 "$TRACE" scan-flops \
  --netlist "$NL" \
  --module u_sub_blk \
  --strict

# 若目标工艺库使用定制引脚名，显式覆盖（避免盲猜单字母 .C / .S）
python3 "$TRACE" scan-flops \
  --netlist "$NL" \
  --module u_sub_blk \
  --clear-pins "CN,CDN,RN" \
  --set-pins "SN,SDN" \
  --se-pins "SE,TE"
```

---

## 4. 标准单元库 Verilog/UDP 真源核查（`lib-check`）

严禁凭记忆猜 `.CN`/`.CD`/`.CDN`/`.SN` 的有效极性；直接从本次编译的 `stdcell.v`（支持 `.v` 或 `.v.gz`）提取 `module` 与引用的 `primitive` UDP 原文与行号：

```sh
python3 "$TRACE" lib-check \
  --lib "$LIB" \
  --cell DFFCNQD1 SDFCNQD1
```

核对输出中的：
- `module_snippet`（含精确行号）：查看 `not(CD_i, CD)` 等内部反相逻辑与引脚方向；
- `referenced_primitives`：查看 UDP 真值表确认 clear/set 在 `0` 还是 `1` 有效，以及 clear 与 set 同时有效时的优先级。

---

## 5. 多文件网表（分模块 `.v.gz`）

若网表按子系统拆分为多个 `.v` / `.v.gz` 文件，`--netlist` 支持直接传入多个文件，脚本会在内存中统一建立跨文件父子模块索引：

```sh
python3 "$TRACE" trace \
  --netlist /path/to/top.v.gz /path/to/sub_blk.v.gz \
  --module sub_blk \
  --inst u_reg_0 \
  --pin CDN
```
