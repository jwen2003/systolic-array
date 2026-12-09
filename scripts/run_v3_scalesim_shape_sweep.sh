#!/usr/bin/env bash
set -euo pipefail
cd "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
env_root="${SCALESIM_ROOT:-$HOME/.local/opt/scalesim-v3.0.0}"
plot_python="${SHAPE_PLOT_PYTHON:-$HOME/.local/opt/scalesim-shape-plot/venv/bin/python}"
source="$env_root/source"
python="$env_root/venv/bin/python"
experiment=experiments/v3/scalesim_dse
[[ "$(git -C "$source" rev-parse HEAD)" == 7fd972e7c650e81c77294c9433143a282235c5e7 ]]
git -C "$source" diff --quiet HEAD --
"$python" -m pip check
"$plot_python" -c 'import matplotlib; assert matplotlib.__version__ == "3.10.8"'
mkdir -p build/v3/scalesim_shape_sweep
out="$(mktemp -d build/v3/scalesim_shape_sweep/run.XXXXXXXX)"
echo "Results: $out"
"$python" -m pip freeze --all > "$out/pip-freeze.txt"
"$plot_python" -c 'import sys, matplotlib; print(sys.version); print(matplotlib.__version__)' > "$out/plotter-version.txt"
"$python" -m scalesim.scale --help > "$out/cli-help.txt"
git rev-parse HEAD > "$out/project-head.txt"
git -C "$source" rev-parse HEAD > "$out/simulator-head.txt"
PYTHONPATH=experiments/v3/scalesim "$python" -B "$experiment/run_sweep.py" "$source" "$out"
"$plot_python" -B "$experiment/plot_results.py" "$out"
