#!/usr/bin/env bash
set -euo pipefail
cd "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
env_root="${SCALESIM_ROOT:-$HOME/.local/opt/scalesim-v3.0.0}"
plot_python="${SHAPE_PLOT_PYTHON:-$HOME/.local/opt/scalesim-shape-plot/venv/bin/python}"
source="$env_root/source"
python="$env_root/venv/bin/python"
module=experiments/v3/scalesim_resource_sweep
[[ "$(git -C "$source" rev-parse HEAD)" == 7fd972e7c650e81c77294c9433143a282235c5e7 ]]
git -C "$source" diff --quiet HEAD --
"$python" -m pip check
mkdir -p build/v3/scalesim_resource_sweep
out="$(mktemp -d build/v3/scalesim_resource_sweep/run.XXXXXXXX)"
echo "Results: $out"
"$python" -m pip freeze --all > "$out/pip-freeze.txt"
"$python" --version > "$out/python-version.txt"
git rev-parse HEAD > "$out/project-head.txt"
git -C "$source" rev-parse HEAD > "$out/simulator-head.txt"
PYTHONPATH=experiments/v3/scalesim:experiments/v3/scalesim_dse \
    "$python" -B "$module/run_resources.py" "$source" "$out" | tee "$out/run.log"
PYTHONPATH=experiments/v3/scalesim "$python" -B "$module/audit_footprints.py" "$out"
"$plot_python" -B "$module/plot_resources.py" "$out"
