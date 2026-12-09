# V3 非方形 GEMM Shape Sweep

固定 8×8 物理阵列时，SCALE-Sim 原生调度只在本轮的 **16/8/8 和 64/8/8** 两组给出更短的 WS 窗口。64/8/8 的 OS/WS 为 176/86 拍，同为 4096 MAC 的 8/64/8 则反转为 **78/240 拍**。长 M 能让 WS 将多个输出行放进一个时间流。长 K 让 WS 按空间归约维度拆成多次装载，而 OS 在一个 fold 内延长累加。[源码与口径审计](../../docs/v3/shape_mapping_analysis.md)

## 环境、复现与验证

使用既有官方 SCALE-Sim `v3.0.0` 源码和 venv，commit `7fd972e7c650e81c77294c9433143a282235c5e7`，包元数据 `scalesim==2.0.2`，CPython 3.12.12、NumPy 1.26.4、pandas 2.2.3。对照组使用首轮 64 KiB × 3 缓冲配置，dense、单核、CALC，关闭自定义 layout、sparsity、Ramulator 和 Accelergy。A、B、C 最大唯一足迹分别为 561、2,145、1,105 个逻辑元素，各缓冲的 active half 为 32,768 模型字。最大重复 C 需求为 5,525，也在原有 active half 内。容量未调整，37 组原生 stall 都为 0。

正式矩阵为 16 个 shape × OS/WS，加 5 个原生 IS。横向基准 8/8/8（22/30 拍）与长 M 64/8/8（176/86 拍）复跑，12 份原生基线 CSV 与首轮逐字节一致。两个完整批次分别为 `build/v3/scalesim_shape_sweep/run.2rq3G0iu/` 和 `run.2pdy5oXA/`。每组目录含实际配置、topology、layout、命令、日志、3 份原始报告和 6 份 trace。下表及图表取自最后一个批次。

在已安装 SCALE-Sim 的 WSL 环境中执行：

```bash
bash scripts/run_v3_scalesim_shape_sweep.sh
```

绘图使用独立 venv 中的 Matplotlib 3.10.8。若在另一台已有固定 SCALE-Sim 环境的机器上首次准备绘图环境，可执行以下命令。模拟器 venv 继续独立使用 NumPy 1.26.4。

```bash
sim_root="${SCALESIM_ROOT:-$HOME/.local/opt/scalesim-v3.0.0}"
plot_env="$HOME/.local/opt/scalesim-shape-plot/venv"
"$sim_root/bin/uv" venv --python "$sim_root/venv/bin/python" "$plot_env"
"$sim_root/bin/uv" pip install --python "$plot_env/bin/python" -r experiments/v3/scalesim_dse/plot-requirements.lock
```

## M、K、P 扫描和等算量

表中周期为 inclusive array service window。利用率以 64 × 该窗口为分母，包含 WS 首次装载。比值为原生调度下的 OS window ÷ WS window，大于 1 表示本次 WS 窗口更短。

| MAC | M/K/P | OS / WS 周期 | OS / WS 窗口利用率 (%) | 原生 OS/WS 比值 |
|---:|---|---:|---:|---:|
| 64 | 8/1/8 | 15 / 30 | 6.67 / 3.33 | 0.500 |
| 64 | 1/8/8 | 22 / 23 | 4.55 / 4.35 | 0.957 |
| 64 | 8/8/1 | 22 / 30 | 4.55 / 3.33 | 0.733 |
| 256 | 8/4/8 | 18 / 30 | 22.22 / 13.33 | 0.600 |
| 256 | 4/8/8 | 22 / 26 | 18.18 / 15.38 | 0.846 |
| 256 | 8/8/4 | 22 / 30 | 18.18 / 13.33 | 0.733 |
| 1,024 | 8/16/8 | 30 / 60 | 53.33 / 26.67 | 0.500 |
| 1,024 | 16/8/8 | 44 / 38 | 36.36 / 42.11 | 1.158 |
| 1,024 | 8/8/16 | 44 / 60 | 36.36 / 26.67 | 0.733 |
| 4,096 | 8/64/8 | 78 / 240 | 82.05 / 26.67 | 0.325 |
| 4,096 | 64/8/8 | 176 / 86 | 36.36 / 74.42 | 2.047 |
| 4,096 | 8/8/64 | 176 / 240 | 36.36 / 26.67 | 0.733 |

- **M 增长。** 在 M=1、4、8，OS 保持 22 拍，WS 23、26、30 拍。M=16 后 OS 要 2 个 fold，M=64 要 8 个。WS 仍为一块 K/P 权重，只扩展时间流。64/8/8 的 WS B 在 SRAM 服务周期 1–8 装载，C 在 15–85 连续服务。OS/WS 的 SRAM B 为 512/64，DRAM 都是 64。该形状同时存在片上权重复用和原生调度差异。
- **K 增长。** OS 用一块空间映射从 15 拍增至 78 拍，较长 K 摊销 fill/drain。WS 窗口在 K≤8 时始终为 30 拍，K=16 和 64 分别为 2、8 个 fold。K=64 的每个 fold 都有 8 拍有效 B 注入。B SRAM 总数与数学 B 大小相同，重新装载的是不同 K 分块。反复写 C 来自 fold 输出调度。
- **P 增长。** P≤8 时 OS/WS 窗口保持 22/30，窄列留出空闲空间。P=16、64 同时把两种 dataflow 的 fold 数推到 2、8。8/8/64 的 A 分别在两种 SRAM trace 中各出现 512 次，DRAM 仍各读取 64 个唯一元素。B 和 C 随 P 增长到 512 个元素，未重复同一 C 地址。
- **等算量。** 各组跨所测 shape 与原生调度的最大/最小窗口比为 2.00×、1.67×、2.00×、3.08×。4096 MAC 组中，WS 单独跨 shape 就有 86–240 拍，OS 为 78–176 拍。原生调度的取胜点不能直接预测相同 overlap 条件下谁更快。上一轮 Python 模型在方形共享 B 上验证过，OS/WS 采用候选 overlap 均比各自串行调度少 98 拍。[Python 调度对照](../v3_cycle_model/summary.md)

