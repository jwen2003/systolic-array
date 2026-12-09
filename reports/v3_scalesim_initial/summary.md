# V3 第一轮 SCALE-Sim 架构建模

四组 dense GEMM 均在相同 8×8 阵列上完成。共享 B 时，OS 与 WS 都从 DRAM 读取 64 个 B 元素，SRAM 侧则分别读 512 和 64 个。波前方面，OS 每 22 拍起一组 M 行，WS 在一块权重装载后每 8 拍起一组。这两个差异同时影响共享 B 的周期对照。[解析模型](../../docs/v3/analytical_model.md) · [环境与故障记录](environment.md)

## 配置与产物

单核、dense、CALC、自定义 layout 关闭，A/B/C 各配置 64 KiB；双缓冲的 active fraction 为 0.5。最大矩阵足迹仍远小于单个半区。四组均记录零 stall。未启用稀疏、Ramulator 或 Accelergy。统计单位为周期，未引入 400 MHz 的物理时钟假设。

拓扑行格式为 `Layer,M,N,K,`，其中 SCALE-Sim 的 N 是本文的输出列 P，末尾逗号用于满足该 tag 的 parser。单组 $A[8,8]\times B[8,8]$ 与 $A[64,8]\times B[8,8]$ 各是一层。后者沿 M 拼接了八块 A，模型里没有八次独立任务的 START、ACK、结果所有权或背压。

```bash
bash scripts/setup_v3_scalesim.sh
bash scripts/run_v3_scalesim.sh
```

runner 在 `build/v3/scalesim/run.*/` 创建独立目录。每组有实际 config、topology、layout、命令、stdout、stderr、三份原始报告与六份 SRAM/DRAM trace。首轮可用数据为 `run.yhEQdzSA`。从空目录重装的独立复跑为 `run.4Vw6dRzN`。已归档[对照 CSV](comparison.csv)、[按 M 分组的 trace 时间窗](m_stream_windows.csv)与[原生报告](native/)。

## 实测数据

| 实验 | M/K/P | 有效 MAC | 含 prefetch 原生周期差 | 原生 Total Cycles | trace 窗口（含首尾） | Stall | Mapping / Compute / Overall (%) |
|---|---|---:|---:|---:|---:|---:|---|
| exp01_os_single | 8/8/8 | 512 | 94 | 21 | 22 | 0 | 100 / 36.36 / 38.10 |
| exp02_ws_single | 8/8/8 | 512 | 102 | 29 | 30 | 0 | 100 / 21.62 / 27.59 |
| exp03_os_shared_b | 64/8/8 | 4096 | 304 | 175 | 176 | 0 | 100 / 36.36 / 36.57 |
| exp04_ws_shared_b | 64/8/8 | 4096 | 214 | 85 | 86 | 0 | 100 / 68.82 / 75.29 |

| 实验 | SRAM A/B/C 原生计数 | SRAM A/B/C trace 有效元素 | DRAM A/B/C 原生与 trace | 外部换算 DRAM A/B/C（字节） |
|---|---|---|---|---|
| exp01_os_single | 64/64/80 | 64/64/64 | 64/64/64 | 64/64/256 |
| exp02_ws_single | 64/64/64 | 64/64/64 | 64/64/64 | 64/64/256 |
| exp03_os_shared_b | 512/512/640 | 512/512/512 | 512/64/512 | 512/64/2048 |
| exp04_ws_shared_b | 512/64/512 | 512/64/512 | 512/64/512 | 512/64/2048 |

原生平均带宽逐端口保存在 CSV。trace 峰值按同周期非 `-1` 地址计数，四组 SRAM A/B/C 均为 8/8/8 元素/拍，DRAM 均为 10/10/8。独立端口的峰值不代表共享物理总线所需带宽。

## 源码与统计边界

