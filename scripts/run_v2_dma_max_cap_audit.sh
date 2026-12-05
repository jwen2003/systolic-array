#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
p=build/openroad/v2_dma_physical/run.Hj1TtEdX
# The archived pin classifications only apply to this physical batch.
for variant in baseline dma; do
    for suffix in odb sdc spef; do
        test -s "$p/$variant/work/results/nangate45/$variant/base/6_final.$suffix"
    done
done
orfs="$(realpath "${ORFS_ROOT:?Set ORFS_ROOT to the pinned checkout}")"
image=openroad/orfs@sha256:73bd87efa06758865277f347fbc6b932642d8ab21a5430c5ce5480aaa60c27d0
[[ "$(git -C "$orfs" rev-parse HEAD)" == 6101364b2d7909dd797e1e3e7f80695401cfa4e4 ]]
lib="$orfs/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib"
[[ "$(sha256sum <"$lib" | cut -d' ' -f1)" == 8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1 ]]
extract() {
    local variant="$1" derived="$p/$1/work/results/nangate45/$1/base" out="$p/max_cap_audit/$1"
    mkdir -p "$out"
    docker run --rm -v "$PWD:/work" -v "$orfs/flow:/OpenROAD-flow-scripts/flow:ro" \
      -e VARIANT_DIR="/work/$derived" -e AUDIT_OUT="/work/$out" "$image" \
      bash -lc "source /OpenROAD-flow-scripts/env.sh >/dev/null && openroad -exit /work/physical/nangate45_dma/max_cap_audit.tcl" \
      >"$out/extract.log" 2>&1
    test -s "$out/max_cap.rpt" && test -s "$out/connectivity.tsv"
}
extract baseline & baseline_pid=$!
extract dma & dma_pid=$!
wait "$baseline_pid"
wait "$dma_pid"
