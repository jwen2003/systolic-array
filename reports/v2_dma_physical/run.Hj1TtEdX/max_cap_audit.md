# V2 DMA 布线后 max-cap 审计

同批次复核确认，C Burst Read 基线有 **27 个 driver pin / 27 条网**超限，DMA 集成有 **8 个 driver pin / 8 条网**超限。DMA 版数量较少，但超限最重的三条分支来自同一外部同步低有效复位 `rst_n`。其中两条超限约 21%，高于基线相对超限最大的 16.91%。需要在 V3 复用评审中优先关注复位分发。两版同时出现的 feeder 周期译码、C 读回选择和 A/B 写译码也有明确的逻辑锚点。

## 复核口径

| 检查 | 基线 | DMA 集成 |
|---|---:|---:|
| ORFS `6_report.json` 的原计数 | 27 | 8 |
| 原 `final/electrical.rpt` 的违例引脚 | 27 | 8 |
| 重新加载后的违例引脚 / 唯一网 | 27 / 27 | 8 / 8 |
| 最终 SDC 中 10 fF 的输出端口位数 | 83 | 136 |

复核只读加载 `run.Hj1TtEdX` 各版的 `6_final.odb`、`6_final.sdc` 和 `6_final.spef`，使用同一 Nangate45 typical Liberty（1.10 V、25°C）、OpenROAD 26Q3-1305-gf552262465 / OpenSTA 3.1.0 和 propagated clock。Liberty SHA-256 与本次物理 run 的 manifest 相符。两版提取输出均报 `capacitance 1fF`。六位小数的复查使用 `report_check_types -max_capacitance -violators -digits 6`，且原报告与复查的引脚集合相同。原 STA 的 SPEF 标注状态也复现，基线 / DMA 分别有 4,806 / 5,555 个未标注驱动端，部分未标注为 0 / 0。这些计数未被解释为新增未约束路径。

本表的 Cap 是 OpenSTA 实际用于 max-cap 检查的负载，超限取负 slack 的绝对值，相对超限以允许上限为分母。sink 数来自最终 ODB 的直接输入 pin 和输出端口位，仅计违例驱动当前网段。CSV 保留了下游样例以及最近的可识别边界。当前审计未取得与 OpenSTA Cap 同口径的连线寄生 / pin 负载分解，两个分项均为 unavailable。

## 每版相对超限最大的五条

所有电容值均为 fF。箭头表示综合网表内部可追溯的连接路径。匿名门按所在逻辑锥归类，未将其等同为原 RTL 某一根具名内部网。完整逐级门与引脚路径见 `cones.txt`。

| 版本 | Driver → 网 | Sink | Cap / 上限 | 超限 / 比例 | 上游与下游证据 |
|---|---|---:|---:|---:|---|
| 基线 | `_65084_/ZN` → `_22718_` | 1 | 12.242 / 10.471 | 1.770 / 16.91% | Bank0 的 `b_written` 共 16 个来源位进入 NOR4 归约分支；唯一直接负载为 `_65100_/A1`，下游可达 START 错误判定和 Lite STATUS bit 2。 |
| 基线 | `_67816_/ZN` → `_24784_` | 8 | 30.567 / 26.703 | 3.865 / 14.47% | `u_burst.current_addr[2:3]`、Lite 保存写地址和 `wstrb_saved[3]` 汇入写译码；8 个 AOI22 最终送至 Bank0 A 的 `a_bank[0][248:255]`。 |
| 基线 | `_72815_/ZN` → `_28508_` | 4 | 30.525 / 26.703 | 3.822 / 14.31% | `s_axi_araddr` 的位 7、23 等进入 Lite 读译码；直接加载 3 个 AOI22 和 1 个 buffer，经例如 `_73117_/B1` 到 Lite `s_axi_rdata[11]` 的 D。 |
| 基线 | `_74117_/ZN` → `_29796_` | 1 | 11.875 / 10.471 | 1.403 / 13.40% | Bank0 `b_bank[0][259]` 等存储位进入 Lite 读复用；唯一直接负载为 `_74137_/A2`，经组合门和 hold buffer 到 Lite `s_axi_rdata[3]` 的 D。 |
| 基线 | `_65428_/ZN` → `_23040_` | 7 | 29.987 / 26.703 | 3.284 / 12.30% | Burst 当前地址和 Lite 保存写地址进入共享写译码；下游包括 `a_bank[0][24:30]` 和 `b_written[1][3]` 的更新锥。 |
| DMA | `wire2982/Z` → `net2960` | 183 | 294.621 / 242.310 | 52.311 / 21.59% | `rst_n` → `input149` → `place1364` → BUF_X4；167 个直接 AND2，样本下游含 PE 转发位及 C Burst 的地址、响应寄存器。 |
| DMA | `load_slew2981/Z` → `net2959` | 196 | 292.582 / 242.310 | 50.272 / 20.75% | `rst_n` → `input149` → `place1368` → `place1367` → BUF_X4；190 个直接 AND2，样本下游为多个 PE 的 A/B 转发寄存器。 |
| DMA | `_71962_/ZN` → `_29873_` | 9 | 29.161 / 26.703 | 2.458 / 9.21% | `u_c_burst.current_addr[3]` 和 DMA `c_received` 经 C 地址接口汇入选择锥；例如经 `_73051_/A` 到 C Burst `s_axi_rdata[1]` 的 D。 |
| DMA | `_71822_/ZN` → `_29735_` | 6 | 27.888 / 26.703 | 1.185 / 4.44% | C Burst `active/current_addr[4]` 和 DMA `c_received[2/4]` 同属上游；下游到 C Burst `s_axi_rdata[15]` 等位的 D。 |
| DMA | `wire2980/Z` → `net2958` | 109 | 252.641 / 242.310 | 10.331 / 4.26% | `rst_n` 经 `input149`、反相器 `_63476_` 和两级 place buffer 到该 BUF_X4；99 个直接 NOR2，样本下游为 PE `psum_out` 累加位的复位门。 |

