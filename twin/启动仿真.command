#!/bin/zsh
set -eu
cd "$(dirname "$0")"
url="http://127.0.0.1:8766"
if curl --max-time 2 -fsS "$url/info" | grep -q '"shellCOM"'; then
    open "$url/"
    exit 0
fi
if [[ -x "$PWD/.venv/bin/python" ]]; then
    simulator_python="$PWD/.venv/bin/python"
else
    simulator_python="$HOME/DiceLab/run-20261215-01/env/bin/python"
    export PYTHONPATH="$PWD/packages"
fi
if [[ ! -x "$simulator_python" ]]; then
    echo '请按 README.md 在当前目录的 .venv 中安装仿真依赖。'
    exit 1
fi
(
    for attempt in {1..40}; do
        if curl --max-time 1 -fsS "$url/info" 2>/dev/null | grep -q '"shellCOM"'; then
            open "$url/"
            exit 0
        fi
        sleep 0.5
    done
) &
exec "$simulator_python" -u serve.py
