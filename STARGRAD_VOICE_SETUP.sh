#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
  exec python3 scripts/stargrad_voice_setup.py "$@"
fi
echo "Python 3 is required." >&2
exit 127
