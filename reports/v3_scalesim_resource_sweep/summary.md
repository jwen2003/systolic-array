# V3 带宽与缓冲容量扫描

**本轮 USER 旋钮约束分别连接 A/B/C 缓冲的 DRAM 侧端口。** 64 KiB 每缓冲、按端口分别把速率降到 1 模型字/拍时，没有阵列停顿。WS 的 B 驻留及 IS 的 A 驻留减少的是 SRAM→array 的请求，在这一容量条件下两者均不减少受限的 DRAM 流量。小容量能使阵列停顿，但 A/B 压力组的若干 trace 有地址覆盖缺陷，不能据此冻结 SRAM 容量。[开跑前源码审计](../../docs/v3/memory_resource_analysis.md)

## 环境与实验矩阵

官方 SCALE-Sim v3.0.0，commit `7fd972e7c650e81c77294c9433143a282235c5e7`，包元数据 `scalesim==2.0.2`，Python 3.12.12、NumPy 1.26.4。dense、单核、固定 8×8，关闭自定义 layout、sparsity 和 Ramulator，未调用 Accelergy。沿用现有环境和第一轮配置模板。

| 类别 | 点数 | 控制变量 |
|---|---:|---|
| 带宽同步与 CALC | 49 | 7 个 shape/dataflow 配对，每组 CALC 与 USER 1/2/4/8/16/32 |
| 单端口限速 | 15 | 64/8/8 的 OS/WS 和 8/8/64 的三种 dataflow，分别只降 A、B 或 C 至 1，另两路 32 |
| USER 容量 | 31 | B 或 A 单独试 1/4/64 KiB，另两路 64 KiB，全部端口 32。原始小 shape 只试两端 |
| CALC 容量诊断 | 7 | 扩展形状与 irregular 的压力点，单独比较不同预取策略 |
| C 联合诊断 | 7 | 17/33/65 WS，C 1 KiB 下 1/2/4/8/32，C 64 KiB 下 1/32，A/B 均 32 |

首轮 USER 初始化拒绝了非 10 的倍数的速率，因为 `read_buffer::set_params` 即使在关闭 layout 时也要求速率能被 bank 数整除。USER 组将两路 `*SRAMBankNum` 固定为 1，layout 仍关闭，未启用 bank 仲裁或更改上游源码。原失败日志保留在 `build/v3/scalesim_resource_sweep/run.JSqty45x/`。正式批次所有 109 次进程退出成功。源码对照、地址足迹审计和异常分开记录。

## 带宽结果

以下三列分别采用 inclusive array window 与两档 USER 的**原生含预取周期差**，统一单位为拍。CALC 恢复上一轮阵列窗口。USER 同步及单端口全部 57 点均为零 stall。上一轮的原生 `Total Cycles` 对应此处阵列窗口减 1。

| M/K/P | Dataflow | 阵列窗口（CALC 与全部 USER） | USER 32 原生周期差 | USER 1 原生周期差 |
|---|---|---:|---:|---:|
| 64/8/8 | OS | 176 | 206 | 1198 |
| 64/8/8 | WS | 86 | 116 | 1108 |
| 8/8/64 | OS | 176 | 206 | 1198 |
| 8/8/64 | WS | 240 | 270 | 1262 |
| 8/8/64 | IS | 86 | 116 | 1108 |
| 8/8/8 | OS | 22 | 24 | 148 |
| 8/8/8 | WS | 30 | 32 | 156 |

64/8/8 的 OS/WS 同读 512 个 A、64 个 B，并各写 512 个 C。SRAM B 为 512/64。8/8/64 的三版同读 64 个 A、512 个 B，各写 512 个 C，SRAM A 为 512/512/64。两种驻留案例的访问对称。限制长向量的 DRAM 端口 A（长 M）或 B（长 P）时，原生周期差增加 496 拍。单限 C 同样增加 496 拍，C 在阵列之后的排空从 15 增到 511 拍。较短的读端口降速只增加 48 拍，另外两路维持 32。端口时序不同仍使两种 dataflow 对同量 DRAM 请求有不同阵列窗口，主因是原生 fold 排程。64/8/8 的原生 OS/WS 阵列比始终为 176/86，含预取比值从 206/116 降至 1198/1108，排序未变。

在大容量配置下，首次预取时间被安排到阵列起点之前，末次排空可以随后完成。1 字/拍已是正整数最小速率，继续减速不合法。为观察阵列内背压，只给 irregular WS 的 C 缓冲施加一组小容量诊断。

公平调度参考来自单独的方形共享 B 模型。OS 非重叠／重叠为 176／78 拍，WS 为 184／86 拍。原生 176／86 仍跨两种调度，不能作为纯 dataflow 的加速比，Python 补测也不用于拟合 USER 的 DRAM 端口。

