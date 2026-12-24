#!/bin/bash
# Double click on a Mac: starts the live watcher and opens its page. It only reads. The first start asks for the OANDA practice key.
cd "$(dirname "$0")" || exit 1
for p in /usr/bin/python3 python3; do
  if "$p" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then exec "$p" src/horizonlab/watch.py "$@"; fi
done
echo "Python 3 is missing. Install it from python.org, then start this again."
read -r -p "Press Return to close."
