# V3 WS 微架构设计输入

## 必须具备

- **权重生命周期**。首版在复用计算前完成逆序装载，验证整块权重坐标、装载完成和 epoch。旧任务排空前禁止换 B。共享 B 的定量收益是少做片上注入。DRAM 去重可同样适用于具备片上 B 缓存的 OS。
- **波前正确性**。Activation 与 psum 每级配对，保持 INT18 回绕及 INT32 host 符号扩展。使用 N8 的独立 golden 和逐拍 valid/epoch 验证，有选择地复用 Cycle Model 测试口径。
- **底行 collector、所有权与流控**。支持峰值 8 C/拍，明确结果属于哪一任务和哪个槽。发 START 前预留可收完的 Tile，DMA 收齐才允许 ACK，整批成功需最后主存响应成功。有限端口如果不能接纳峰值，必须先定义可验证的暂停或额外 staging。
- **层级分离**。Buffer→Array、Device→DMA、DMA→Main Memory 各自测量。共享片上供数公式仍属于候选解析模型，本轮没有用 DRAM 侧 USER 结果验证它。

## 候选优化

| 目的 | 代表配置 | 待验证事项 |
|---|---|---|
| 功能最小化 | 1 Tile | 保持严格所有权并确认 ACK、错误和重试 |
| 初期物理可行性 | 4 Tile，Device 4608 bit INT18，DMA FIFO 独立 512 bit INT32 | 底行按列分 bank、写口和 mux 的面积及路径。在八任务模型中与 5 Tile 同一整批完成时间 |
| 八任务阵列持续注入 | 5 Tile，Device 5760 bit INT18，DMA FIFO 同上 | 检查全部七个 START 间隔、长期写回吞吐与 FIFO credit。L8 的 II=8 不能外推到无限流 |

候选项还包括列定向输出收集、预取调度、DMA 提升持续带宽、解除 write-response 串行瓶颈。若选择改变槽释放定义、引入额外 staging 或提前写出部分结果，应重新核对覆盖、ACK 和错误语义。未校准的搬运代理临界值 10.5 保留作讨论，不用于推断功耗。

## 延期

V4A 优先解决跨 K fold 的 psum 位宽、保存位置、读改写、最终提交边界，以及通用 tiling／映射与资源预算。当前模拟器的重复输出写地址不构成可移植硬件契约。动态 dataflow 切换、规划真实 SRAM macro、共享带宽仲裁器和物理成本验证留到后续架构或 V4B 实验。IS 只保留作长 P 的原生调度对照。

## 下一阶段待裁决

- 候选权重驻留键为 Address + Version。定义写入失效、版本变更、复用命中以及何时允许替换。
- 候选控制为 in-order task issue。用 in-flight counter 管理已接受未排空任务，另外设计独立 pipeline-valid monitor 核对在途状态。复位、异常和同时接受／退休的边沿规则仍待定义。
- 参数化 Activation Banks 与 Result Slots。分别定义 Activation Bank、Weight、Device Result Slot 和 DMA Storage 的拥有者、转移条件和释放事件。
- 保留底行按列 Result Collector 方案，评估逐级传播 Psum Slot ID / Row ID 标签。Feeder、顶部零 psum 与标签注入、collector 流控和错误状态仍待设计与验证。

顶层接口冻结，且阵列、供数、部分和、结果收集和关键控制具备代表性可综合 RTL 后，尽早完成第一轮 P&R。完整 DMA 集成与全量回归无需作为首轮物理检查的前置条件。

[资源实测](../../reports/v3_scalesim_resource_sweep/summary.md) · [结果缓冲实测](../../reports/v3_cycle_model_capacity_extension/summary.md) · [既有 V2 所有权契约](../wrapper/21_dual_bank_c_burst_read_experiment-EN.md)
