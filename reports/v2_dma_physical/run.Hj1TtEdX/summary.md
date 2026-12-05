# N8/K8 C Burst Read 与 DMA 集成物理对照

2.500 ns 布线后 setup/hold 判定为基线 **通过**、DMA **通过**。DMA 集成的最终功能面积增量为 **+2,856.250 µm²（+3.291%）**。以可识别端点归类，全局最差 setup 路径在基线属于 Core counter → feeder / PE，在 DMA 版属于 Wrapper bank select → Core / PE。

| 指标 | C Burst Read 基线 | DMA 集成 |
|---|---:|---:|
| 映射面积（µm²） | 84,767.284 | 88,441.808 |
| 映射单元数 | 46,130 | 44,456 |
| 映射时序单元面积（µm²） | 20,932.338 | 24,029.908 |
| 映射时序单元数 | 4,629 | 5,314 |
| 布线后功能面积（µm²） | 86,780.952 | 89,637.202 |
| 布线后功能单元数 | 47,691 | 45,091 |
| Core 面积（µm²） | 168,814.000 | 176,518.000 |
| Die 面积（µm²） | 171,185.000 | 178,570.000 |
| 最终利用率（%） | 51.568 | 50.940 |
| Max slew 违规 | 0 | 0 |
| Max cap 违规 | 27 | 8 |
| Max fanout 违规 | 0 | 0 |
| Detailed-route DRC | 0 | 0 |
| OpenROAD antenna nets | 0 | 0 |
| OpenROAD antenna pins | 0 | 0 |
| SPEF 未标注驱动端 | 4,806 | 5,555 |
| SPEF 部分未标注驱动端 | 0 | 0 |

WNS / TNS / 违例端点 / 实际最差 slack。时序值单位为 ns。
WNS 采用工具的负裕量口径。

| 阶段 / 检查 | C Burst Read 基线 | DMA 集成 |
|---|---|---|
| 映射后 setup | +0.000000 / 0.000000 / 0 / +0.373709 | +0.000000 / 0.000000 / 0 / +0.443164 |
| 映射后 hold | -0.037322 / -0.525766 / 30 / -0.037322 | -0.026322 / -1.387716 / 53 / -0.026322 |
| 布线后 setup | +0.000000 / 0.000000 / 0 / +0.352505 | +0.000000 / 0.000000 / 0 / +0.449299 |
| 布线后 hold | +0.000000 / 0.000000 / 0 / +0.006443 | +0.000000 / 0.000000 / 0 / +0.016023 |

## 布线后 setup 路径

| 版本 / 查询 | 起点 → 终点 | 归属 | Slack（ns） |
|---|---|---|---:|
| baseline / 1 | u_core.u_controller.cycle_idx[0]$_SDFFE_PN0P_ → u_core.u_array.gen_row[2].gen_col[0].u_pe.psum_out[17]$_SDFFE_PN0P_ | Core counter → feeder / PE | +0.352505 |
| baseline / 2 | u_core.u_controller.cycle_idx[0]$_SDFFE_PN0P_ → u_core.u_array.gen_row[6].gen_col[0].u_pe.psum_out[15]$_SDFFE_PN0P_ | Core counter → feeder / PE | +0.352851 |
| baseline / 3 | u_core.u_controller.cycle_idx[0]$_SDFFE_PN0P_ → u_core.u_array.gen_row[1].gen_col[0].u_pe.psum_out[16]$_SDFFE_PN0P_ | Core counter → feeder / PE | +0.366251 |
| baseline / 4 | u_core.u_controller.cycle_idx[0]$_SDFFE_PN0P_ → u_core.u_array.gen_row[3].gen_col[0].u_pe.psum_out[17]$_SDFFE_PN0P_ | Core counter → feeder / PE | +0.375338 |
| baseline / 5 | u_core.u_controller.cycle_idx[0]$_SDFFE_PN0P_ → u_core.u_array.gen_row[1].gen_col[0].u_pe.psum_out[17]$_SDFFE_PN0P_ | Core counter → feeder / PE | +0.378386 |
| dma / 1 | u_device.u_device.active_bank$_SDFFE_PN0P_ → u_device.u_core.u_array.gen_row[0].gen_col[3].u_pe.psum_out[17]$_SDFFE_PN0P_ | Wrapper bank select → Core / PE | +0.449299 |
| dma / 2 | u_device.u_device.active_bank$_SDFFE_PN0P_ → u_device.u_core.u_array.gen_row[0].gen_col[3].u_pe.psum_out[15]$_SDFFE_PN0P_ | Wrapper bank select → Core / PE | +0.462993 |
| dma / 3 | u_device.u_device.active_bank$_SDFFE_PN0P_ → u_device.u_core.u_array.gen_row[0].gen_col[2].u_pe.psum_out[17]$_SDFFE_PN0P_ | Wrapper bank select → Core / PE | +0.467212 |
| dma / 4 | u_device.u_device.active_bank$_SDFFE_PN0P_ → u_device.u_core.u_array.gen_row[0].gen_col[1].u_pe.psum_out[17]$_SDFFE_PN0P_ | Wrapper bank select → Core / PE | +0.471726 |
| dma / 5 | u_device.u_device.active_bank$_SDFFE_PN0P_ → u_device.u_core.u_array.gen_row[3].gen_col[0].u_pe.psum_out[17]$_SDFFE_PN0P_ | Wrapper bank select → Core / PE | +0.488303 |
| dma / dma_capture | mem_bvalid → u_dma.input_beat[4]$_SDFFE_PP0P_ | DMA | +1.287256 |
| dma / dma_launch | u_dma.matrix[0]$_SDFFE_PP0P_ → mem_araddr[31] | DMA | +0.782529 |
| dma / fifo_capture | u_device.u_c_burst.active$_SDFFE_PN0P_ → u_dma.fifo[1][30]$_DFFE_PP_ | DMA | +1.531823 |
| dma / control_capture | mem_bvalid → u_dma.input_state[2]$_DFF_P_ | DMA | +1.290350 |

