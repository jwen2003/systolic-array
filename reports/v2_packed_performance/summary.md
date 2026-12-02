# V2 packed vs. unpacked controlled RTL cycle comparison

## Measured results

Both modes use the same `systolic_axi_burst_top` instance compiled with
`PACKED_ENABLE=1`, `N=2`, `K=17`, `DATA_W=8`, and `ACC_W=18`. The benchmark
resets that instance between modes and changes only the A/B write windows and
payload packing.

| Mode | Write transactions | W beats | A write | B write | Pure writes | Ready check | Load including ready | START access | Sampled core_start → core_done | DONE polling | C readback | End-to-end | Including ACK | Useful input bytes/write cycle |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Unpacked | 6 | 68 | 40 | 40 | 80 | 2 | 82 | 3 | 20 | 22 | 8 | 115 | 118 | 0.85000 |
| Packed | 2 | 18 | 11 | 11 | 22 | 2 | 24 | 3 | 20 | 22 | 8 | 57 | 60 | 3.09091 |

The end-to-end speedup is $115/57 = 2.0175\times$. The pure-write speedup is
$80/22 = 3.6364\times$. Both modes pass the same independent signed matmul
golden model for all four C elements, and the two result vectors are also
compared directly.

## Prediction check

The measurements exactly reproduce the predicted 80-to-22-cycle pure-write
reduction and 115-to-57-cycle end-to-end reduction. Fifty fewer W beats save 50
cycles, while four fewer write transactions save another eight cycles because
each transaction has one AW setup cycle and one B response cycle. The ready
check, command access, computation, polling, C readback, and ACK costs are
unchanged.

## Timing boundaries and CSV columns

- `timeline.csv` records `device_start` when the post-edge BFM observer sees the Wrapper's registered `core_start`, and `core_done` when it sees the Core completion pulse. The Core samples `core_start` on the edge after the Wrapper registers it. The bare Core RUN window is $K+2N-2$ (19 cycles here), while the observed pulse-to-pulse interval is 20 cycles.
- The Wrapper samples `core_done` on the following rising edge and registers sticky `STATUS.DONE`. The Host observes DONE when it accepts a STATUS read response carrying that bit. The Host then reads C and accepts the final C response at `last_c_response`.
- In `comparison.csv`, `done_cycle` is the observed `core_done` timestamp, and `start_cycle` is the observed `core_start` timestamp. Their difference is `compute_cycles`. The `done_poll` interval starts after the START write response and ends when the Host accepts the first STATUS response with DONE set. These intervals overlap in this run.
- For the Mini GPU synchronous call, use `last_c_response` as the completion boundary and `end_to_end = last_c_response - first_request` as the latency. Compute elapsed cycles from those timestamps. `repeat_task` extends the same interval through the ACK write response.

## Transaction evidence

- Unpacked A and B each use bursts of 16, 16, and 2 beats at the legacy
  `0x1000` and `0x2000` windows. Every beat uses `WSTRB=0x1`.
- Packed A and B each use one 9-beat burst at `0x4000` and `0x5000`. The first
  eight beats use `WSTRB=0xf`, and the ninth uses `WSTRB=0x3` for the final two
  valid INT8 lanes.
- All eight transactions receive `OKAY`; `AxLEN`, AW, first/last W, WLAST, and B
  completion cycles are recorded in `transaction_events.csv`.

The earlier packed regression's 62-cycle `total` uses a different boundary: it
starts before a two-cycle preflight status read and includes ACK. Removing that
preflight gives the controlled benchmark's 60-cycle repeat-task interval. Its
22-cycle writes and 24-cycle ready-confirmed load are otherwise identical to
this run.

## Reproduction

From any working directory:

```bash
bash /path/to/systolic-array/scripts/run_v2_packed_performance.sh
```

Raw evidence is in `comparison.csv`, `transaction_events.csv`, `timeline.csv`,
`prediction_vs_measurement.csv`, `compile.log`, and `simulation.log` in this
directory. These are RTL simulation cycle counts for the stated BFM and Slave;
they are not CPU, DDR, or wall-clock performance measurements.
