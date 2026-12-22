#!/usr/bin/env bash
# One command from a clean checkout: installs once (needs internet), then builds the offline demo and opens the read only
# dashboard (needs no internet, account or key). Extra arguments go to "horizonlab demo".
set -euo pipefail
cd "$(dirname "$0")"
bash ./setup.sh
exec .venv/bin/python -m horizonlab demo "$@"
