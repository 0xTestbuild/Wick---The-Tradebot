"""Builds the companion as a program that needs no Python: python wick/tools/package_app.py -> wick/dist/app

Run it on the system it is for. Needs `pip install pyinstaller==6.22.3` and the companion's own packages. The result is not signed.
"""
import subprocess
import sys
from pathlib import Path

WICK = Path(__file__).resolve().parents[1]
OUT = WICK / "dist" / "app"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    start = OUT / "start.py"
    start.write_text("import sys\nfrom wick_companion.__main__ import main\nsys.exit(main())\n")
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--name", "Wick", "--distpath", str(OUT), "--workpath", str(OUT / "work"), "--specpath", str(OUT / "work"),
           "--paths", str(WICK / "companion"), "--collect-data", "wick_companion", "--collect-submodules", "keyring.backends", "--copy-metadata", "keyring", "--collect-data", "tzdata", "--exclude-module", "horizonlab", "--exclude-module", "wick_companion.six",
           "--exclude-module", "pandas", "--exclude-module", "PIL", "--exclude-module", "pytest"]
    if sys.platform != "linux":
        cmd += ["--windowed"]
    return subprocess.call([*cmd, str(start)])


if __name__ == "__main__":
    sys.exit(main())
