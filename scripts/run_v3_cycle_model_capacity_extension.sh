#!/usr/bin/env bash
set -euo pipefail
cd "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
plot_python="${SHAPE_PLOT_PYTHON:-$HOME/.local/opt/scalesim-shape-plot/venv/bin/python}"
mkdir -p build/v3/cycle_model_capacity_extension
out="$(mktemp -d build/v3/cycle_model_capacity_extension/run.XXXXXXXX)"
echo "Results: $out"
python3 --version > "$out/python-version.txt"
git rev-parse HEAD > "$out/project-head.txt"
PYTHONPATH=experiments/v3/cycle_model python3 -B \
    experiments/v3/scalesim_resource_sweep/cycle_capacity.py "$out"
"$plot_python" -B experiments/v3/scalesim_resource_sweep/plot_resources.py "$out" cycle
