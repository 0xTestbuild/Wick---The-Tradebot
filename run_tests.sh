#!/usr/bin/env bash
# Runs the whole suite as three independent processes and prints each summary. Extra arguments go to pytest.
cd "$(dirname "$0")" || exit 1
PY=${PYTHON:-.venv/bin/python}
[ -x "$PY" ] || PY=python
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
mapfile -t files < <(ls tests/test_*.py | sort)
pids=()
for k in 0 1 2; do
  part=(); for i in "${!files[@]}"; do (( i % 3 == k )) && part+=("${files[$i]}"); done
  "$PY" -m pytest -p no:cacheprovider -o addopts="--strict-markers -q" "${part[@]}" "$@" > "$tmp/$k" 2>&1 & pids+=($!)
done
code=0; for k in 0 1 2; do wait "${pids[$k]}" || code=1; done
cat "$tmp"/0 "$tmp"/1 "$tmp"/2; exit $code
