#!/usr/bin/env bash
# Wick's tests in four parallel parts, about 45 seconds. Offline, after tools/build_firmware.py has run once.
cd "$(dirname "$0")/.." || exit 1
PY=${PYTHON:-.venv/bin/python}
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
pids=()
part() { "$PY" -m pytest -q -p no:cacheprovider "$@" > "$tmp/${#pids[@]}" 2>&1 & pids+=($!); }
part wick/tests/test_bridge.py wick/tests/test_robot_files.py wick/tests/test_horizonlab.py
part wick/tests/test_coinlore.py wick/tests/test_practice_edition.py wick/tests/test_cli.py wick/tests/test_phone.py wick/tests/test_app.py wick/tests/test_live.py wick/tests/test_platforms.py wick/tests/test_signin.py wick/tests/test_active.py wick/tests/test_popular.py wick/tests/test_plus.py
part wick/tests/test_bench.py -k model
part wick/tests/test_bench.py -k "not model"
code=0; for p in "${pids[@]}"; do wait "$p" || code=1; done
cat "$tmp"/*; exit $code
