# Systolic Array: Compute Core and Software-Accessible Accelerator

[English](README.md) | [简体中文](README-zh_CN.md)

An RTL/microarchitecture project progressing from cycle-level output-stationary scheduling to AXI, on-chip input storage, command/status and C++ invocation, with models, verification and performance/physical evidence guiding tradeoffs.

## Current Status (2026-12-09)

- **Frozen V1 Core**: A[N][K]×B[K][N], N² PEs, signed INT8/INT18 wrap, independent N/K, skew pairing and K+2N-2 compute cycles.
- **Implemented/simulated V2 Wrapper**: Lite control/read/write, buffers/maps, LOAD/RUN/DONE, sticky errors/ACK, restricted AXI4 Burst writes and transaction ownership.
- **Measured V2 implementation**: constant-address decode for normal and packed windows, controlled Burst-length and packed/unpacked cycle comparisons, and Nangate45 packed0/packed1 RTL-to-GDS at 2.500 ns; the Core remains unchanged.
- C++ provides Host Runtime/BFM and experimental drivers, not a Linux kernel driver. Burst is not DMA.
- **V3 — Architecture Modeling Complete; Microarchitecture Design in Progress.** This checkpoint records architecture models and simulations. WS RTL and V3 physical validation are pending.

Start with [docs index](docs/README.md), this current-status summary, [architecture](docs/wrapper/11_system_architecture-EN.md) and [register contract](docs/wrapper/12_register_contract-EN.md).

## Host-to-Core Invocation

Prepare A/B → Lite/Burst load → complete written maps → START → deterministic Core computation → persistent Device DONE → Lite read C → ACK/release/invalidate maps. The experimental dual-bank wrapper adds explicit START0/START1 and can load the inactive bank while the Core runs or the Host reads the previous result. Its C Burst Read variant retains Lite control and reads the same single result. Bus backpressure stops at the Wrapper.

Responsibilities/ownership: [11](docs/wrapper/11_system_architecture-EN.md); AXI subset: [13](docs/wrapper/13_axi_protocol-EN.md). Original Runtime accepts only full hardware shape, with no automatic padding; the more general API in V1 document 10 remains an upstream abstraction.

## Established V2 Evidence

For N2/K17, unpacked Burst maximum lengths 1/2/4/8/16 measure 239/171/139/123/115 end-to-end cycles. Their pure A/B write costs are 204/136/104/88/80 cycles and follow `W beats + 2 × A/B write transactions` under the current continuously supplied BFM.

