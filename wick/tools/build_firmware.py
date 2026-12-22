"""Builds the folder that is copied onto the robot, from the firmware here and pinned library versions from PyPI.

python wick/tools/build_firmware.py             -> wick/dist/CIRCUITPY (readable .py files, also used by the virtual robot)
python wick/tools/build_firmware.py --mpy PATH  -> wick/dist/CIRCUITPY_mpy too, compiled with mpy-cross 11.0.1. Needs less memory on the robot.
"""
import argparse
import hashlib
import io
import json
import shutil
import subprocess
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIBS = {   # name on PyPI, version, sha256 of the wheel
    "adafruit-circuitpython-busdevice": ("5.2.17", "5a834fbe0b88b07d20494bec566815da154aa4b1b668e2e665277b34b3578e44"),
    "adafruit-circuitpython-display-text": ("5.0.7", "17394da89379fb7b190a6527c161f5b45f8c4e8748095bde6864ace10cb02dfc"),
    "adafruit-circuitpython-neopixel": ("6.4.2", "1a471557e7b82c98894ec27c23910149c5ef76ce39420f054773943dfe56970e"),
    "adafruit-circuitpython-pixelbuf": ("2.1.0", "6ac47751fea2e64c8f7c4e93980ee560debad40dda5f646fdcb90a7ff44a12c3"),
    "adafruit-circuitpython-seesaw": ("1.18.2", "d1b39e8b1144403c468a6995dab38ac36757f9ce485513b18b0a52a1292c2f32"),
    "adafruit-circuitpython-st7789": ("2.1.6", "be280692b3d368f09e6979c56484662b6583b218e3e8db7d8e101734215bd0a1"),
}
SKIP = ("adafruit_seesaw/crickit", "adafruit_seesaw/robohat", "adafruit_seesaw/tftshield18", "adafruit_display_text/bitmap_label", "adafruit_display_text/scrolling_label",
        "adafruit_display_text/outlined_label", "adafruit_display_text/text_box", "adafruit_seesaw/analoginput", "adafruit_seesaw/keypad", "adafruit_seesaw/pwmout")


def get(url):
    for wait in (2, 5, 0):              # a dropped connection is common, so try three times
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except OSError:
            if not wait:
                raise
            time.sleep(wait)


def fetch(name, version, sha):
    info = json.loads(get(f"https://pypi.org/pypi/{name}/{version}/json"))
    data = get(next(u["url"] for u in info["urls"] if u["digests"]["sha256"] == sha))
    if hashlib.sha256(data).hexdigest() != sha:
        raise SystemExit(f"{name}: the download does not match its checksum")
    return data


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--mpy", type=Path, help="path of mpy-cross for CircuitPython 11.0.1")
    a = a.parse_args()
    out = ROOT / "dist" / "CIRCUITPY"
    shutil.rmtree(out, ignore_errors=True)
    lib = out / "lib"
    lib.mkdir(parents=True)
    for name, (version, sha) in LIBS.items():
        with zipfile.ZipFile(io.BytesIO(fetch(name, version, sha))) as z:
            for n in z.namelist():
                if n.endswith(".py") and ".dist-info" not in n and not n.startswith(SKIP) and ".." not in n and not n.startswith("/"):
                    (lib / n).parent.mkdir(parents=True, exist_ok=True)
                    (lib / n).write_bytes(z.read(n))
    for f in sorted((ROOT / "firmware").iterdir()):
        if f.suffix in (".py", ".toml"):
            shutil.copy(f, out / f.name)
    print(f"{out}: {sum(f.stat().st_size for f in out.rglob('*') if f.is_file()):,} bytes")
    if a.mpy:
        small = ROOT / "dist" / "CIRCUITPY_mpy"
        shutil.rmtree(small, ignore_errors=True)
        for f in sorted(out.rglob("*")):
            if not f.is_file():
                continue
            t = small / f.relative_to(out)
            t.parent.mkdir(parents=True, exist_ok=True)
            if f.suffix == ".py" and f.name not in ("boot.py", "code.py"):
                subprocess.run([str(a.mpy.resolve()), "-o", str(t.with_suffix(".mpy")), str(f)], check=True)
            else:
                shutil.copy(f, t)
        print(f"{small}: {sum(f.stat().st_size for f in small.rglob('*') if f.is_file()):,} bytes")


if __name__ == "__main__":
    main()
