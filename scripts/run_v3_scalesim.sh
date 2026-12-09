#!/usr/bin/env bash
set -euo pipefail
cd "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
env_root="${SCALESIM_ROOT:-$HOME/.local/opt/scalesim-v3.0.0}"
pin=7fd972e7c650e81c77294c9433143a282235c5e7
python="$env_root/venv/bin/python"
source="$env_root/source"
inputs=experiments/v3/scalesim

[[ "$(git -C "$source" rev-parse HEAD)" == "$pin" ]]
git -C "$source" diff --quiet HEAD --
"$python" -m pip check
mkdir -p build/v3/scalesim
out="$(mktemp -d build/v3/scalesim/run.XXXXXXXX)"
echo "Results: $out"
"$python" -m scalesim.scale --help > "$out/cli-help.txt"
"$python" -m pip freeze --all > "$out/pip-freeze.txt"
"$python" --version > "$out/python-version.txt"
git rev-parse HEAD > "$out/project-head.txt"

run_one() {
    local id="$1" dataflow="$2" shape="$3" dir
    dir="$out/$id"
    mkdir "$dir"
    cp "$inputs/configs/$dataflow.cfg" "$dir/config.cfg"
    cp "$inputs/topologies/$shape.csv" "$dir/topology.csv"
    cp "$source/layouts/conv_nets/test.csv" "$dir/layout.csv"
    local -a args=( -m scalesim.scale -c "$dir/config.cfg" -t "$dir/topology.csv"
                    -l "$dir/layout.csv" -p "$dir" -i gemm -s Y )
    printf '%q ' "$python" "${args[@]}" > "$dir/command.sh"
    printf '\n' >> "$dir/command.sh"
    "$python" "${args[@]}" > "$dir/stdout.log" 2> "$dir/stderr.log"
    echo "Ran $id"
}
run_one exp01_os_single os single
run_one exp02_ws_single ws single
run_one exp03_os_shared_b os shared_b
run_one exp04_ws_shared_b ws shared_b
"$python" "$inputs/extract_results.py" "$out"
