#!/usr/bin/env bash
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT"

if (( $# != 1 )) || [[ -z "${1//[[:space:]]/}" ]]; then
    printf 'usage: %s "hypothesis: nonblank description"\n' "$0" >&2
    exit 2
fi

exec .venv/bin/python runner.py experiment --note "$1"
