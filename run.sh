#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD"
PORT="${1:-8765}"
if [ -x ".venv/bin/python" ]; then
  PYTHON=".venv/bin/python"
else
  PYTHON="${PYTHON:-python3}"
fi
echo "家和账房 HomeLedger: http://127.0.0.1:${PORT}"
echo "演示账号：13800138000 / 13900139000，验证码 123456"
exec "$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT"
