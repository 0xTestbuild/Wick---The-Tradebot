# Electronics

The same set fits all six robots. Prices and stock were read in the shops on 2026-12-22, without shipping and tax.

## Shopping list

| Part | Exact variant | Qty | Price |
| --- | --- | ---: | ---: |
| Controller with USB C | [Adafruit Feather RP2040, 4884](https://www.adafruit.com/product/4884) | 1 | $11.95 |
| Display, 320 x 170, cable included | [Waveshare 1.9inch LCD Module, ST7789V2](https://www.waveshare.com/1.9inch-lcd-module.htm) | 1 | $11.99 |
| Dial with push | [Adafruit I2C QT Rotary Encoder with encoder, 5880](https://www.adafruit.com/product/5880) | 1 | $7.95 |
| Dial cable, 300 mm | [STEMMA QT cable, 5384](https://www.adafruit.com/product/5384) | 1 | $1.25 |
| Pause key | [Kailh linear black switch, CPG151101S03, 5124](https://www.adafruit.com/product/5124) | 1 | $0.95 |
| Lights | [Flora RGB NeoPixel v3, pack of 4, 1260](https://www.adafruit.com/product/1260). 74 left on that day | 1 | $6.50 |
| Plugs for Pause and lights | [3 pin JST SM set, 1663](https://www.adafruit.com/product/1663) | 2 | $3.00 |
| Diode | [1N4001, pack of 10, 755](https://www.adafruit.com/product/755) | 1 | $1.50 |
| Wire, 26 AWG, 2 m each | black [1881](https://www.adafruit.com/product/1881), white [1882](https://www.adafruit.com/product/1882), orange [1883](https://www.adafruit.com/product/1883) | 3 | $2.85 |
| Resistor | 330 ohm, 1/4 W, any brand (price estimated) | 1 | $0.10 |
| **Sum** | | | **$48.04** |
| Cable, if you have none | [USB A to C, data, 2 m, 6324](https://www.adafruit.com/product/6324) | 1 | $2.95 |

That leaves about $9 of the $60 target for filament and screws when the cable is included, or $12 without it. Filament, screws and shell extras are listed with each shell. Tools: soldering iron, wire cutter, small screwdriver.

## Wiring

![Wiring](img/wiring.svg)

| Feather pin | Goes to | Level |
| --- | --- | --- |
| 3V3 | display VCC | 3.3 V |
| GND | display, Pause, lights. The Feather has one GND hole on its long sides, so join the three black wires to one short wire | 0 V |
| SCK, MOSI | display CLK, DIN | 3.3 V |
| D9, D10, D11 | display CS, DC, RST | 3.3 V |
| D12 | display BL (brightness, 1 kHz) | 3.3 V |
| D5 | Pause key, other side to GND | 3.3 V, internal pull up |
| D6 | 330 ohm, then data of the first light | 3.3 V |
| USB | 1N4001, then + of the lights | 5 V, about 4.3 V after the diode |
| STEMMA QT socket | dial board, I2C address 0x36 | 3.3 V |

- The diode is there for the lights' data input. It needs 0.7 times its supply: 3.5 V at 5 V, but about 3.0 V at 4.3 V, which 3.3 V data reaches.
- The Pause plug and the light plug have the same shape. With GND on pin 1, signal on pin 2 and light power on pin 3 of the light plug only, swapping them connects no supply to a signal.
- Cover the Feather's battery socket. It is not used.
- Light order: 0 and 1 are the eyes, 2 and 3 the signature detail. In Raster, 0 and 1 sit behind the amber slot and 2 and 3 are taped inside the case, facing the side vents. In Shiftforge, 2 and 3 are the shoulder lamps. In Tux, 2 and 3 shine down into the ice floe. A fifth light sits on the dial board.

## Power

One USB cable carries power and data. The planning limit is 500 mA, the most a USB 2 port must supply.

| Load | Allowed for | Basis |
| --- | ---: | --- |
| All five lights together | 120 mA | limit calculated in `wick_lights.py`, 18.5 mA per colour from the maker |
| Controller | 100 mA | allowance, not measured |
| Display with backlight | 100 mA | allowance. The maker gives no figure |
| Dial board | 10 mA | allowance |
| **Peak** | **330 mA** | |

All lights white at full value would need 5 x 55.5 = 278 mA and bring the total to about 488 mA. The robot therefore dims all lights together whenever their sum would pass 120 mA. The owner's setting goes from 1 to 10. Quiet mode is dimmer still and does not blink or pulse in a state. Every warning also stands on the screen in words.

**Startup:** the lights are cleared and the backlight stays off until the computer has configured the USB device. Before that a device may take 100 mA.

**Two open points before selling it.** The standard CircuitPython build tells the computer that it needs 100 mA ([source, line 99](https://github.com/adafruit/circuitpython/blob/11.0.1/supervisor/shared/usb/usb_desc.c#L99)), less than the peak above. Most ports still supply 500 mA, but a product needs a build that declares the real figure and has its own USB identity. The capacitors on the boards may also draw more at plug in than the 10 uF that USB allows. Both need a measurement.

## Size and layout

![Screens](img/screens-actual-size.svg)

[This sheet](img/screens-actual-size.svg) prints at true size at 100%. The picture area is 42.72 x 22.70 mm. By calculation, small text has capitals about 2.4 mm high. Dial and Pause positions differ per shell and come with the shell drawings in `hardware/`.

| Critical dimension | mm | Source |
| --- | --- | --- |
| Display board, picture area | 51.2 x 27.3, 42.72 x 22.70 | [Waveshare drawing](https://www.waveshare.com/img/devkit/LCD/1.9inch-LCD-Module/1.9inch-LCD-Module-details-size.jpg) |
| Feather board | 50.8 x 22.86 | [Adafruit board files](https://github.com/adafruit/Adafruit-Feather-RP2040-PCB) |
| Dial board | 25.4 x 25.4 | [Adafruit board files](https://github.com/adafruit/Adafruit-I2C-QT-Rotary-Encoder-PCB) |
| Dial bushing, shaft | M7 x 0.75, 6.0 D shaft | [encoder drawing](https://cdn-shop.adafruit.com/product-files/5880/P5880+-+EC11+drawing.pdf) |
| Pause cutout, panel at the clips | 14.00 +/- 0.05, 1.5 | [Kailh drawing](https://cdn-shop.adafruit.com/product-files/5124/5124_Kailh-CPG151101S03_C404350.pdf) |
| Light disc | 12.7 across | [Adafruit board files](https://github.com/adafruit/Adafruit-Flora-Smart-NeoPixel) |

One of the two encoder drawings shows a knurled shaft, the shop says D shaft. Measure it before printing the knob.
