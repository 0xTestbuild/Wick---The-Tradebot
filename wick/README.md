# Wick: robot program and companion

Wick is a small desk robot with a screen, a dial, a Pause key and lights. It shows what a trading program on your computer wants to do, and a held dial approves one exact order.

**Simulated funds only. Live trading is disabled in the code.** No robot has been built yet. Everything here was tested on a virtual robot that runs the same robot program. What was checked, and what still needs real parts, is in [docs/CHECKS.md](docs/CHECKS.md).

## Try it without a robot

You need Python 3.12 or newer. From the repository folder:

```bash
python3 -m venv .venv                              # skip this line if setup.sh has made it
.venv/bin/pip install -e "wick/companion[virtual]"
.venv/bin/python wick/tools/build_firmware.py      # downloads the pinned robot libraries once
.venv/bin/wick run --virtual
```

Open <http://127.0.0.1:7412/>. On Windows use `.venv\Scripts\` instead of `.venv/bin/`.

1. Press the dial (Space) to start the demo.
2. Hold Pause (P) for one second. Entries always start paused.
3. The screen shows ACME. Press the dial to see the exact order.
4. Hold the dial until the bar is full. The first simulated fill appears about a second later.
5. Turn to the ACME holding, press, and hold again to sell.

The result reads **PRICE UP 0.5%** and **YOU LOST $0.15**. Both are true: the asset rose by $0.05 and two fees cost $0.20.

## Use your trading program

```bash
bash setup.sh                                      # Horizon Lab's own packages
.venv/bin/pip install -e "wick/companion[virtual]"
.venv/bin/wick run --virtual --desk horizonlab
.venv/bin/python -m horizonlab dashboard --db ~/.config/wick/data/horizonlab.sqlite
.venv/bin/python -m horizonlab audit --db ~/.config/wick/data/horizonlab.sqlite
```

This replays Horizon Lab's seeded, invented market with $10 for each of three assets. Its engine, risk rules and records are unchanged. Wick only adds a gate in front of new entries. Stops, planned ends and extensions run without you. The dashboard stays read only. The records folder differs per system, and the companion prints it.

With a real robot, leave out `--virtual`. `--auto` offers automatic entries, still simulated, after you type a phrase. It is off at every start.

## Documents

| | |
| --- | --- |
| [docs/HARDWARE.md](docs/HARDWARE.md) | wiring, pins, voltages, power, shopping list |
| [docs/SETUP.md](docs/SETUP.md) | assembly, flashing, Linux setup, first build |
| [docs/PROTOCOL.md](docs/PROTOCOL.md) | the USB messages |
| [docs/LIVE_USE.md](docs/LIVE_USE.md) | how live use would work. Not enabled |
| [docs/CHECKS.md](docs/CHECKS.md) | checks that were run, and bench tests still needed |

Tests: `.venv/bin/pip install pytest`, then `bash wick/run_tests.sh`.

## Credits

Tux was drawn by Larry Ewing with The GIMP. The virtual robot uses the Terminus font under the SIL Open Font License 1.1 ([text](emulator/fonts/OFL.txt)). The robot uses CircuitPython and Adafruit's libraries (MIT).
