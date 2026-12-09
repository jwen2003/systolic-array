# V3 SCALE-Sim 带宽与容量口径

本次审计限定于官方 `v3.0.0`、commit `7fd972e7c650e81c77294c9433143a282235c5e7` 的 dense、无 Ramulator、关闭自定义 layout 路径。

| 问题 | 源码证据与实验含义 |
|---|---|
| CALC / USER | `scalesim/scale_config.py::read_conf_file` 解析 `InterfaceBandwidth`。`single_layer_sim.py::run` 和 `memory/double_buffered_scratchpad_mem.py::set_params` 在 CALC 使用 `ReadBufferEstimateBw`，按访问集合和需求期限排出预取。在 USER 使用 `read_buffer` 和运算模型给出的 prefetch matrix。CALC 的 A/B 初始默认 10，后续可以估计，C 默认等于阵列列数。 |
| USER 字段与层级 | `single_layer_sim.py::run` 将 `IfmapSRAMBankBandwidth`、`FilterSRAMBankBandwidth` 分别传给 A/B 的 backing-buffer 带宽，`Bandwidth[0]` 给 OFMAP drain。虽然前两项名字含 SRAM bank，本配置的实现是在 DRAM 侧打包每拍的预取行。三路独立，没有 A/B 或 DRAM 读写共享预算。 `read_port.py::service_reads`、`write_port.py::service_writes` 在关闭 Ramulator 时只加固定延迟，不另外仲裁共享链路。 |
| SRAM → Array | `read_buffer.py::service_reads` 在自定义 layout 打开时还可模拟各 operand 的 bank／port 冲突。当前固定配置关闭它。dense 预取速率旋钮不限制 SRAM 命中后的 A+B 总发射量。共享 SRAM 读口的平滑带宽上限和共享 DRAM 链路均无直接支持。 |
| 单位与容量 | `single_layer_sim.py::run` 固定 `word_size=1` 字节，SRAM 配置整数乘 1024，active fraction=0.5。A/B active、prefetch 名义各半，C 按 active/drain 各半。一个 word 是逻辑元素。trace 地址不是项目 AXI byte address，INT8/INT18/INT32 的物理代价不在计算中。 |
| 预取及停顿 | `read_buffer.py::prefetch_active_buffer` 从负周期安排初次预取。初次预取的跨度可以增加含预取周期差而不增加阵列 stall。`prepare_hashed_buffer` 以集合粒度管理 A/B 命中，`new_prefetch` 在缺失时推进区间，后续预取可能挡住 demand。CALC 的 set 大小来自 `read_buffer_estimate_bw.py::set_params`，会随容量变化，不能视为固定速率的容量扫描。 |
| 排空与时间 | `write_buffer.py::service_writes` 在已有 drain 阻挡且无空间时等待。`double_buffered_scratchpad_mem.py::service_memory_requests` 每行叠加 A/B/C 额外等待的最大值，输入基础 hit latency 不另计为 stall。取最后一个 C SRAM 服务周期索引作为 `Total Cycles`，然后可继续排空 C。`single_layer_sim.py::calc_report_data` 用末次 C DRAM 减最早 A/B DRAM 得到含预取周期差。它不含真实 Host/AXI/DMA 调度。 |

USER 的行级 trace 可有原生计数和有效地址数不同：`read_buffer.py::prefetch_active_buffer/new_prefetch` 先按标称请求行累计访问，行末可能含 `-1`。预取矩阵还可包含重复的合法任务地址，必须逐地址区分填充与重读。容量实验以 trace 有效槽位与唯一地址为证，同时记录原生计数。

候选 $U_{OS}=\min(1,BW_{local}/(2N))$ 和 $U_{WS}=\min(1,BW_{local}/N)$ 讨论的是 **共享片上 Buffer → Array** 的稳态有效 INT8 供给。N8 时对应 16 与 8 B/拍，WS 公式从权重到位后起算。本轮 USER 实验仅约束独立 DRAM 侧端口，不能直接验证这一共享片上模型。

[原生资源扫描](../../reports/v3_scalesim_resource_sweep/summary.md) · [跨 K fold 的统计限制](shape_mapping_analysis.md)
