#!/usr/bin/env bash
set -euo pipefail
repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
env_root="$(realpath -m -- "${SCALESIM_ROOT:-$HOME/.local/opt/scalesim-v3.0.0}")"
case "$env_root/" in
    "$repo/"*) echo "Set SCALESIM_ROOT outside the project repository." >&2; exit 2 ;;
esac
url=https://github.com/scalesim-project/SCALE-Sim
pin=7fd972e7c650e81c77294c9433143a282235c5e7
mkdir -p "$env_root"
if [[ ! -d "$env_root/source" ]]; then
    git clone --branch v3.0.0 --depth 1 "$url" "$env_root/source"
fi
[[ "$(git -C "$env_root/source" remote get-url origin)" == "$url" ]]
[[ "$(git -C "$env_root/source" rev-parse HEAD)" == "$pin" ]]
git -C "$env_root/source" diff --quiet HEAD --

uv="$env_root/bin/uv"
if [[ ! -x "$uv" ]]; then
    curl -LsSf https://astral.sh/uv/0.11.25/install.sh |
        env UV_UNMANAGED_INSTALL="$env_root/bin" sh
fi
[[ "$("$uv" --version)" == "uv 0.11.25"* ]]
export UV_PYTHON_INSTALL_DIR="$env_root/python"
export UV_CACHE_DIR="$env_root/uv-cache"
"$uv" python install --no-bin 3.12.12
if [[ ! -d "$env_root/venv" ]]; then
    "$uv" venv --python 3.12.12 --seed "$env_root/venv"
fi
python="$env_root/venv/bin/python"
[[ "$("$python" --version)" == "Python 3.12.12" ]]
mkdir -p "$repo/build/v3/scalesim"
logs="$(mktemp -d "$repo/build/v3/scalesim/install.XXXXXXXX")"
echo "Install evidence: $logs"
cd "$env_root"
{
    set -x
    "$python" -m pip install -r "$repo/experiments/v3/scalesim/requirements.lock"
    "$python" -m pip install --no-deps --no-build-isolation --force-reinstall ./source
    "$python" -m pip check
} > "$logs/install.log" 2>&1
"$python" -m scalesim.scale --help | tee "$logs/cli-help.txt"
"$python" -m pip freeze --all > "$logs/pip-freeze.txt"
{
    printf 'source_url=%s\nsource_commit=%s\n' "$url" "$pin"
    "$python" --version
    "$python" -c 'from importlib.metadata import version; print("scalesim==" + version("scalesim"))'
    "$uv" --version
    git --version
} > "$logs/manifest.txt"