基线绝对超限最大的是 `_76400_/ZN`（C Burst 选数锥），68.850 / 63.324 fF，超限 **5.526 fF**。以上排序按百分比。35 个违例引脚及其网名均未命中两版已有布线后 setup/hold 前五条或 DMA 的附加定向最差路径报告。某个 RTL 信号出现在这些路径的上游，不能视为实际违例网段命中最差路径。

## 跨版本归类与 V3 裁决

| 逻辑类别 | 基线 | DMA | 匹配依据与判断 |
|---|---:|---:|---|
| C Burst 地址选择与 C 数据复用 | 7 | 3 | 两版从 `u_c_burst.current_addr/active` 或 C 结果位追到 `u_c_burst.s_axi_rdata`。基线 `_76702_` 与 DMA `_71962_` 是同类锥。复用 `axi_c_burst_read_slave.sv` 的 `data_addr` 广播和 `selected_data` 归约时，仍建议核查随 N² 增加的地址选择负载。 |
| `cycle_idx` → feeder → 边界 PE | 1 | 1 | 基线 `_60968_` 从 `cycle_idx[1:2]` 和 A bank 数据到 PE(0,0) 的转发位。DMA `_53631_` 从 `cycle_idx[0:2]` 到 PE(1,0) 多个位。是同一个 feeder 时序和选数机制的局部逻辑锥，若扩阵列应提前评估周期译码的分发。 |
| A/B 写地址与 lane/bitmap 译码 | 11 | 1 | 两版从 Burst 当前地址或 Lite 保存地址到 bank D 和 written map。DMA `_64962_` 到达两个 bank 的 A/B `written[*][39]` 以及 Bank0 的 A 数据位。若 V3 增加 bank 且保留共享前置译码，应核查此分支的负载。其余单元素写使能多为局部负载。 |
| 同步复位分发 | 0 | 3 | DMA 三个工具插入 BUF_X4 都由外部 `rst_n` 经 buffer 或反相级驱动。负载分布在多个 PE，且一支进入 C Burst 控制。同步复位随复制的 PE 和控制寄存器增长，是优先关注的共享控制。active-operation false path 只限定时序分析范围，max-cap 仍有效。 |
| Lite 读地址译码 / 读取复用 | 7 | 0 | 基线从外部 Lite AR 或 bank/bitmap 位到 Lite 的读响应。DMA 集成的内部 Lite 用于控制和状态，两版露出的接口及综合锥不同。差值不能直接归因为物理优化。 |
| Bank ready bitmap 归约 | 1 | 0 | `b_written[0]` 的归约子门仅有 1 个直接 sink，属局部物理负载候选。没有跨版重复或直接高扇出证据。 |

匹配按 RTL 来源和下游功能进行，不能把两版匿名物理实例做逐网配对。没有识别到 `active_bank` 本身、独立的 DMA FIFO 控制网或外部主存 I/O driver 直接超限。部分 DMA C 选数网的上游包含 `c_received`，这与 FIFO 控制自身超限是不同归属。单 sink 的 bitmap 或 Lite 读树支路即便相对超限较大，也不能凭 sink 数断定线长或寄生主导。

## 复核命令和证据

```bash
audit=build/openroad/v2_dma_physical/run.Hj1TtEdX/max_cap_audit
ORFS_ROOT=/path/to/OpenROAD-flow-scripts bash scripts/run_v2_dma_max_cap_audit.sh
python3 scripts/summarize_v2_dma_max_cap_audit.py "$audit"
```

原始物理证据在 `build/openroad/v2_dma_physical/run.Hj1TtEdX/<variant>/`，其中 `final/electrical.rpt` 是原列表，`final/{setup,hold}_top5.rpt` 是已有时序路径，`work/results/nangate45/<variant>/base/6_final.{odb,sdc,spef,v}` 是最终产物。复查数据在同批次 `max_cap_audit/<variant>/` 下，包括 `max_cap.rpt`、`extract.log`、`connectivity.tsv` 和 `cones.txt`。[逐条 CSV](max_cap_violations.csv)包含全部 35 条违例。

上面的命令复核存档批次及其引脚归类。重新跑物理流程会产生新的批次目录。新批次可以沿用 Tcl 提取方法，物理引脚和逻辑锥需要重新核对。物理流程命令见[实验汇总](summary.md)。
