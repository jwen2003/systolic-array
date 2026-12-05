# V2 DMA 实验

[English](22_dma_experiment-EN.md) | [简体中文](22_dma_experiment-zh_CN.md)

## C++ 调度仿真

两轮均复用现有双 bank wrapper、packed A/B 和 32-bit C Burst Read。C++ 为每批 20 组提供调度和主存服务模型，使用 4-word FIFO、单笔主存写 outstanding 和末 W 到 B 两拍的延迟。表中周期从批次提交计到最后一次成功的主存 B 握手。每档主存配置下，Host 0 与 DMA 的 trace 一致。

| 尺寸 | 主存 W 接收机会 | DMA / Host 0 | Host 8 | Host 32 |
|---|---|---:|---:|---:|
| N32/K32 | 每拍 | 26,937 | 27,089 | 27,545 |
| N32/K32 | 每两拍 | 46,062 | 46,214 | 46,670 |
| N16/K64 | 每拍 | 12,041 | 12,041 | 12,041 |
| N16/K64 | 每两拍 | 13,422 | 13,574 | 14,030 |

N16/K64 每拍有一个 W 接收机会时，下一 bank 的装载在每次交接中覆盖最多 161 拍 Host 反应延迟。等待 162 拍使整批增加 19 拍。模型计数中，Host 与 DMA 的软件控制操作分别为 40 和 2 次，CPU 执行时间不在测量范围内。旧配置的 24,434 / 12,009 拍从输入 AW 计到最终 Device ACK，用于校准。[N32/K32 trace 分析](../../reports/v2_dma_scheduling/summary.md) · [N16/K64 trace 分析](../../reports/v2_dma_scheduling/round2_n16k64.md)

## DMA RTL 与物理结果

实验 DMA RTL 自主发起主存事务，并在 Bank0 和 Bank1 上控制两组 N8/K8 任务。集成测试使用行为主存，独立核对两组 signed INT18 结果，并覆盖重叠、C 末拍受阻、主存 B 延迟及注入 SLVERR。DMA 收齐整组 C 后可发 Device ACK，批次成功还需等待最终 Device ACK 响应和所有成功的主存写响应。[RTL 契约与实测事件](../../reports/v2_dma_scheduling/dma_rtl_experiment.md)

| N8/K8 布线后版本 | 功能单元面积 (µm²) | 最差 setup / hold slack (ns) | Max-cap 违例 |
|---|---:|---:|---:|
| C Burst Read 基线 | 86,780.952 | +0.352505 / +0.006443 | 27 |
| DMA 集成 | 89,637.202 | +0.449299 / +0.016023 | 8 |

两版均满足 Nangate45 typical（1.10 V、25 °C）、2.500 ns、提取寄生和 propagated clock 条件下的 setup 与 hold。功能单元面积排除 filler 和 tap，增幅为 3.291%。Detailed-route DRC 和 OpenROAD antenna 均为 0。max-cap 审计识别了两版共有的 feeder 和地址选择逻辑，本轮 DMA 版相对超限最重的是同步复位分发。完整 KLayout DRC、LVS 和布线后形式等价未执行。[物理结果](../../reports/v2_dma_physical/run.Hj1TtEdX/summary.md) · [Max-cap 审计](../../reports/v2_dma_physical/run.Hj1TtEdX/max_cap_audit.md)

## 复现

```bash
bash scripts/run_v2_dma_scheduling.sh all
bash scripts/run_v2_dma_scheduling.sh n16k64
bash scripts/run_v2_dma_rtl.sh
ORFS_ROOT=/path/to/OpenROAD-flow-scripts OPENROAD_THREADS=8 bash scripts/run_v2_dma_physical.sh
```
