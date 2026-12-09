# SCALE-Sim 安装与运行环境

| 项目 | 实测或锁定值 |
|---|---|
| 官方主仓库 | [scalesim-project/SCALE-Sim](https://github.com/scalesim-project/SCALE-Sim) |
| Git tag | `v3.0.0` |
| Git SHA | [`7fd972e7c650e81c77294c9433143a282235c5e7`](https://github.com/scalesim-project/SCALE-Sim/tree/7fd972e7c650e81c77294c9433143a282235c5e7) |
| 已安装 package metadata | `scalesim==2.0.2`，该 tag 的 `setup.py` 仍用此版本号 |
| WSL | Ubuntu 26.04 LTS，x86_64 |
| WSL 系统环境 | Python 3.14.4 可用，系统 pip 与 ensurepip 缺失 |
| 独立环境 | CPython 3.12.12、pip 26.3、uv 0.11.25、Git 2.53.0 |
| 默认外部位置 | `$HOME/.local/opt/scalesim-v3.0.0` 下的 `source/`、`venv/` |
| 独立验证环境 | `$HOME/.local/opt/scalesim-v3.0.0-repro` |
| 项目输入基线 | `milestone/v2-memory-scheduling`，`9c24d03398d3e3f6eed955d33322ce842708e984` |

环境初始化使用项目的 [setup runner](../../scripts/setup_v3_scalesim.sh)。在外部环境目录使用 venv 的 Python 执行：

```bash
"$python" -m pip install -r "$repo/experiments/v3/scalesim/requirements.lock"
"$python" -m pip install --no-deps --no-build-isolation --force-reinstall ./source
"$python" -m pip check
"$python" -m scalesim.scale --help
"$python" -m pip freeze --all
```

官方 tag 的默认依赖范围未锁定。首次安装取得 NumPy 2.5.5，首组 OS 在 `double_buffered_scratchpad_mem.py:service_memory_requests` 的 `int(max(ofmap_serviced_cycles))` 处因一维单元素数组无法转标量而退出。NumPy 1.26.4 与 pandas 2.2.3 运行通过。最终固定全部 Python 依赖及构建工具，并在独立环境从空目录重新安装。安装阶段仅使用 package 所需依赖，无第三方算法补丁、sudo pip、系统 Python、全局 PATH 或启动文件改动。初次手工安装的 uv 曾在用户目录的 `.local/bin` 提供 Python 符号链接，复现脚本使用 `--no-bin`，通过显式 venv 路径调用。

[pip freeze 对应的锁定发行包](../../experiments/v3/scalesim/requirements.lock)加上 `scalesim @ file://<environment>/source`。未编辑的 `pip-freeze.txt` 与实际命令日志在被忽略的安装及运行目录。初始失败日志在 `build/v3/scalesim/run.0Yjgy8ua/exp01_os_single/stderr.log`，锁定环境的安装证据在 `build/v3/scalesim/install.YHnIrvyS/`。

实际入口为 `python -m scalesim.scale -c CONFIG -t TOPOLOGY -l LAYOUT -p OUTPUT_DIR -i gemm -s Y`。该 tag 的 CLI 验证了 `-c -t -l -p -i -s`。源码 `scalesim/scale.py` 解析 `-s`，但构造器固定传 `save_disk_space=False`，本轮以每组实际存在的六份 trace 为证。
