# V3 非方形 GEMM 映射与统计边界

本轮比较固定 8×8 阵列上的 $A[M,K]\times B[K,P]=C[M,P]$，将 M、K、P 设为独立逻辑维度。SCALE-Sim `topology_utils.py::load_arrays_gemm` 读取 `Layer,M,N,K,`，其中原生 N 对应本文 P。末尾逗号保留。

## 源码与 trace 对齐

以下行为来自固定 [上游源码](https://github.com/scalesim-project/SCALE-Sim/tree/7fd972e7c650e81c77294c9433143a282235c5e7) 的 dense 路径。每个 fold 的 `set_params` 决定空间维度，`create_ifmap_demand_mat`、`create_filter_demand_mat` 和 `create_ofmap_demand_mat` 生成逐拍矩阵。表中的每 fold 窗口写法只适用于本轮固定 8×8 模型；已与全部 37 组 SRAM trace 行数逐项核对。

| 模型 | PE 行 / PE 列 / 时间维度 | 原生 fold 数 | 每 fold 窗口 | 跨 fold 的重读 |
|---|---|---|---|---|
| OS | M / P / K | $\lceil M/8\rceil\lceil P/8\rceil$ | $K+14$ | A 随 P fold，B 随 M fold |
| WS | K / P / M | $\lceil K/8\rceil\lceil P/8\rceil$ | $M+22$ | A 随 P fold，每个 K/P fold 加载自己的一份 B |
| IS | K / M / P | $\lceil K/8\rceil\lceil M/8\rceil$ | $P+22$ | B 随 M fold，每个 K/M fold 加载自己的一份 A |

- **OS。** `compute/systolic_compute_os.py` 用 M 形成行 fold、P 形成列 fold。A/B 加后缀和 skew，C 用 $K-1$ 的前缀与完整物理高度/宽度排空后拼接下一 fold。M 或 P 小于 8 只减少有效空间映射，仍保留物理阵列的定长间隔。例：1/8/8 的 A 只有 1 条有效 SRAM lane，8/8/1 的 B 和 C 都只有 1 条。K 从 8 缩到 1 时空间仍满，时间窗口从 22 降至 15。
- **WS。** `compute/systolic_compute_ws.py` 的 `row_fold_demand_matrices` 用 K，`col_fold` 用 P。每个 K/P fold 先沿 K 逆序注入 B，随后 A 沿 M 流式进入。K 尾 fold 补 `-1`。K=1 时 B 只有 1 拍有效注入，但 A 仍等到装载前缀之后进入，固定的窗口不会因 K 尾部或 P 尾列缩短。M 是时间维度，M=1 的 mapping 仍可为 100%。
- **IS。** `compute/systolic_compute_is.py::set_params` 令 `Sr=K`、`Sc=M`、`T=P`。A 转置为 K×M 后按 K 逆序装入，B 沿 P 流。1/8/8 的 A、C 都只占 1 条有效 SRAM lane。8/8/64 的 A 仍只装 64 个元素，且只有一个 fold。

空间 mapping efficiency 是每个 fold 使用的 PE 比例再取平均。对于 9/9/9，两种调度都有 8×8、8×1、1×8 和 1×1 四块空间映射，平均为 81/256，即 31.64%。时间利用率另以有用 MAC 除以总 PE-cycle。7/7/7 的 49/64 是 76.56%，仍有明显 fill/drain 和装载空拍。逐 fold 的有效 lane 和全无效行可查阅[分段 trace 摘要](../../reports/v3_scalesim_shape_sweep/fold_windows.csv)。

## K fold 输出与计数口径

- OS 在本轮原生调度下沿时间遍历完整 K，每个逻辑 C 只产生一次有效写需求。`systolic_compute_os.py::create_ofmap_demand_mat` 还按 padding 后 C block 的高加宽累计 `ofmap_writes`。16 组 OS 的报告与有效 trace 差值都为每 fold 16，包括边界 fold。原生 C SRAM 平均带宽也继承该计数。
- WS 和 IS 的 `create_ofmap_demand_mat` 在每个 K fold 构造同一个输出块地址，未区分“中间值”和“最终值”。WS 8/64/8 的八个 fold 各发 64 次 C SRAM 写，逻辑 C 唯一地址只有 64 个，DRAM trace 也有 512 次 C 写。17/33/65 的 WS 有 5 个 K fold，对同一 1,105 个逻辑 C 地址写入五遍。 `memory/double_buffered_scratchpad_mem.py::service_memory_requests` 调用 A/B read buffer 和 C write buffer。`memory/write_buffer.py::service_writes` 和 `empty_drain_buf` 服务地址队列，路径中没有 C/psum 回读、合并运算、位宽或留存时机的模型。
- 因此可确认的是**重复输出地址写需求以及该工具将它们排入 DRAM 写队列**。这些条目没有数值语义，无法用来推断真实硬件必须做同样次数的 DRAM 写，也无法证明跨 K fold 的 INT18 正确性。后续模型需要显式确定 partial-sum 所有权、片上保留与溢写路径、加法位置、最终回写时机及位宽。

`Total Cycles` 是 SRAM OFMAP 的末服务索引，inclusive window 从该 trace 首行到末行，包含 WS/IS 装载与全无效 demand 行。`Total Cycles (incl. prefetch)` 是最晚 C DRAM 周期减最早 A/B DRAM 周期的原生差值。三种口径都保留。使用数学 MAC 除以 64 × inclusive window 得到 effective utilization，保留原生 Compute Util 和 Overall Util 供核对。有效 trace 只计非 `-1` 地址槽，用词单位为逻辑 1 byte 建模字。外部 INT8/INT32 换算只表示有效载荷；PE-to-PE 链路、INT18、控制事件及数值行为不在这次模拟范围内。

[实验与图表](../../reports/v3_scalesim_shape_sweep/summary.md) · [方形调度对照](../../reports/v3_cycle_model/summary.md) · [第一轮 SCALE-Sim 口径](../../reports/v3_scalesim_initial/summary.md)