路径归属依据展开后的寄存器和端口名。路径 CSV 保留映射后与布线后的查询摘要和原始文件位置。
功能面积沿用前轮的 ORFS stdcell 指标，扣除 tap。该指标已排除 filler。DMA 的面积增量按集成 Top 计算。

## 条件、覆盖与复现

两版均从同一输入快照 fresh 综合并完成 floorplan、placement、CTS、global route、detailed route、寄生提取和 GDS 输出。Nangate45 typical 1.10 V、25°C，时钟 2.500 ns，uncertainty 0.050 ns，I/O max/min 0.250/0 ns，input transition 0.050 ns，output load 0.010 pF。目标利用率 50%，长宽比 1，density addon 0.10。两版共用 Nangate45 的信号路由 metal2–metal10，时钟最低 metal4，I/O 水平/垂直为 metal5/metal6，并使用相同的默认布局布线策略。
OpenSTA 报告电容单位为 1 fF，SDC 因而将 0.010 pF 写为 10 fF。早期流程的裸数值 0.010 在此单位下实际更小，本报告只比较本次统一负载的两版。
映射 STA 使用 5K_hvratio_1_1 wire-load 和理想时钟。最终 STA 使用各自同一 run 的 final ODB、SDC、SPEF 并传播时钟。同步低有效 reset 沿用 active-operation false path，适用于复位稳定的评估。
SPEF 标注行按 OpenSTA 报告原样计数。该计数和功能路径约束覆盖是两个独立检查。
功能端口和端点覆盖（映射 / 布线）为基线 complete / complete，DMA complete / complete。
基线约束 243 个功能输入位、83 个输出位，DMA 约束 139 个功能输入位、136 个输出位。展开核对了两个 512-bit 输入矩阵、64 个 18-bit PE 结果、活跃 packed 译码以及 DMA 端口、FIFO 和控制逻辑。
映射后查询匹配 72 个 FIFO 数据 D 引脚和 23 个 DMA 状态 D 引脚。
ORFS 为 6101364b2d7909dd797e1e3e7f80695401cfa4e4，镜像与前轮固定 digest 相同。实测前端 Yosys 0.68+136、映射 Yosys 0.68+post、OpenROAD 26Q3-1305-gf552262465、OpenSTA 3.1.0，与前轮记录一致。

    ORFS_ROOT=/path/to/OpenROAD-flow-scripts OPENROAD_THREADS=8 bash scripts/run_v2_dma_physical.sh
    bash scripts/run_v2_dma_physical.sh --summarize build/openroad/v2_dma_physical/run.Hj1TtEdX
    bash scripts/run_v2_dma_rtl.sh

实际运行及输入快照位于 build/openroad/v2_dma_physical/run.Hj1TtEdX/。manifest 记录 ORFS commit、工具版本、镜像和线程。source_sha256.txt 记录快照的哈希。
物理检查包括 DRT 和 OpenROAD antenna。沿用 LEC_CHECK=0。完整 KLayout DRC、LVS、形式等价和 Fmax 扫描未执行。
