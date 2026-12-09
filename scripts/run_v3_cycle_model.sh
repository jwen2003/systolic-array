#!/usr/bin/env bash
set -euo pipefail
cd "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
model=experiments/v3/cycle_model
python="${PYTHON:-python3}"
mkdir -p build/v3/cycle_model
batch="$(mktemp -d build/v3/cycle_model/run.XXXXXXXX)"
echo "Results: $batch"
"$python" --version > "$batch/python-version.txt"
git rev-parse HEAD > "$batch/project-head.txt"
PYTHONPATH="$model" "$python" -B -m unittest discover -s "$model/tests" -v 2>&1 |
    tee "$batch/tests.log"
"$python" -B "$model/run_experiments.py" "$batch/results" | tee "$batch/experiments.log"
