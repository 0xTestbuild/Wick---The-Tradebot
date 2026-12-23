# From parts to the first simulated fill

## Simplest first build

Build the electronics open on the desk first, without a shell. Plug in only the Feather, the display and the dial, and test them. Then add Pause and the lights. Print the small fit test pieces for the display window, the Pause cutout and the dial hole before any shell. They come with the shell files: see `hardware/docs/PRINT_AND_BUILD.md`, and `hardware/docs/PARTS.md` for plastic, hours and cost.

## 1. Put the robot program on the Feather

1. On the computer:

   ```bash
   .venv/bin/python wick/tools/build_firmware.py --mpy PATH/TO/mpy-cross
   ```

   Get [mpy-cross for CircuitPython 11.0.1](https://adafruit-circuit-python.s3.amazonaws.com/index.html?prefix=bin/mpy-cross/). On Linux: `curl -o mpy-cross https://adafruit-circuit-python.s3.amazonaws.com/bin/mpy-cross/linux-amd64/mpy-cross-linux-amd64-11.0.1.static && chmod +x mpy-cross`. The result is `wick/dist/CIRCUITPY_mpy`. The compiled files need less of the robot's memory than the readable ones in `CIRCUITPY`.
2. Download [CircuitPython 11.0.1 for the Feather RP2040](https://downloads.circuitpython.org/bin/adafruit_feather_rp2040/en_US/adafruit-circuitpython-adafruit_feather_rp2040-en_US-11.0.1.uf2).
3. Hold BOOT on the Feather while plugging it in. A drive `RPI-RP2` appears. Copy the `.uf2` file onto it.
4. A drive `CIRCUITPY` appears. Delete its `code.py` and copy everything from `wick/dist/CIRCUITPY_mpy` onto it.
5. In `settings.toml` on that drive, set `WICK_MODEL` to your shell. If the picture is upside down, set `WICK_ROTATION` to 90.
6. Eject the drive and replug.

From now on the drive stays hidden, and Wick appears as one serial port. For changes, **hold Pause while plugging in** and the drive returns. Before the Pause key is wired, connect D5 to GND instead.

## 2. Assemble

Unplug USB for every step.

1. Cut the display cable's loose ends to length and solder them to the Feather as in [HARDWARE.md](HARDWARE.md#wiring).
2. Solder one JST SM half to the Feather for Pause (D5, GND). Solder the other set for the lights: GND, D6 through the resistor, and USB through the diode, stripe towards the lights.
3. Chain the four lights: data out of one to data in of the next, + to +, - to -. The arrows on the discs show the direction.
4. Solder the matching plug halves to the Pause key and the first light.
5. Plug the dial board into the STEMMA QT socket.
6. With a multimeter, check that USB to GND and 3V3 to GND are not shorted.
7. Test on the desk (part 3), then fit everything into the shell.

To change shells, unplug the four leads: display, dial, Pause, lights. Nothing is soldered again.

## 3. Start

```bash
python3 -m venv .venv
.venv/bin/pip install -e wick/companion
.venv/bin/wick doctor
.venv/bin/wick
```

`wick` opens the app with real prices and pretend money. `wick run` uses only the robot and an invented market.

Windows: `py -m venv .venv`, then `.venv\Scripts\pip` and `.venv\Scripts\wick`. No driver should be needed on Windows 10 or later, macOS or Linux.

**Shortest way to the first simulated fill:** plug in, `wick run`, press the dial for the demo, hold Pause one second, press the dial, hold the dial.

Wick opens one serial port. It installs no keyboard, mouse, gamepad, hotkey or overlay, so game controls are not touched.

## Linux

```bash
sudo cp wick/companion/linux/70-wick.rules /etc/udev/rules.d/
sudo udevadm control --reload
.venv/bin/wick doctor --reconnect
```

Replug Wick after the second line. The rule lets the person at the computer open the port and tells ModemManager to leave it alone. The last command asks you to pull and replug the cable and says whether Wick came back.

## Controls

| Action | Effect |
| --- | --- |
| Turn | browse plans, holdings, cash, settings |
| Press | open the exact order, shown again with a fresh price after 60 seconds |
| Hold 1.2 s on an order | approve exactly that order |
| Pause | stop new entries at once. Stops and planned exits go on |
| Hold Pause 1 s while paused | resume |
| Settings | brightness, quiet lights, streaming mode |

Streaming mode hides all money and locks approvals. To leave it, press twice within five seconds.

## Acceptance test

```bash
bash wick/run_tests.sh
```

On each model it starts with $10.00, buys 1 ACME for $9.90 with a $0.10 fee, sells at $9.95 with a $0.10 fee, and requires "PRICE UP 0.5%", "YOU LOST $0.15" and $9.85 in the ledger. It repeats the purchase with extra presses and with the cable pulled after submission, and requires one order each time. ACME and its prices are invented.
