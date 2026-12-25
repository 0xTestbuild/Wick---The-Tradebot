#!/usr/bin/env bash
# Fetches Python and numpy for iOS and copies Wick's program into the project. Run it once, and again after each change in wick/companion.
#   prepare.sh            the full app
#   prepare.sh practice   the edition for the App Store with pretend money only, see ../practice
#   prepare.sh store      the same, and stops if something that Apple asks for is still missing in it
set -euo pipefail
cd "$(dirname "$0")"
PY=3.15.0
mkdir -p support/get support/app
fetch() {   # address, checksum
  local f; f="support/get/$(basename "$1")"
  [ -f "$f" ] || curl -fsSL --retry 4 -o "$f" "$1"
  echo "$2  $f" | shasum -a 256 -c - >/dev/null || { rm -f "$f"; echo "Wrong checksum: $1" >&2; exit 1; }
}
fetch "https://www.python.org/ftp/python/$PY/python-$PY-iOS-XCframework.tar.gz" 68e98ab35cc0643ba3a227a8c7768da45c2a5e67dbe1bc26598537e96680fd19
if [ ! -d support/Python.xcframework ]; then tar xzf "support/get/python-$PY-iOS-XCframework.tar.gz" -C support; rm -rf support/testbed; fi
for k in iphoneos iphonesimulator; do
  arch=arm64
  if [ "$k" = iphonesimulator ]; then arch=$(uname -m); fi        # the simulator runs on the processor of this Mac
  rm -rf "support/app_packages.$k"
  python3 -m pip install -q --disable-pip-version-check --no-deps --require-hashes --only-binary=:all: --platform "ios_17_0_${arch}_$k" --python-version 3.15 --implementation cp --abi cp315 \
    --index-url https://pypi.org/simple --extra-index-url https://pypi.anaconda.org/beeware/simple --target "support/app_packages.$k" -r ../requirements-ios.txt
  rm -rf "support/app_packages.$k/bin" "support/app_packages.$k"/numpy/{_core,lib,linalg,fft,random,ma,polynomial,matrixlib,typing,testing,f2py}/tests "support/app_packages.$k"/numpy/{tests,f2py}
done
version=$(sed -nE 's/^version = "([0-9.]+)"/WICK_VERSION = \1/p' ../../companion/pyproject.toml)
rm -rf support/app/wick_companion
case "${1:-full}" in
  full)
    rsync -a --exclude __pycache__ --exclude __main__.py --exclude horizonlab.py --exclude six.py ../../companion/wick_companion support/app/
    echo "$version" > support/Version.xcconfig ;;
  practice|store)
    more=""; if [ "$1" = store ]; then more=--store; fi
    names=$(python3 ../practice/make.py support/app $more)
    printf '%s\n' "$version" "$names" > support/Version.xcconfig ;;
  *) echo "prepare.sh, prepare.sh practice or prepare.sh store" >&2; exit 1 ;;
esac
echo "Ready. Open Wick.xcodeproj"
