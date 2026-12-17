#!/usr/bin/env bash
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")" && pwd)"
KEY_FILE="${GOOGLE_AQ_KEY_FILE:-$HOME/.config/google-aq/api.key}"
PYTHON="${GOOGLE_AQ_PYTHON:-python3}"
mkdir -p "$ROOT/logs" "$ROOT/state"
exec 9>"$ROOT/state/run.lock"
if ! flock -n 9; then
    echo "Another collector is running; skipping." >&2
    exit 0
fi
if [[ ! -r "$KEY_FILE" ]]; then
    echo "Missing readable API key file: $KEY_FILE" >&2
    exit 1
fi
export GOOGLE_AQ_API_KEY="$(<"$KEY_FILE")"
cd "$ROOT"
exec "$PYTHON" collect.py "${1:-run}" >>"$ROOT/logs/collect.log" 2>&1