| C 总容量 | C 端口速率 | 阵列窗口 | 原生 stall | 含预取周期差 | 阵列后 C 尾部 |
|---:|---:|---:|---:|---:|---:|
| 1 KiB | 1 | 4519 | 2764 | 5509 | 916 |
| 1 KiB | 2 | 2473 | 718 | 2779 | 232 |
| 1 KiB | 4 | 1755 | 0 | 1930 | 101 |
| 1 KiB | 8 | 1755 | 0 | 1880 | 51 |
| 1 KiB | 32 | 1755 | 0 | 1842 | 13 |
| 64 KiB | 1 | 1755 | 0 | 7353 | 5524 |
| 64 KiB | 32 | 1755 | 0 | 2001 | 172 |

小 C 缓冲使慢端口在阵列仍运行时开始 drain，既可能造成阵列内阻挡，又能提早写出部分数据，缩短阵列停止后的尾部。因此 1 KiB、速率 1 的阵列窗口更长，含预取差反而更短。该 C 流是模拟器的 5,525 条跨 K fold 写请求，**不是 1,105 个最终结果的真实写回**。

## 容量、驻留和可用证据

原始长 M 的 B 与长 P 的 A 各 64 个元素。最小合法 1 KiB 仍有名义 512 字的 active half，初始两组没有跨界。为观察压力，B 用 64/8/256，A 用 256/8/64，使目标 tensor 均为 2,048 个元素。4 KiB 对应恰好 2,048 字 active half，64 KiB 为充足点。以下只讨论原生 trace 和仿真诊断。

| 组 | 充足点 DRAM 证据 | 压力点结果及可信范围 |
|---|---|---|
| 长 P 扩展 B，64/8/256 | 4/64 KiB 下，OS/WS 均为 2,048 次、2,048 个唯一 B 地址，阵列 5632/2752 拍 | 1 KiB USER 只覆盖 1,024 个唯一地址。OS 记录 287,232 次非 `-1` 槽和 3978 stall，WS 为 8,192 槽和 0 stall。两版完整重读量均不可确证 |
| 高 M 扩展 A，256/8/64 | 4/64 KiB 下，三版均读 2,048 个唯一 A 地址各一次 | 1 KiB USER 同样只覆盖 1,024 个唯一 A。OS/WS/IS 的诊断槽数 59,392 / 16,384 / 8,192，三个阵列窗口均未变 |
| irregular B，17/33/65 | 64 KiB 下两版的 2,145 个 B 地址各一次 | 1 KiB 只覆盖 1,024，4 KiB 覆盖 2,113，少 32 个。观察到的是预取 trace 缺口，没有足够证据据此推断容量临界点 |
| CALC 1 KiB 复查 | B 压力组可覆盖数学地址全集 | 还记录了范围外地址 `1`，并混入 A 的合法地址范围。原生计数与按非 `-1` 统计的槽数不同，不能与 USER 压力点直接比较物理流量 |

CALC 的 `read_buffer_estimate_bw.py::prefetch` 合并不同列宽 trace 时用 `np.ones` 补列，解释了 B trace 的伪地址 `1`。例如 OS 扩展 B 的 46,716 个非 `-1` 槽里有 44,460 个是地址 `1`，其余 2,256 与原生计数相符。A 的地址 `1` 有数学含义，不能按数值无条件删除。USER 的 `read_buffer.py::new_prefetch` 分别推进 set 所有权和行级请求，末尾重新设定下一行索引。已直接确认**报告的 DRAM 覆盖缺失与完整 SRAM demand 同时存在**，因此不能把这些小容量点当成经验证的 DRAM 重放模型。另保留 irregular 的原生行计数差异。例如 C 1 KiB、速率 32 时，原生 DRAM C 为 5,556，非 `-1` trace 为 5,525。未修改源码或补造缺失地址。

## 复现与数据

```bash
bash scripts/run_v3_scalesim_resource_sweep.sh
```

正式批次 `build/v3/scalesim_resource_sweep/run.B9pTXlPd/`，复跑 `run.FVG4C6wv/`。包含每组配置、运行命令、日志、三份原生 CSV、六份 trace，及工具版本与锁定 SHA。图表沿用上一轮独立 Matplotlib 环境。

- [带宽 CSV](bandwidth_comparison.csv) · [容量 CSV](capacity_comparison.csv) · [驻留证据](residency_comparison.csv)
- [分端口统计](port_accesses.csv) · [地址覆盖与伪地址](trace_footprint_audit.csv) · [阵列服务间隙](sram_c_service_gaps.csv)
- [阵列窗口](figures/01_bandwidth_array_cycles.svg) · [有效利用率](figures/02_bandwidth_utilization.svg) · [stall](figures/03_bandwidth_stalls.svg)
- [B 容量放大](figures/04_b_capacity_amplification.svg) · [A 容量放大](figures/05_a_capacity_amplification.svg) · [三种 dataflow 单端口对照](figures/06_isolated_port_latency.svg)

独立逻辑端口的 words/cycle 不能解释为共享 SRAM 带宽、物理 DRAM 带宽或真实能耗。[结果缓冲补测](../v3_cycle_model_capacity_extension/summary.md) · [WS 架构设计输入](../../docs/v3/architecture_decision_inputs.md)
