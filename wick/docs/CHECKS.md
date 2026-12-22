# What was checked

2026-12-22, Linux, Python 3.13, commit of this file. **No electronics exist yet.** "Virtual robot" means the unchanged robot program running on a computer with simulated parts.

| Check | Result | How |
| --- | --- | --- |
| $10.00 trade on all six models: "PRICE UP 0.5%", "YOU LOST $0.15", ledger $9.85 | PASSED | virtual robot |
| Extra presses and holds after an approval | PASSED, one order | virtual robot |
| Cable pulled after submission, fill arrives meanwhile, reconnect | PASSED, one order, entries stay paused | virtual robot |
| Pending, partial, filled, rejected and stale screens differ in words | PASSED, also looked at | virtual robot |
| Streaming mode shows no money and accepts no approval | PASSED | virtual robot |
| Dial cable pulled | PASSED, pauses and says so | virtual robot |
| Lost reply, lost request, restart, price change, expired or altered preview | PASSED, never a second order | companion with simulated broker |
| Protective stop works while paused and without a robot | PASSED | companion with simulated broker |
| Horizon Lab with every entry approved gives the same trades as Horizon Lab alone | PASSED, two replay months of invented prices | adapter |
| Horizon Lab records after use with Wick | PASSED, its audit finds no problem | adapter |
| Serial driver, and silence before a valid hello | PASSED | Linux pseudo terminal |
| Lights stay under 120 mA in every state, model and level | PASSED | calculation |
| Robot program compiles for CircuitPython 11.0.1 | PASSED | mpy-cross 11.0.1 |
| Horizon Lab's own tests, with the study fingerprint | PASSED | `bash run_tests.sh` |

## Not checked

- Windows and macOS: UNVERIFIED. The code uses only what Python and pyserial offer on all three.
- The Linux rule file and `doctor --reconnect` with a real cable: UNVERIFIED.
- Any broker: UNVERIFIED. No broker was contacted. There is no broker adapter for Wick.
- Extensions with their reason on the holding card: checked with the simulator's scripted example. Horizon Lab's own extension did not occur in the replayed months.

## Bench tests before relying on a robot

1. The program starts and has memory to spare on a real Feather RP2040.
2. Picture position, rotation and colours of the display.
3. Dial direction, clicks per step, and press travel with the knob on.
4. Current at 5 V: idle, all lights at level 10, and brightness 10. Must stay under 330 mA.
5. Inrush at plug in, compared with the 10 uF that USB allows.
6. Light data at about 4.3 V supply, with the final cable lengths.
7. Temperature in a closed shell after two hours at full brightness.
8. 100 times unplugging and replugging on each operating system, and sleep and wake.
9. Reading the screen from 60 cm, also by a person with a red and green weakness.
10. All dimensions marked as assumptions in the shell files.
