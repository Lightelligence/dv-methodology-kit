# XinAnRiver / UCIe 顶层波形层次速查卡（极薄导航）

本文件只记录 XinAnRiver 高频公共顶层实例命名规律，供 `wave-inspector` 省去首轮盲探 `scope.roots` 的冷启动开销；具体测点的内部信号一律按需通过 `xverif` 的 `scope.list` 实时核实，不维护写死的信号全表。

## 1. 自研 SoC TB（`hdl_top.u_iod_sys`）

| 区域 | 公共顶层路径前缀 | 典型子模块 / 接口 |
| :--- | :--- | :--- |
| **DUT UCIe 总封装** | `hdl_top.u_iod_sys.dut.u_ucie_sys_wrapper` | 5 路（`0..4`）系统 APB、async wrapper、UCIe sys |
| **DUT 单路系统 APB 输入** | `hdl_top.u_iod_sys.dut.u_ucie_sys_wrapper.ucie_sys{0..4}_apb_if` | `paddr`, `psel`, `penable`, `pwrite`, `pwdata`, `prdata`, `pready`, `pslverr` |
| **DUT 单路 Sys / PerfMon 分支** | `hdl_top.u_iod_sys.dut.u_ucie_sys_wrapper.u_sys_ucie_async_wrapper{0..4}.u_ucie_sys` | `u_axi_perfmon_top_1ch_2cnt`、`u_ucie_sys_apb_dec`（`ucie_pfmn_apb_if` / `ucie_sys_csr_apb_if` / `ucie_ip_apb_if`）、`ucie_pfmn_*`、`ucie_axim_*`、`pfmn_axi_chn_sel` |
| **DUT 侧 UCIe Adapter 封装** | `...u_ucie_sys.u_single_ucie_wrap.u_ucie_uaxi_xz2_wrapper_ns` | 注意 DUT 侧命名含 `_xz2_`，与 B2B Peer 侧 `u_ucie_uaxi_wrapper_ns` 区分 |
| **B2B Peer Adapter** | `hdl_top.u_iod_sys.u_ucie_b2b_peer.u_single_ucie_wrap{0..4}.u_ucie_uaxi_wrapper_ns.adp_phy_top.i_adp_top` | RDI/FDI/Adapter CSR/LSM（详见 `tools/xverif/presets/ucie_linkup.py`） |
| **SoC 常见下游端点（`hdl_top.u_iod_sys.dut`）** | `u_share_mem`、`u_sys_cpu_async_wrapper`、`u_crsc`、`u_psys.u_glb_ctl`、`pcie_dbi_s` | 复位常用：`pcie_perstn_to_ip`、`dbi_aresetn` |

## 2. UCIe Link-Up 公共信号层（详见 `docs/ucie/ucie_linkup_debug_playbook.md`）

- **Layer 1 时钟握手**：`rdi_lp_wake_req`, `rdi_pl_clk_req`, `rdi_lp_clk_ack`, `u_comb_top.u_adp_misc_top.u_adp_crg.do_gate`
- **Layer 2 RDI**：`rdi_pl_inband_pres`, `rdi_lp_state_req`, `rdi_pl_state_sts`, `rdi_pl_error`, `rdi_pl_nferror`, `rdi_pl_cerror`
- **Layer 3 Adapter CSR**：`A2P_TargetLinkSpeed`, `A2P_ClockGatingEnable`, `u_comb_top.u_adp_misc_top.u_misc_csr.{csrEn68BForStreaming,csrTgtLkWdt,csrRawMoEn,csrMulStckEn,csrpref_Stack0_Enable}`
- **Layer 4 AdvCap**：`u_comb_top.u_adp_misc_top.u_lsm.{tx_done_adv,rx_done_adv,cond_ex_done,succ_para,fdi0_pl_protocol_vld}`
- **Layer 5 FDI**：`fdi0_pl_clk_req`, `fdi0_lp_clk_ack`, `fdi0_pl_inband_pres`, `fdi0_pl_protocol_vld`, `fdi0_lp_state_req`, `fdi0_pl_state_sts`

## 3. 层次探测提示

- 遇到 `SIGNAL_NOT_LEAF` 时，直接查看错误体返回的直接子信号列表或 `leaf_example`，不要盲目重复试探。
- 涉及 DUT 其他子系统（SRAM、CPU、CRSC、GLB_CTL、DMA、PCIe DBI、复位等）时，先从日志/TB 源码确认关注点，再用单次 `scope.list`（`level=1..2`, `include_patterns` 最多 16 个 glob）一次定位目标接口。
