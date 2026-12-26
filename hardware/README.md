# Wick robots: shells and print files

Six desk robots for the same electronics. Each one shows a trade, lets you approve it with the dial and stops new entries with the Pause key.

![All six at the same scale](docs/img/comparison.jpg)

**Status: designed and checked on the computer. Nothing has been printed yet.** All pictures are renders of the real print files.

Version 2 of the shapes: sculpted after the original concept pictures, with scales, cloth folds, armour plates and lit parts.

| Robot | Personality | For | Hardest part to print | One hand |
| --- | --- | --- | --- | --- |
| [Shiftforge](docs/img/shiftforge.jpg) | Loud pit crew chief | Racing and mech fans | 70 small armour plates to glue | Thumb on the wheel hub, fingers behind the back |
| [Nightveil](docs/img/nightveil.jpg) | Patient night watch | Stealth and RPG players | Robe and scarf on tree supports | Thumb on the sash dial, then up to the slate for Pause |
| [Tux Terminal](docs/img/tux_terminal.jpg) | Cheerful scientist | Linux users, tinkerers | Body, a tall hollow print | Thumb on the gold dial, fingers behind the flipper |
| [Raster](docs/img/raster.jpg) | Dry floor veteran of 1987 | Retro PC fans | Case, printed face down | Hand over the top, thumb on the coral wheel |
| [Keycap Cat](docs/img/keycap_cat.jpg) | Kind, sleepy coach | Beginners, cosy desks | Head, thin dome with ears | Turn and press the big keycap from above |
| [Vault Drake](docs/img/vault_drake.jpg) | Proud, grumpy hoarder | Fantasy and tabletop players | Body with scales and claws, on tree supports | Turn and press the bronze collar from above |

- [How to print and build](docs/PRINT_AND_BUILD.md): start here
- [Every part with grams, hours and cost](docs/PARTS.md)
- [Cut views with walls, boards and USB room](docs/img/sections.png)
- [Electronics, wiring and parts list](../wick/docs/HARDWARE.md)

## Load the robot program

The program is in [wick/firmware](../wick/firmware), open source under GPL-3.0. You need Python, this repository on your computer, a Feather RP2040 and a USB data cable.

1. Build the folder for the robot: `python wick/tools/build_firmware.py --mpy PATH/TO/mpy-cross`. [Where to get mpy-cross](../wick/docs/SETUP.md#1-put-the-robot-program-on-the-feather). The result is `wick/dist/CIRCUITPY_mpy`.
2. Only for a new or empty board: hold BOOT while you plug it in, and copy [CircuitPython 11.0.1](https://downloads.circuitpython.org/bin/adafruit_feather_rp2040/en_US/adafruit-circuitpython-adafruit_feather_rp2040-en_US-11.0.1.uf2) onto the drive `RPI-RP2`. For a robot that already runs, hold Pause while you plug it in.
3. The drive `CIRCUITPY` appears. Copy everything from `wick/dist/CIRCUITPY_mpy` onto it and replace what is there.
4. In `settings.toml` on that drive, set `WICK_MODEL` to `shiftforge`, `nightveil`, `tux`, `raster`, `keycap` or `drake`.
5. Eject the drive, unplug, plug in again.

The program has run in the virtual robot, not yet on a real board.

## Make the files yourself

```bash
cd hardware/cad
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python build.py                    # STL, GLB and STEP into out/, stops with an error if a check fails
.venv/bin/python build.py --draft --model raster    # coarse and fast, for a first look
.venv/bin/python motion.py                   # loose parts, turning dial, pressed keys
.venv/bin/python build.py --model raster     # one robot only
sudo apt install prusa-slicer && .venv/bin/python slice_estimate.py
.venv/bin/python plates.py                    # ready plates as 3MF, one colour each
.venv/bin/python stability.py && .venv/bin/python make_docs.py
.venv/bin/python sections.py --out out
.venv/bin/python render.py && .venv/bin/python render.py --lineup && .venv/bin/python sheets.py
```

Exports take about 4 minutes, slicing 5 minutes, all pictures about an hour on 4 cores. The tested setup is Python 3.13 on Linux with the versions in `requirements.txt`.

Bought parts, walls and gaps are numbers at the top of `cad/wickcad/common.py`. Change a gap there and every robot follows. Each shell is one file in `cad/wickcad/models/`, sculpted with the small kit in `cad/wickcad/sculpt.py`.

**File kinds.** Sculpted shells are meshes: STL to print, one GLB per robot with every part in place. The exact parts (carrier, display clamp, bought boards) are also in STEP files. A sculpted dragon has no useful STEP form, so there is none.

## Licence

Everything in this folder is under [CC BY-NC-SA 4.0](LICENSE): print and change it for yourself, share it with credit under the same licence. Nobody but the owner of this repository may sell the shells or robots made from them. The software outside this folder is open source under [GPL-3.0](../LICENSE).

## Tux

Tux was drawn by Larry Ewing (lewing@isc.tamu.edu) with The GIMP. Use and change of the image are allowed if he and The GIMP are named when someone asks ([terms as quoted on Wikipedia](https://en.wikipedia.org/wiki/Tux_(mascot))). This robot is a new 3D interpretation and keeps the credit. Shiftforge and the other four are original shapes.