The input-supply-gap experiment further measures L1/L16 end-to-end cycles of 239/115, 239/171, 305/305, and 573/573 for 0/1/3/7 idle cycles between successive element arrivals. At the tested g=3 and g=7 points, data waiting fully hides transaction-switching overhead. This conclusion is limited to the current single-outstanding BFM schedule; g=2 was not tested. See the [V2 results chapter](docs/performance/19_v2_axi_burst_packed_results-EN.md#8-input-supply-gap-experiment).

The controlled packed comparison uses the same `PACKED_ENABLE=1` Burst Top and maximum length 16 for both modes. Unpacked uses 6 transactions/68 W beats; packed uses 2 transactions/18 W beats. Pure writes fall 80→22 cycles, READY-confirmed load 82→24, end-to-end 115→57 (2.0175×), and the repeatable task including ACK 118→60. The sampled `core_start` to `core_done` interval remains 20 cycles.

| Physical comparison | Final functional area | Setup WNS | Hold WNS |
|---|---:|---:|---:|
| Same-batch Lite | 11,041.972 µm² | +0.161062 ns | +0.0128362 ns |
| Same-batch unpacked Burst | 12,159.914 µm² (+10.12%) | +0.172356 ns | +0.0123354 ns |
| Current Burst, `PACKED_ENABLE=0` | 12,002.412 µm² | +0.115657 ns | +0.004894 ns |
| Current Burst, `PACKED_ENABLE=1` | 12,924.984 µm² (+7.687%) | +0.149201 ns | +0.008039 ns |

The areas exclude filler/tap cells. Both packed runs use extracted parasitics and propagated clocks at Nangate45 typical, 2.500 ns. The repaired packed1 run has zero electrical violations, overflow, detailed-route DRC, OpenROAD antenna, and KLayout DRC items. See the consolidated [V2 results and reproduction chapter](docs/performance/19_v2_axi_burst_packed_results-EN.md); [Burst](docs/performance/16_burst_analysis-EN.md) and [packing](docs/performance/17_packed_analysis-EN.md) retain the earlier model and experiment history.

Functional regression, source-to-derived equivalence, and physical checks have distinct scopes. LVS and post-route formal equivalence remain unproven.

## V2 Memory Scheduling Milestone

- **Dual input banks.** N8/K8 single-buffer versus dual-bank scheduling takes 3,919 versus 3,254 RTL cycles over 20 operations, a 1.2044× same-clock throughput gain. [Dual-bank experiment](docs/wrapper/20_dual_input_bank_experiment-EN.md) · [Cycle model and RTL baselines](reports/v2_dual_bank_readback_model/summary.md)
- **32-bit C Burst Read.** N32/K32 dual-bank Lite versus C Burst readback takes 43,634 versus 24,434 RTL cycles (1.785790×). The ideal 23,174-cycle model omits one idle cycle at each of 63 burst boundaries per operation. N16/K64 improves from 12,914 to 12,009 cycles as the next input load limits the gain. [C Burst Read experiment](docs/wrapper/21_dual_bank_c_burst_read_experiment-EN.md)
- **N8/K8 physical comparison.** Both earlier single- and dual-bank snapshots meet 2.500 ns routed setup/hold at Nangate45 typical. Dual banking adds 19.923% final functional cell area. Max-cap violations remain (19 single, 22 dual), and full KLayout DRC is incomplete. These snapshots precede C Burst Read integration. [Mapped STA](reports/v2_n8k8_double_buffer_synth_sta/summary.md) · [Routed STA](reports/v2_n8k8_double_buffer_physical/summary.md)

## V3 Architecture Modeling Checkpoint

The analytical model and independent Python model separate dataflow from wavefront scheduling. For N8, eight tiles with shared B take 176/78 cycles for OS non-overlap/overlap and 184/86 for WS. The native SCALE-Sim comparison of 176/86 uses different schedules. [Analytical model](docs/v3/analytical_model.md) · [Cycle-model contract](docs/v3/cycle_model_contract.md)

| Shape M/K/P, 4,096 useful MACs | Native OS window | Native WS window | Exploratory IS window |
|---|---:|---:|---:|
| 64/8/8 | 176 | 86 | 240 |
| 8/64/8 | 78 | 240 | 240 |
| 8/8/64 | 176 | 240 | 86 |

At 64/8/8, WS reduces SRAM B reads from 512 to 64. At 8/8/64, IS reduces SRAM A reads from 512 to 64. Both reductions are 87.5%, with unchanged DRAM reads at those points. The simulator limits separate DRAM-side ports. Some small-buffer traces have incomplete address coverage. [Shape sweep](reports/v3_scalesim_shape_sweep/summary.md) · [Resource sweep](reports/v3_scalesim_resource_sweep/summary.md)

In the eight-task Python study, one to four result slots lowers WS batch time from 258 to 111 cycles (57.0%). Five slots make all seven START intervals 8 cycles and leave the batch time at 111. Slot sizing depends on the modeled ownership and writeback rules. [Result-buffer results](reports/v3_cycle_model_capacity_extension/summary.md) · [WS design inputs](docs/v3/architecture_decision_inputs.md)

The formal matrix contains 150 SCALE-Sim configuration runs (4 initial + 37 shape + 109 resource, including cross-stage baselines) and 52 Python cases plus a ten-case capacity study (six baseline cases and four new cases). Verification replays are excluded. [Checkpoint evidence and reproduction commands](docs/v3/modeling_checkpoint.md)

## Retained V1 Physical Tradeoffs

Nangate45 N2/K2 Core completed a 400–667 MHz sweep. At 400 MHz final functional area is 3522.64 µm², setup WNS +0.720010 ns, hold +0.065023 ns. 666.667 MHz is the highest passing tested target, not silicon Fmax.

Registered Boundary at 667 MHz reduces area by 3.97% and timing-repair buffers by 62.5%, but increases RUN from 4 to 5 cycles and reduces same-frequency non-overlap throughput 20%; baseline remains default. See [physical implementation](docs/implementation/07_physical_implementation_plan-EN.md) and [variant](docs/implementation/09_registered_boundary_ppa_analysis-EN.md). These are not V2 Wrapper numbers.

## Reproduction and Layout

```bash
bash scripts/run_wrapper_integration.sh
bash scripts/run_burst_comparison.sh
bash scripts/run_packed_comparison.sh
bash scripts/run_v2_packed_performance.sh
bash scripts/run_v2_double_buffer.sh
bash scripts/run_v2_dual_bank_c_burst_read.sh all
python3 scripts/check_docs.py
```

rtl/core holds frozen Core; rtl/wrapper the surrounding hardware; tb/core, tb/wrapper/unit and tb/integration separate Core, wrapper-unit and integration tests; sim/wrapper, burst and packed hold software/experiments; models/wrapper holds analytical models; reports/wrapper holds measurements. docs separates core, wrapper, software, verification, performance and implementation. build is generated output.

V1 regression/synthesis/physical commands and pinned tools/constraints remain in their stage documents and require the full original repository. This task updates documentation, not historical physical runs.

## Open Work

V2 now has single-corner mapped and routed evidence, but no real CPU/DDR/PCIe timing, trustworthy power, multi-corner signoff, LVS, post-route formal proof, or final Pareto result. Kepler CPU SIGILL and unproven post-route equivalence remain explicit; no commercial signoff is claimed.

The V2 milestone adds two C++ DMA scheduling experiments and a fixed two-task DMA RTL prototype. The RTL prototype passed directed tests for bank overlap, read backpressure, delayed write responses, and write errors. At N8/K8, the routed baseline and DMA integration met setup and hold at 2.500 ns in Nangate45 typical. The DMA integration added 3.291% functional cell area, and 27 / 8 max-capacitance violations remain in the baseline / DMA runs. [DMA experiments and verification scope](docs/wrapper/22_dma_experiment-EN.md)

The standalone sticky-DONE polling sweep is outside this milestone. [Co-design roadmap](docs/performance/18_codesign_roadmap-EN.md)

## License

MIT; retain the original repository LICENSE file.