下列 Python 模块均位于固定[上游版本](https://github.com/scalesim-project/SCALE-Sim/tree/7fd972e7c650e81c77294c9433143a282235c5e7)的 `scalesim/` 目录下，部分条目保留了包路径前缀。

| 问题 | 源码依据与结论 |
|---|---|
| GEMM 维度与 OS | `scalesim/topology_utils.py::load_arrays_gemm` 读取 `M,N,K` 后构造等价 im2col。 `compute/systolic_compute_os.py::set_params` 在物理行映射 M、列映射 P，K 随时间送入。`create_ifmap_demand_mat`、`create_filter_demand_mat` 和 `create_ofmap_demand_mat` 分别拼接独立的 skewed fold，含填充和输出排空。 |
| WS 与权重装载 | `compute/systolic_compute_ws.py::set_params` 把 K 映射到阵列行、P 映射到列，让 M 沿时间流动。对本轮 K=P=8，只有一个 K/P fold。`create_filter_demand_mat` 逆序注入 B，`create_ifmap_demand_mat` 在流入 A 前插入 8 个空行，`create_ofmap_demand_mat` 以 $2N-1$ 行为前缀再做 skew。此权重注入位于阵列 demand 窗口内，和 DRAM prefetch 是不同事件。 |
| 周期与 stall | `scalesim/memory/double_buffered_scratchpad_mem.py::service_memory_requests` 从 0 逐行处理 demand，累积每行各端口相对基础访问延迟的最大 stall，`Total Cycles` 取最后的 OFMAP 服务周期索引。 `scalesim/single_layer_sim.py::calc_report_data/get_compute_report_items` 的 `Total Cycles (incl. prefetch)` 是 DRAM 最末 C 写周期减最早 A/B 读周期，未加 1。四组 DRAM trace 首行均为 −66，即该原生口径的窗口起点，末行为 28/36/238/148。独立 `Compute Cycles` 列不存在，stdout 的同名标签引用原生 `Total Cycles`。 |
| 利用率 | `single_layer_sim.py::calc_report_data` 的 Overall 为有效 MAC ÷ (64 × 原生 Total Cycles)。Mapping 和 Compute Util 是 compute model 的 fold 平均。前者来自 fold 使用的 PE 比例，后者来自 fold 有效 MAC ÷ (64 × 该模型自己的估计 fold 周期)。OS 每 fold 除以 22，WS 的公式从 B demand 的行数加列 skew 得到 $M+29$，即 37/93 拍。WS 的 Compute Util 分母因此不同于本轮 trace 的 30/86 拍。 |
| CALC、USER 与带宽 | `scale_config.py::read_conf_file` 解读 `InterfaceBandwidth`。`single_layer_sim.py::run` 在 CALC 使用 `ReadBufferEstimateBw` 并按需估计 prefetch，原始默认 A/B 后备端口为 10 words/cycle，C 为阵列列数 8。USER 分支把 A/B 的 `IfmapSRAMBankBandwidth`、`FilterSRAMBankBandwidth` 用作对应 backing-buffer 带宽，`Bandwidth[0]` 用于 C。启用自定义 layout 时还可用 SRAM bank/port 参数；本轮未启用。原生 SRAM 平均以 demand 计数除以 `Total Cycles`，DRAM 平均以原生端口计数除以端口起止的含首尾跨度。 |
| 原生单位与 OS C 计数 | `single_layer_sim.py::run` 固定 `word_size=1` 字节。 `compute/operand_matrix.py::calc_ifmap_elem_addr/calc_filter_elem_addr/calc_ofmap_elem_addr` 生成逻辑元素索引加各自 offset，trace 不是本项目 AXI 的 byte address。OS 的 `create_ofmap_demand_mat` 除有效输出外，每 fold 还把矩阵高加宽（16）累计到 `ofmap_writes`，相应多出的 16/128 不对应有效 trace 写地址。保留原生计数，并单独按 trace 换算 A/B 为 1 字节、C 为 4 字节。 |
| 跨层驻留 | `scalesim/simulator.py::run` 为每层构造一个新的 `single_layer_sim`，其构造器创建独立的 memory system。 `single_layer_sim.py::run` 也按层建立 compute model。此入口没有跨 layer 复用 SRAM 或 PE-local B 的状态。 |

该版没有彼此独立的 INT8、INT18、INT32 宽度建模。它跟踪时序和逻辑地址，未验证数值、溢出及符号扩展。有效载荷字节换算仅用于外部分析，未反向修改带宽或容量配置。PE 间纵向传输及 weight loader 内部移位的 trace 不受支持。

## 与候选解析模型对齐

- **单 Tile。** OS 的 `Total Cycles=21` 是 0-based 末位置，含首尾为 22 拍。WS 的 30 拍包含首 8 拍注入权重，剩 22 拍。SRAM 服务时间里 B 的有效范围是 1–8、A 是 9–23、C 是 15–29。A/B 的读服务索引比 demand 多 1 拍，故分析用 C 的完整行窗口作统一边界。
- **共享 B 的层级。** 两版 DRAM 都覆盖相同的 64 个 B 逻辑地址，每地址只出现一次。OS 的 B SRAM trace 中这 64 个地址各出现 8 次，WS 每地址一次且只在 1–8 拍出现。它支持 OS 在模型的片上缓冲层复用，WS 还在单个连续 compute fold 中省去后续 B 重注入。trace 无法逐 PE 确认权重寄存器的生命周期。两版在外部换算后均为 2624 字节，与解析有效载荷一致。
- **重叠。** M=64 时，OS 的 8 行 A 分组起点是 1、23、45、67、89、111、133、155。实测 176 对齐非重叠解析模型，未实现理想重叠的 78。WS 的对应起点是 9、17、25、33、41、49、57、65，连续相邻分组的有效 A 时间窗重叠 7 拍。实测 86 与 $8+22+7\times8$ 相符。这是一个 M 流中的 8 行分组相位，WS 模型只有一个 fold，不能作为独立任务之间启动间隔的证据。WS 非重叠的 184 是另外一种调度假设，未运行。
- **模型范围。** 本轮只验证了理想供数条件下的一块 K/P 权重与两个 M 长度。OS/WS 的片上注入差异可以指导候选地址序列和先装 B、后流入 A 的周期设计。22/86 等周期不含真实控制接口、DMA、结果 ownership 或外部背压。解析估计的 PE 间 28,672/64,512 bit、首次装载的 1,792 bit 与能耗代理临界值 10.5 未在此模拟器实测。

下一轮优先用最小周期模型区分同一片上 B 的连续流与多次独立提交，并对 OS 和 WS 施加相同的波前接纳、结果容量与背压条件。再用候选 PE/loader 的事件 trace 检验权重与部分和逐跳计数。本轮止于建模和结果审计。
