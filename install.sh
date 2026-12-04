#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
profile=studio
wheelhouse=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --profile) profile="$2"; shift 2;;
    --wheelhouse) wheelhouse="$(realpath "$2")"; shift 2;;
    *) echo "Unknown argument: $1" >&2; exit 2;;
  esac
done
case "$profile" in core) target=".";; studio) target=".[studio,export]";; *) exit 2;; esac
python3 -m venv .venv
if [ -n "$wheelhouse" ]; then
  .venv/bin/python -m pip install --no-index --find-links "$wheelhouse" "$target"
else
  .venv/bin/python -m pip install "$target"
fi
.venv/bin/python -m aethersignal doctor --json
