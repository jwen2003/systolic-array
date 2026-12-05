#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"
if [[ "${1:-}" == --summarize && $# == 2 ]]; then
  exec python3 scripts/summarize_v2_dma_physical.py "$2"
fi
[[ $# == 0 ]] || { echo "Usage: $0 [--summarize COMPLETED_RUN_DIR]" >&2; exit 2; }
pin=6101364b2d7909dd797e1e3e7f80695401cfa4e4
image=openroad/orfs@sha256:73bd87efa06758865277f347fbc6b932642d8ab21a5430c5ce5480aaa60c27d0
threads="${OPENROAD_THREADS:-8}"
[[ "$threads" =~ ^[1-9][0-9]*$ ]] || exit 2
orfs="$(realpath "${ORFS_ROOT:?Set ORFS_ROOT to the pinned ORFS checkout}")"
[[ "$(git -C "$orfs" rev-parse HEAD)" == "$pin" ]] || { echo 'ORFS commit mismatch' >&2; exit 2; }
yosys="${OSS_CAD_SUITE_ROOT:-$HOME/.local/opt/oss-cad-suite-20260830}/bin/yosys"
[[ -x "$yosys" ]] || { echo "Missing Yosys: $yosys" >&2; exit 2; }
docker image inspect "$image" >/dev/null
mkdir -p build/openroad/v2_dma_physical
batch="$(mktemp -d "$repo_root/build/openroad/v2_dma_physical/run.XXXXXXXX")"
echo "Physical comparison: $batch"
docker_base=(docker run --rm -v "$orfs/flow:/OpenROAD-flow-scripts/flow:ro" -v "$repo_root:/work")
{
  git rev-parse HEAD; git status --short
  printf 'ORFS=%s\nimage=%s\nthreads_per_variant=%s\n' "$pin" "$image" "$threads"
  "$yosys" -V
  "${docker_base[@]}" "$image" bash -lc 'source /OpenROAD-flow-scripts/env.sh >/dev/null; yosys -V; openroad -version; sta -version; klayout -v'
  (cd "$orfs"; sha256sum flow/platforms/nangate45/{config.mk,lib/NangateOpenCellLibrary_typical.lib})
} >"$batch/manifest.txt" 2>&1
sources=(rtl/core/{systolic_pe,systolic_array,input_feeder,systolic_controller,systolic_array_top}.sv
         rtl/wrapper/{axi_lite_slave,axi_dual_bank_burst_write_slave,systolic_dual_bank_device,axi_c_burst_read_slave,systolic_axi_dual_bank_burst_read_top}.sv)
mkdir "$batch/snapshot"
cp --parents "${sources[@]}" rtl/wrapper/{systolic_batch_dma,systolic_axi_dma_top}.sv \
  physical/nangate45_dma/{constraint.sdc,frontend.tcl,audit.tcl} "$batch/snapshot/"
(cd "$batch/snapshot"; find . -type f -print0 | sort -z | xargs -0 sha256sum) >"$batch/source_sha256.txt"

run_one() {
  local variant="$1" top="$2" out rel base flow
  out="$batch/$variant"
  rel="${out#"$repo_root/"}"
  base="$rel/work/results/nangate45/$variant/base"
  mkdir -p "$out"/{frontend,mapped,final}
  local -a files=("${sources[@]}")
  if [[ "$variant" == dma ]]; then files+=(rtl/wrapper/{systolic_batch_dma,systolic_axi_dma_top}.sv); fi
  printf '%s\n' "${files[@]}" >"$out/filelist.f"
  cp "$batch/snapshot/physical/nangate45_dma/"{constraint.sdc,audit.tcl} "$out/"
  cat >"$out/config.mk" <<EOF
export PLATFORM = nangate45
export DESIGN_NAME = $top
export DESIGN_NICKNAME = $variant
export VERILOG_FILES = /work/$rel/frontend/post_proc.v
export SDC_FILE = /work/$rel/constraint.sdc
export CLOCK_PORT = clk
export CLOCK_PERIOD = 2.500
export CORE_UTILIZATION = 50
export CORE_ASPECT_RATIO = 1
export PLACE_DENSITY_LB_ADDON = 0.10
export LEC_CHECK = 0
EOF
  echo frontend >"$out/stage"
  (cd "$batch/snapshot"; SYNTH_TOP="$top" SYNTH_FILELIST="$out/filelist.f" FRONTEND_OUT_DIR="$out/frontend" \
    "$yosys" -c physical/nangate45_dma/frontend.tcl) >"$out/frontend/yosys.log" 2>&1
  flow="source /OpenROAD-flow-scripts/env.sh >/dev/null; cd /OpenROAD-flow-scripts/flow; make -j1 DESIGN_CONFIG=/work/$rel/config.mk"
  local -a work=(-e FLOW_HOME=/OpenROAD-flow-scripts/flow -e WORK_HOME="/work/$rel/work"
                -e OPENROAD_NUM_THREADS="$threads" -e OMP_NUM_THREADS="$threads")
  echo synth >"$out/stage"
  "${docker_base[@]}" "${work[@]}" "$image" bash -lc "$flow synth" >"$out/synth.log" 2>&1
  echo mapped_sta >"$out/stage"
  "${docker_base[@]}" -e SYNTH_TOP="$top" -e AUDIT_STAGE=mapped -e AUDIT_DIR="/work/$rel/mapped" \
    -e MAPPED_NETLIST="/work/$base/1_2_yosys.v" -e STA_SDC="/work/$rel/constraint.sdc" \
    "$image" bash -lc "source /OpenROAD-flow-scripts/env.sh >/dev/null; sta -exit /work/$rel/audit.tcl" >"$out/mapped/sta.log" 2>&1
  if [[ ! -s "$out/mapped/timing.rpt" ]] || grep -q '^Error:' "$out/mapped/sta.log"; then
    echo "Mapped STA failed: $out/mapped/sta.log" >&2
    return 1
  fi
  echo physical >"$out/stage"
  "${docker_base[@]}" "${work[@]}" "$image" bash -lc "$flow finish" >"$out/physical.log" 2>&1
  echo final_sta >"$out/stage"
  for artifact in 6_final.{odb,sdc,spef,gds}; do test -s "$base/$artifact"; done
  "${docker_base[@]}" -e SYNTH_TOP="$top" -e AUDIT_STAGE=final -e AUDIT_DIR="/work/$rel/final" \
    -e FINAL_ODB="/work/$base/6_final.odb" -e FINAL_SDC="/work/$base/6_final.sdc" -e FINAL_SPEF="/work/$base/6_final.spef" \
    "$image" bash -lc "source /OpenROAD-flow-scripts/env.sh >/dev/null; openroad -exit /work/$rel/audit.tcl" >"$out/final/sta.log" 2>&1
  for stage in mapped final; do
    [[ -s "$out/$stage/hold_top5.rpt" && -s "$out/$stage/setup_top5.rpt" ]]
    if grep -q '^Error:' "$out/$stage/sta.log"; then
      echo "STA failed: $out/$stage/sta.log" >&2
      return 1
    fi
  done
  echo complete >"$out/stage"
}

run_pair() {
  local baseline_pid dma_pid status=0
  run_one baseline systolic_axi_dual_bank_burst_read_top &
  baseline_pid=$!
  run_one dma systolic_axi_dma_top &
  dma_pid=$!
  wait "$baseline_pid" || status=1
  wait "$dma_pid" || status=1
  ((status==0)) || { echo "Run failed; diagnostics: $batch" >&2; return "$status"; }
  python3 scripts/summarize_v2_dma_physical.py "$batch"
}
run_pair
