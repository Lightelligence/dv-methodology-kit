# RAL 只读检查命令

命令在项目根目录执行。临时中间文件放 `out/logs/`，任务结束删除。

## 1. 从仿真日志抓同址警告并按地址聚合

```sh
RUN=<regression_root>/<project>/<run_dir>

grep "maps to same address" "$RUN/stdout.log" \
  | sed -E "s/.*register '([^']*)' maps.*'h([0-9a-f]+)$/\1 \2/" \
  | sort -k2,2 > out/logs/ral_alias.txt

awk '{print $2}' out/logs/ral_alias.txt | uniq -c | sort -rn
```

`run_dir` 必须按 target/test/seed/simulator/run ID 精确定位，严禁按 `latest` 或 mtime 猜测。

## 2. 列出生成包里的全部 `add_reg` 偏移

```sh
F=<path/to/ral_pkg.sv>

grep -o "add_reg(this\.[A-Za-z0-9_]*, .UVM_REG_ADDR_WIDTH'h[0-9a-f]*" "$F" \
  | sed -E "s/.*add_reg\(this\.([A-Za-z0-9_]+), .UVM_REG_ADDR_WIDTH'h([0-9a-f]+)/\1 \2/" \
  | sort -k2,2 -k1,1 > out/logs/ral_add_reg.txt
```

`.UVM_REG_ADDR_WIDTH` 中的 `.` 用于匹配反引号，避免 shell 转义问题。

按同址分组：

```sh
awk '{c[$2]++; n[$2]=n[$2]" "$1} END {for (a in c) if (c[a]>1) printf "'h%s x%d:%s\n", a, c[a], n[a]}' \
  out/logs/ral_add_reg.txt | sort
```

## 3. 确认生成物来源

不要假设 `.sv` 是由当前输入重新生成的，先查构建定义与生成清单：

```sh
grep -n "rdl\|ralf\|ral_srcs" <register_dir>/BUILD
find <register_dir> -maxdepth 3 \(-name '*.rdl' -o -name '*.ralf' -o -name '*.yaml'\)
```

生成的 `*.f` / `ral_*_pkg.sv` 是产物而非真源，修复必须落在源定义文件。

## 4. 字段位宽覆盖与越界检查

按 `class ... extends uvm_reg` 边界逐寄存器累加，检测位重叠和超宽（默认 32-bit，64-bit 寄存器需替换为 `super.new(name, N, ...)` 宽度）：

```sh
awk '
  /^class .*extends uvm_reg/ { reg=$2; maxe=0; split("", used); next }
  /configure\(this,/ {
    line=$0
    sub(/.*configure\(this,[ \t]*/, "", line)
    split(line, a, ",")
    w=a[1]+0; lsb=a[2]+0
    for (i=lsb; i<lsb+w; i++) {
      if (i in used) printf "%s: bit %d covered twice\n", reg, i
      used[i]=1
    }
    if (lsb+w > maxe) maxe=lsb+w
  }
  /^endclass/ { if (maxe > 32) printf "%s: reaches bit %d\n", reg, maxe }
' "$F" > out/logs/ral_field_check.txt
```

首次运行先核对扫描到的寄存器数量与 `grep -c "class .*extends uvm_reg" "$F"` 一致。

## 5. reset 值与访问属性抽查

```sh
grep -n "configure(this, .*\"RO\"\|configure(this, .*\"WO\"\|configure(this, .*\"W1C\"" "$F" | head -20
grep -n "set_reset" "$F" | head -20
```

逐条核对 RDL 的 `sw`/`hw` 属性与 `set_reset(..., "SOFT")` 是否合理。

## 6. 清理临时文件

```sh
rm -f out/logs/ral_alias.txt out/logs/ral_add_reg.txt out/logs/ral_field_check.txt
```

报告中只保留可复算的寄存器全名、偏移和行号，不粘贴整份 `add_reg` 清单。
