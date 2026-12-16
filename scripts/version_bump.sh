#!/usr/bin/env bash
set -euo pipefail

SCRIPT_PATH="${BASH_SOURCE[0]}"
case "$SCRIPT_PATH" in
  */*) SCRIPT_DIR="${SCRIPT_PATH%/*}" ;;
  *) SCRIPT_DIR="." ;;
esac
PYTHON_BIN="${PYTHON:-python}"
exec "$PYTHON_BIN" "$SCRIPT_DIR/release_version.py" bump "$@"
