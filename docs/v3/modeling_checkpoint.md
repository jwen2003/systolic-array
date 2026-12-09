# V3 Architecture Modeling Checkpoint

架构建模与第一轮设计空间评估已完成，WS 微架构设计进行中。本提交记录模型、仿真、可复现参数和已知局限。WS RTL、V3 综合和布线后验证仍待开展。

## 证据索引

| 阶段 | 正式矩阵或验证边界 | 证据 |
|---|---|---|
| 解析架构 | 方形共享 B，OS/WS 同调度比较，逐跳与分层带宽推导 | [解析模型](analytical_model.md) |
| SCALE-Sim 首轮 | 4 组 OS/WS。区分 Git tag v3.0.0 与 package metadata 2.0.2 | [报告](../../reports/v3_scalesim_initial/summary.md) · [固定环境](../../reports/v3_scalesim_initial/environment.md) |
| Python Cycle Model v0.1 | 52 组，6 项自动化测试。独立整数 golden、INT18 回绕、配对、MAC count、epoch、所有权和写回错误 | [契约](cycle_model_contract.md) · [报告](../../reports/v3_cycle_model/summary.md) |
| Shape Sweep | 32 组 OS/WS，5 组原生 IS。归档空间映射率和实际窗口利用率 | [映射审计](shape_mapping_analysis.md) · [报告](../../reports/v3_scalesim_shape_sweep/summary.md) |
| 带宽与容量 | 109 次 SCALE-Sim 配置运行。保留地址覆盖、填充伪地址及跨 K fold 的 C 写计数限制 | [带宽语义](memory_resource_analysis.md) · [报告](../../reports/v3_scalesim_resource_sweep/summary.md) |
| Python 容量补测 | 10 组，6 组 1–3 Tile 基准复用，4 组 4/5 Tile 新点 | [报告](../../reports/v3_cycle_model_capacity_extension/summary.md) · [所有权时间线](../../reports/v3_cycle_model_capacity_extension/ownership_timeline.csv) |

SCALE-Sim 各阶段共 150 次正式配置运行，跨阶段含重复基准点。Python 初始矩阵与容量补测分别记账，两者共享 6 个基准配置。所有验证复跑均不计入新增配置。原始大批次的运行目录、锁定配置和 trace 口径保留在各报告。版本库保存原始首轮小型 CSV、各组汇总及图表。完整 trace、stdout/stderr 和逐组生成配置位于忽略的 `build/v3/`，可由 runner 重建。

## 复现

在仓库根目录执行。仅在缺少所需环境时运行初始化；形状和资源图表使用[独立绘图环境](../../reports/v3_scalesim_shape_sweep/summary.md)。

```bash
bash scripts/setup_v3_scalesim.sh
bash scripts/run_v3_scalesim.sh
bash scripts/run_v3_cycle_model.sh
bash scripts/run_v3_scalesim_shape_sweep.sh
bash scripts/run_v3_scalesim_resource_sweep.sh
bash scripts/run_v3_cycle_model_capacity_extension.sh
python3 scripts/check_docs.py
```

| 对应 runner | 输入和版本 |
|---|---|
| [环境初始化](../../scripts/setup_v3_scalesim.sh) / [首轮](../../scripts/run_v3_scalesim.sh) | [源码和依赖锁](../../experiments/v3/scalesim/requirements.lock)，上游 commit `7fd972e7c650e81c77294c9433143a282235c5e7` |
| [周期模型](../../scripts/run_v3_cycle_model.sh) | [模型和测试](../../experiments/v3/cycle_model) |
| [形状扫描](../../scripts/run_v3_scalesim_shape_sweep.sh) | [形状表](../../experiments/v3/scalesim_dse/shapes.csv) |
| [资源扫描](../../scripts/run_v3_scalesim_resource_sweep.sh) | [资源矩阵与 trace 解析](../../experiments/v3/scalesim_resource_sweep/run_resources.py) |
| [容量补测](../../scripts/run_v3_cycle_model_capacity_extension.sh) | [容量矩阵](../../experiments/v3/scalesim_resource_sweep/cycle_capacity.py) |

## 恢复点

从 [WS 微架构设计输入](architecture_decision_inputs.md) 继续，把权重驻留键、在途计数与独立 valid 检查、按序 issue、四类资源所有权以及底行结果路由写入候选接口。Feeder、顶部 psum/tag 注入、collector 流控和异常状态仍待决。顶层接口冻结且阵列、供数、部分和、collector 与关键控制具有代表性可综合 RTL 后，立即安排首轮 P&R。完整 DMA 集成和全量回归仍按各自计划推进。
