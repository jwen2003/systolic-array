#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$script_dir/.." && pwd)"
cd "$repo_root"
mkdir -p build/v2_dma_rtl
out="$(mktemp -d "$repo_root/build/v2_dma_rtl/run.XXXXXXXX")"
echo "Results: $out"
verilator --binary --timing --assert -Wall -j 4 \
  --top-module tb_systolic_axi_dma_top --Mdir "$out/obj_dir" \
  rtl/core/systolic_pe.sv rtl/core/systolic_array.sv rtl/core/input_feeder.sv \
  rtl/core/systolic_controller.sv rtl/core/systolic_array_top.sv \
  rtl/wrapper/axi_lite_slave.sv rtl/wrapper/axi_dual_bank_burst_write_slave.sv \
  rtl/wrapper/systolic_dual_bank_device.sv rtl/wrapper/axi_c_burst_read_slave.sv \
  rtl/wrapper/systolic_axi_dual_bank_burst_read_top.sv \
  rtl/wrapper/systolic_batch_dma.sv rtl/wrapper/systolic_axi_dma_top.sv \
  tb/wrapper/integration/tb_systolic_axi_dma_top.sv \
  >"$out/compile.log" 2>&1 || { tail -100 "$out/compile.log" >&2; exit 1; }
(cd "$out"; ./obj_dir/Vtb_systolic_axi_dma_top 2>&1 | tee simulation.log)
