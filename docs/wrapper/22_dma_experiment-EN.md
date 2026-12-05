# V2 DMA Experiments

[English](22_dma_experiment-EN.md) | [简体中文](22_dma_experiment-zh_CN.md)

## C++ scheduling simulation

The two rounds used the existing dual-bank wrapper, packed A/B, and 32-bit C Burst Read. The C++ model supplied scheduling and memory service for 20 tasks using a four-word FIFO, one outstanding memory write, and a two-cycle final-W-to-B delay. The table counts cycles from batch submission to the last successful memory B handshake. Host 0 and DMA produced matching traces within each memory setting.

| Shape | Memory W opportunities | DMA / Host 0 | Host 8 | Host 32 |
|---|---|---:|---:|---:|
| N32/K32 | Every cycle | 26,937 | 27,089 | 27,545 |
| N32/K32 | Every two cycles | 46,062 | 46,214 | 46,670 |
| N16/K64 | Every cycle | 12,041 | 12,041 | 12,041 |
| N16/K64 | Every two cycles | 13,422 | 13,574 | 14,030 |

At N16/K64 with one W opportunity per cycle, loading the next bank hid up to 161 cycles of Host reaction time at every handoff. Waiting 162 cycles added 19 cycles across the batch. The modeled software control count was 40 for Host and 2 for DMA. CPU execution time was outside the measurement. The legacy 24,434 / 12,009 cycle results used the earlier input-AW-to-final-Device-ACK boundary and serve as calibration. [N32/K32 trace analysis](../../reports/v2_dma_scheduling/summary.md) · [N16/K64 trace analysis](../../reports/v2_dma_scheduling/round2_n16k64.md)

## DMA RTL and physical results

The experimental DMA RTL issues memory transactions and controls two N8/K8 tasks on Bank0 and Bank1. The integration test uses a behavioral memory model and independently checks both signed INT18 results. It covers overlap, a stalled final C beat, delayed memory B responses, and injected SLVERR. Device ACK may follow acceptance of the entire C result, while batch success waits for the final Device ACK response and all successful memory write responses. [RTL contract and measured events](../../reports/v2_dma_scheduling/dma_rtl_experiment.md)

| N8/K8 routed design | Functional cell area (µm²) | Worst setup / hold slack (ns) | Max-cap violations |
|---|---:|---:|---:|
| C Burst Read baseline | 86,780.952 | +0.352505 / +0.006443 | 27 |
| DMA integration | 89,637.202 | +0.449299 / +0.016023 | 8 |

Both designs passed setup and hold at 2.500 ns with extracted parasitics and propagated clocks in Nangate45 typical (1.10 V, 25 °C). Functional area excludes fillers and taps and increased by 3.291%. Detailed-route DRC and OpenROAD antenna counts were zero. The max-cap audit found shared feeder and address/select logic and identified synchronous reset distribution as the largest relative overload in the DMA integration. Full KLayout DRC, LVS, and post-route formal equivalence were outside this run. [Physical summary](../../reports/v2_dma_physical/run.Hj1TtEdX/summary.md) · [Max-cap audit](../../reports/v2_dma_physical/run.Hj1TtEdX/max_cap_audit.md)

## Reproduction

```bash
bash scripts/run_v2_dma_scheduling.sh all
bash scripts/run_v2_dma_scheduling.sh n16k64
bash scripts/run_v2_dma_rtl.sh
ORFS_ROOT=/path/to/OpenROAD-flow-scripts OPENROAD_THREADS=8 bash scripts/run_v2_dma_physical.sh
```
