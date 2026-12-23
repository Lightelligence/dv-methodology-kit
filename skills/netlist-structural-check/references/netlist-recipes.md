# 网表只读核查命令

以下命令都在项目根目录执行，目标网表与运行目录用变量表示，不写死发布路径：

```sh
RUN=<regression_root>/<project>/<run_dir>
NL=/path/to/top.v.gz        # 已按 SKILL.md §0 从运行清单确认来源
```

不要解压到源码目录；中间文件放 `out/logs/`，任务结束删除。
网表动辄千万行，所有检索必须带行范围或输出上限。

## 1. 确认参与编译的网表与标准单元库

```sh
grep -n "_VCOMP\|\.v\.gz\|netlist" "$RUN"/sim.sh "$RUN"/bazel_runfiles_main/**/gatesim*.f 2>/dev/null | head -40
```

检查编译 runfiles 中的标准单元库目录，确保查阅的是本次仿真实际编译的版本。

## 2. 单点定位实例

```sh
zcat "$NL" | awk 'NR>=A && NR<=B && /<inst_pattern>/ {print NR": "$0}'
```

范围过大时先 `zcat "$NL" | grep -n "^module <mod_name>"` 锁定模块起止行号 `[A, B]`。

## 3. 建立 Driver Map

关键：用 `index()` 做字面匹配（不要在 awk 正则里误写 `[` 字符类）。

```sh
zcat "$NL" | awk '
  { line=$0 }
  { if (index(line,".ZN(")) { p=index(line,".ZN(")+4; rest=substr(line,p); split(rest,a,")"); print "INV\t" a[1] "\t" NR }
    else if (index(line,".Z(")) { p=index(line,".Z(")+3; rest=substr(line,p); split(rest,a,")"); print "BUF\t" a[1] "\t" NR } }
' > out/logs/drv_map.tsv
```

注意事项：
- 不要加 `NR>X {next}` 前置截断，避免跨层次模块整段漏记被误判为“无驱动”。
- 门类型按列记录（`INV` / `BUF` / 其他），后续用于累加反相奇偶。

## 4. 反向追驱动

```sh
awk -F'\t' '$2=="<net_name>"' out/logs/drv_map.tsv
```

未命中时必须按 `SKILL.md §2.1` 检查模块端口声明与父层实例连接，严禁直接判“无驱动”。

## 5. 核对端口方向与父层连接

同一端口在网表出现两次：模块头声明（带 `input`/`output` 方向）与父层实例连接（带父层网名）。两者都必须核对：

```sh
zcat "$NL" | awk 'NR>=MOD_START && NR<=MOD_HDR_END && /<port_or_net>/ {print NR": "$0}'
zcat "$NL" | awk 'NR>=PARENT_INST_START && NR<=PARENT_INST_END {print NR": "$0}'
```

## 6. 核对标准单元库 UDP 语义

必须引用原文，不凭记忆：

```sh
LIB=<path/to/stdcell_lib.v>
grep -n "primitive dff" "$LIB" | head -10
grep -n -A10 "^module .*<FLOP_CELL_NAME>" "$LIB" | head -30
```

换库或换工艺角/版本时必须重新读取。

## 7. 清理中间文件

```sh
rm -f out/logs/drv_map.tsv
```