## 空间映射、输出与存储分层

| 不规则 shape | 有用 MAC | OS / WS folds | OS / WS Mapping (%) | OS / WS 窗口利用率 (%) | OS / WS 拍 |
|---|---:|---:|---:|---:|---:|
| 7/7/7 | 343 | 1 / 1 | 76.56 / 76.56 | 25.52 / 18.48 | 21 / 29 |
| 9/9/9 | 729 | 4 / 4 | 31.64 / 31.64 | 12.38 / 9.19 | 92 / 124 |
| 17/33/65 | 36,465 | 27 / 45 | 63.95 / 74.48 | 44.90 / 32.47 | 1269 / 1755 |

17/33/65 时，WS 的空间 mapping 更高，实际阵列窗口利用率反而更低。OS 空间 M/P 形成 3×9 个 fold，WS 空间 K/P 形成 5×9 个 fold，重复付出装载与边界排空。窄维度的空间浪费取决于数据流。1/8/8 的 OS/WS Mapping 为 12.5/100%，但时间利用率都低于 5%。8/1/8 则是 OS 空间全用、WS 只用 12.5%。P=1 时两版均仅使用 12.5% 空间。

全部 37 组 A/B 的 **DRAM 放大均为 1×**，与唯一元素数及预期地址区间一致。SRAM 下不同 fold 可重读数据。17/33/65 的 A 两版各 5,049 次，对 561 个唯一元素为 9×；B 的 OS/WS 分别为 6,435/2,145 次，对 2,145 个唯一元素为 3×/1×。这反映片上复用，不能用来推断 PE 内部流量。峰值与均值按 SRAM/DRAM 和 A/B/C 分端口保留，原生平均及 trace 的有效跨度平均分列。[分层流量 CSV](memory_access_summary.csv)

**审计到的计数异常。** OS 16 组 C 原生 SRAM 计数均比有效 trace 每 fold 多 16。17/33/65 是原生 1,537 对有效 1,105，差 432，未修改原值。WS 8/16/8、8/64/8、9/9/9、17/33/65 的 SRAM 和 DRAM C trace 都重复写输出地址，分别为数学唯一输出的 2×、8×、2×、5×。WS 8/64/8 的每个 K fold 写同一批 64 个 C 地址，DRAM 写出共 512 条。当前源码只生成重复写地址并向外 drain，未体现部分和回读或合并，不能据此确定未来 RTL 的 psum 存储容量或真实写回次数。IS 长 K 有同一限制。[原生与 trace 对照](comparison.csv)

## IS 探索

| M/K/P | IS 阵列拍 | IS 利用率 (%) | IS SRAM A/B/C | IS DRAM A/B/C |
|---|---:|---:|---|---|
| 8/8/8 | 30 | 26.67 | 64/64/64 | 64/64/64 |
| 1/8/8 | 30 | 3.33 | 8/64/8 | 8/64/8 |
| 64/8/8 | 240 | 26.67 | 512/512/512 | 512/64/512 |
| 8/64/8 | 240 | 26.67 | 512/512/512 | 512/512/512 |
| 8/8/64 | 86 | 74.42 | 64/512/512 | 64/512/512 |

IS 把 K/M 放到空间、P 放到时间。8/8/64 在一个 fold 内重用 A，86 拍低于这一点的 OS 176、WS 240。该结果是原生调度探索，尚无 IS RTL 或相同调度下的对照。

## 后续取舍

WS 仍适合作为长 M 与权重驻留的候选，对长 K 需要先定义跨 fold 累加，覆盖 INT18 位宽、数据保留、所有权和回写策略。长 P 的重复 A 读取值得单独研究列 fold 调度。后续带宽/容量实验优先选 64/8/8 检查 B 边界负载，8/8/64 检查 A 重读，8/64/8 检查 K fold 与输出排空，再用 17/33/65 覆盖多类尾块。可围绕 64 元素的单块 B、512 元素的各扫描长矩阵、2,145 元素的不规则 B 左右选容量点，并将读带宽和 C drain 分离。对长 K 的 C 容量 sweep，需先区分工具重复写和候选硬件真正的累加流量。矩形阵列、通用 tiling、跨维折叠顺序和自动映射留给 V4A。现有结果未验证 RTL 周期、功耗或物理时序。

## 图表与数据

- 阵列窗口：[M](figures/01_m_cycles.svg) · [K](figures/02_k_cycles.svg) · [P](figures/03_p_cycles.svg)
- [三维窗口利用率](figures/04_array_utilization.svg) · [等算量形状](figures/05_equal_mac_cycles.svg)
- A/B 访问放大：[SRAM](figures/06_sram_amplification.svg) · [DRAM](figures/07_dram_amplification.svg)
- [原生调度性能比值](figures/08_native_scheduling_ratio.svg) · [不规则形状的空间与时间利用率](figures/09_irregular_mapping_vs_utilization.svg)
- [完整实验 CSV](comparison.csv) · [等算量 CSV](equal_mac_comparison.csv) · [访问、带宽、唯一地址](memory_access_summary.csv) · [逐 fold 时序](fold_windows.csv)
