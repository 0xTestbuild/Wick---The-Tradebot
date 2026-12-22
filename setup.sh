#!/usr/bin/env bash
# Installs the pinned, hash checked packages into .venv. Needs internet once. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  "${PYTHON:-python3}" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else "Python 3.12 or newer is needed. Set PYTHON to its path.")'
  "${PYTHON:-python3}" -m venv .venv
fi
if ! cmp -s requirements.txt .venv/installed-requirements.txt; then
  echo "Installing the pinned packages. This happens once."
  .venv/bin/python -m pip install --quiet --disable-pip-version-check --require-hashes -r requirements.txt
  cp requirements.txt .venv/installed-requirements.txt
fi
# make "python -m horizonlab" work from any folder of this checkout
echo "$PWD/src" > "$(.venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')/horizonlab.pth"
