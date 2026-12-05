# V2 最小 DMA RTL 实验

`systolic_axi_dma_top` 将 `systolic_batch_dma` 接到现有双 bank C Burst Read Top。固定 N=8、K=8、DATA_W=8、ACC_W=18，单时钟、同步低有效复位，每批严格按 Bank0、Bank1 执行两组。主机在 `submit_valid && submit_ready` 的上升沿提交三个 32-bit 字节基址。DMA 锁存基址和批次状态，`busy` 覆盖执行和失败后的事务排空。成功时 `done` 保持至下一次提交或复位。

| 主存区域 | 第一组起始地址 | 第二组起始地址 | 每组内容 |
|---|---|---|---|
| A | `a_base` | `a_base + 64` | 16 个 packed word |
| B | `b_base` | `b_base + 64` | 16 个 packed word |
| C | `c_base` | `c_base + 256` | 64 个符号扩展 INT18 word |

矩阵按行优先。A/B 的连续元素置于一个 32-bit word 的低至高字节 lane，以全字节 WSTRB 送到 Device。Bank0 A/B 窗口为 `0x4000/0x5000`，Bank1 为 `0x8000/0x9000`，C 从 Device `0x3000` 读出。基址须 4 字节对齐，区域不得绕回 32-bit 地址空间，C 不得与 A 或 B 区间重叠。主存每个方向最多一笔 outstanding，使用对齐的 32-bit INCR，每笔至多 16 beat，碰到 4 KiB 边界时切分。实验端口使用无 ID 的单 outstanding 子集。

输入端先接收并检查一笔主存读，再按相同 beat 数写入 Device，B 成功后推进装载。START0 成功后启动 Bank1 预装。控制端通过真实 Lite STATUS 观察 DONE，累计接收整组 64 个 C word 后才发 ACK。每笔 C Burst 的 RLAST 单独校验。START1 须等 Bank1 最终输入 B 和 ACK0 B 成功。主存端可在默认 4-word FIFO 有数据时发 AW，逐拍收集 W。批次 `done` 等待最后一个 Device ACK B 和两组所有主存 B 成功。

响应错误会锁存 `error`，不报告成功。未启动的事务停止发起，已拉高的请求和已发出的事务继续排空。已打开的主存写 Burst 若缺少后续有效数据，则用零 WSTRB 补齐 beat。已提交的部分结果不回滚，失败后必须复位再提交。排空依赖对端提供请求对应的响应及约定 beat 数，RTL 没有总线超时，TB 有每场景及全局超时。

## Verilator 5.032 实测

TB 只提交批次并响应 DMA 的主存握手。两组矩阵使用有区分度的 signed 数据，其中第一组 C[0][0] 特意跨过 INT18 正上界。正常与背压两场景分别对 128 个 C word 的数据和写地址做独立 golden 检查。主存 A 从 `0x0ff4`、C 从 `0x1ff0` 开始，测试跨页切分。两场景均测到 31 个 Bank1 装载与 Bank0 计算或结果存续重叠的写 beat。

| 场景 | Bank0 整组末 R | ACK0 接受 / B | START1 接受 | Bank0 最终主存 B | Bank1 整组末 R | ACK1 接受 / B | Bank1 最终主存 B | 批次完成观测 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 正常 | 194 | 196 / 197 | 200 | 200 | 309 | 311 / 312 | 315 | 317 |
| 末拍背压及延迟 B | 200 | 202 / 203 | 206 | 268 | 346 | 348 / 349 | 373 | 375 |

背压场景在第 194–199 拍阻塞 Bank0 整组末 R。断言验证 RVALID、RDATA、RRESP 和 RLAST 保持稳定。恢复后 START1 比 Bank0 最后一笔主存 B 提前 62 拍，批次成功仍等待 Bank1 最终主存 B。错误场景第 120 拍收到 SLVERR，第 137 拍观测到失败状态已排空，未出现成功完成事件。

```bash
bash scripts/run_v2_dma_rtl.sh
bash scripts/run_v2_double_buffer.sh
bash scripts/run_v2_dual_bank_c_burst_read.sh unit
```

实验 runner 将编译日志、仿真日志、周期事件 CSV 存入 `build/v2_dma_rtl/run.*/`。实验结果来自单时钟行为主存仿真。
