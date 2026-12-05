#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$script_dir/.." && pwd)"
out="$repo_root/build/v2_dma_scheduling"
top=systolic_axi_dual_bank_burst_read_top
action=${1:-all}
n=32 k=32 obj_dir="$out/obj_dir"
case "$action" in
  baseline|all) ;;
  n16k64) n=16; k=64; obj_dir="$out/obj_dir_n16k64" ;;
  *) echo "usage: $0 [baseline|all|n16k64]" >&2; exit 2 ;;
esac
cd "$repo_root"
mkdir -p "$out"
run_dir="$(mktemp -d "$out/run.XXXXXXXX")"
echo "Results: $run_dir"
verilator --cc --exe --build -j 4 --timing --assert -Wall --public-flat-rw \
  --top-module "$top" "-GN=$n" "-GK=$k" "-GPACKED_ENABLE=1'b1" \
  --Mdir "$obj_dir" -CFLAGS "-std=c++17 -DDUAL_BANK -DC_BURST_READ -DBENCH_N=$n -DBENCH_K=$k" \
  rtl/core/systolic_pe.sv rtl/core/systolic_array.sv rtl/core/input_feeder.sv \
  rtl/core/systolic_controller.sv rtl/core/systolic_array_top.sv \
  rtl/wrapper/axi_lite_slave.sv rtl/wrapper/axi_dual_bank_burst_write_slave.sv \
  rtl/wrapper/systolic_dual_bank_device.sv rtl/wrapper/axi_c_burst_read_slave.sv \
  "rtl/wrapper/$top.sv" "$repo_root/sim/comparison/double_buffer_performance_benchmark.cpp" \
  >"$run_dir/compile.log" 2>&1 || { tail -80 "$run_dir/compile.log" >&2; exit 1; }

simulate() {
  local name=$1
  shift
  mkdir "$run_dir/$name"
  (cd "$run_dir/$name"; "$obj_dir/V$top" "$@" 2>&1 | tee simulation.log)
}

simulate baseline
if [[ "$action" != baseline ]]; then
  for period in 1 2; do
    simulate "p${period}_dma" --writeback dma 0 4 "$period" 2 0 0
    for gap in 0 8 32; do
      simulate "p${period}_host${gap}" --writeback host "$gap" 4 "$period" 2 0 0
    done
  done
fi
if [[ "$action" == n16k64 ]]; then
  read -r period gap < <(python3 "$script_dir/check_v2_dma_scheduling.py" "$run_dir" --select-gap)
  simulate "p${period}_host$((gap - 1))" --writeback host "$((gap - 1))" 4 "$period" 2 0 0
  simulate "p${period}_host${gap}" --writeback host "$gap" 4 "$period" 2 0 0
  python3 "$script_dir/check_v2_dma_scheduling.py" "$run_dir" --n16k64 "$period" "$gap"
elif [[ "$action" == all ]]; then
  simulate tail_full --writeback dma 0 1 2 2 0 0
  simulate tail_buffered --writeback dma 0 1024 1 12 0 0
  simulate final_delayed --writeback dma 0 4 1 2 37 0
  if simulate final_slverr --writeback dma 0 4 1 2 37 1; then
    echo "Injected SLVERR incorrectly succeeded" >&2; exit 1
  else
    status=$?
    [[ "$status" == 2 ]] || exit "$status"
  fi
  python3 "$script_dir/check_v2_dma_scheduling.py" "$run_dir"
fi
