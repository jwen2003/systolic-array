# V3 Cycle Model v0.1 契约

## 阵列和同步边界

物理阵列为 N×N，逻辑 A、B、C 均为 N×N，K=N。支持 N=1、2、4、8。输入为 signed INT8，每次 MAC 后按 INT18 回绕。抽象写回存放的是 INT18 符号扩展到 INT32 的数值。Golden 先用任意精度整数求完整点积，再取模并解释符号。

沿 $t$ 读取当前链路和局部状态，MAC、注入、结果提交的时间戳均记为提交沿 $t$。相邻 PE 最早在 $t+1$ 读取这份转发数据。每个 PE 每沿最多一次 MAC。身份标签包含任务、epoch、逻辑坐标和 k，仅用于守恒和配对校验。已提交完毕的结果和所有中间 trace 不提供额外数据通路容量。

- **OS**。A 向右，B 向下，每个 PE 累加自己的 C。Non-overlap 在任务启动沿清全阵列，Overlap 在本地首 MAC 初始化，通过末 MAC 同沿提交完成值，并在本地释放累加器。新任务必须错开每行/列的注入，通过显式碰撞检查。
- **WS**。PE(k,j) 持有 B[k,j]。A 向右，INT18 psum 向下，顶行使用零 psum，底行提交结果。Loader 从目标底行开始逐拍注入，权重单跳向下，直到全部就位并核对 epoch、坐标和值。换 epoch 之前所有旧任务都已完成，装载期间没有 MAC。
- **结果收集**。模型假设所有当拍完成值均可直接写入各自任务已预留的槽位。没有隐式 PE staging。Bank 端口分析离线进行，潜在冲突不参与控制。真实 collector 若不能保证该写入能力，需要显式暂存或停顿机制。

## 调度与所有权

| 模式 | 启动规则 | 结果所有权 |
|---|---|---|
| `continuous_stream` | Non-overlap 等空阵列，Overlap 允许同一 epoch 按 N 拍最小注入间距进入，均检查槽位 | 无 DMA 的理想实验在完成沿收尾并释放研究用 Tile。有限实验持有至 ACK |
| `v2_independent` | 单任务、单结果 Tile，沿前所有权已释放、阵列空且目标输入就绪才接受 START | DMA 收完当前 Tile 后才可 ACK，后续 START 必须看到 ACK 已生效 |
| `candidate_overlap_contract` | 接受独立任务命令和 Core 启动同沿，允许多个任务在途，每任务独立预留整 Tile | 仍在 DMA 收齐后 ACK，允许前一任务未 ACK 时已有其他任务在途 |

V2 的依据是 Device 写命令在 IDLE、Core 非 busy 和目标 bank ready 时才能 START，DONE 有尚未结束的读传输时不能 ACK。C Burst 的最后响应握手与 ACK 同沿，仍按沿前 busy 拒绝 ACK。DMA 等到最终 C beat 才发 ACK，等到 ACK 成功响应且输入齐备才发下一 START，批次成功还需所有主存写响应成功。独立模式保留这些依赖顺序，把输入视作已经预装完成，把 ACK 接受和成功响应压缩成一个模型事件。AXI 握手、控制路径拍数、STATUS 轮询、DMA 实际突发和输入传输未建模。WS 在独立组中沿用的是同一所有权策略，属于架构对照。 [V2 Device](../../rtl/wrapper/systolic_dual_bank_device.sv) · [C Burst 所有权](../wrapper/21_dual_bank_c_burst_read_experiment-EN.md) · [V2 DMA RTL](../../rtl/wrapper/systolic_batch_dma.sv) · [V2 事务周期模型](../../sim/modeling/dual_bank_readback_model.py)

槽位沿前空闲才可预留，经历 `RESERVED_FILLING → COMPLETE → HANDOFF_IN_PROGRESS → HANDOFF_COMPLETE`。最后一个 C 元素进入 DMA 后，下一沿产生 ACK 并释放槽位。由于预约使用沿前所有权，最早再下一沿才能复用释放的槽。容量列记录整 Tile 预留元素，occupancy 记录当前仍持有槽中已经写入的元素，unread 单列。CSV 同时给出收集后、消费前峰值口径及沿后槽位值。

DMA 只从完整 Tile 按 row-major 接收，使用有界 FIFO，按沿前空位分配接收额度。同沿从 FIFO 出队的空间下一沿才能用于接收。写回从沿前 FIFO 流式取出，写带宽独立于接收带宽。每 Tile 一次抽象完成响应，同一时间最多一组主存写事务，写回 staging 属于目的主存。写回末元素后的响应延迟独立，FIFO 可持有后续任务。错误注入使指定任务无成功事件，整个批次失败。错误用例在最后一组注入，本模型未验证 V2 的错误恢复或终止协议。

随机接收采用独立于握手的固定 seed 绝对周期日历，每七拍至少一次允许接收。周期限制、接收背压和注入等待可在同拍出现，停顿原因计数允许重叠。其余状态均有 20,000 拍超时保护。

## 报表时间

- `total_cycles` 从周期 0 到最后一次完成或错误，以首尾均计入。理想模式无 DMA，止于最后 MAC。
- `array_batch_window` 从周期 0 到最后 MAC，含装载、空泡及跨任务等待。`compute_window` 从首 MAC 到末 MAC，排除首次预装，但包含其间等待。
- 每任务独立 22 拍窗口是 N8 时首末 MAC 含首尾。阵列利用率以 MAC 数除以物理 PE 数乘指定窗口；三种分母分列。
- `accepted_cycle` 代表 collector 收下结果，`dma_accepted_cycle` 是后续 DMA 接收。空字段表示不适用。Batch 结果窗口、逐拍生产和物理/逻辑输出位置都源自同一执行记录。

[实验结果](../../reports/v3_cycle_model/summary.md) · [搬运代价解析参考](analytical_model.md)
