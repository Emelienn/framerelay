#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
WORKSPACE=${1:-"$PWD"}
python3 -m framerelay doctor
printf '%s\n' 'Open http://127.0.0.1:8765 on this computer.'
exec python3 -m framerelay serve --workspace "$WORKSPACE"
