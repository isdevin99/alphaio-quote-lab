#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

VENV=.venv
PY="$VENV/bin/python"
PORT="${PORT:-8020}"

if [[ ! -x "$PY" ]]; then
  /opt/homebrew/bin/python3.11 -m venv "$VENV"
  "$PY" -m pip install --upgrade pip -q
fi
if ! "$PY" -c 'import hps_quote_client, fastapi, uvicorn' >/dev/null 2>&1; then
  "$PY" -m pip install -r requirements.txt -q
fi

printf 'AlphaIO 产品测试台: http://127.0.0.1:%s\n' "$PORT"
printf '配置文件: var/config.json (0600)；Ctrl+C 停止\n'
exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT"
