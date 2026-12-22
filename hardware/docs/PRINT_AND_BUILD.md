# Print and build a Wick robot

## Simplest first build: Raster

Raster has the fewest pieces, and its screen, dial and Pause key sit on one flat face.

1. **Build the electronics open on the desk** and see the first simulated fill there: [setup guide](../../wick/docs/SETUP.md). A fault is much easier to find without a shell.
2. **Print the fit test first**, a little over an hour: `fit_test_piece`, `fit_test_diffuser` (translucent) and `fit_test_display_frame`. Try the USB plug, one screw of each size, the Pause switch, the dial and the display. If something is tight, change its number in `cad/wickcad/common.py` and export again.
3. **Print the shared parts:** `shared_controller_carrier`, `shared_display_clamp`, `shared_pause_key`.
4. **Print Raster**, starting with `raster_underbody`. It proves the carrier and the USB opening before the long case print.
5. Assemble as below, plug in one USB cable and run `wick run`. Press the dial for the demo, hold Pause one second, press the dial, hold the dial. The screen shows the first simulated fill.

## Print settings

| Setting | Value |
| --- | --- |
| Printer | FDM, 0.4 mm nozzle, bed of 220 x 220 mm. Largest piece: 108 mm |
| Layers, walls, infill | 0.2 mm, 3 walls, 15 % |
| Shell | Matte PLA, or PETG if the robot stands in the sun |
| Diffusers | Natural or white translucent PETG or PLA. `cat_tail` at 100 % infill |
| Orientation | The STL files already lie as they should be printed |
| Support | Tree support from the bed, 40 degrees, only where [PARTS.md](PARTS.md) says yes |
| Colours | Each colour is its own piece, so a single colour printer is enough |

Swappable accents: Shiftforge nose panels, Nightveil sash and scarf, Tux belly, Raster feet, cat hip patch, drake wing membranes. The drake's crystal lifts out by hand.

## Shell shopping list

| Item | Quantity per robot | Used for |
| --- | ---: | --- |
| M3 x 8 screw for plastic, pan head | 9 to 24, see [PARTS.md](PARTS.md) | Covers, body, carrier |
| M2.5 x 6 screw for plastic | 4 | Controller on its carrier |
| M2.5 x 8 screw for plastic | 2 | Display clamp in the shell |
| M2 x 5 machine screw | 3 | Clamp on the display's brass posts. Longer ones can touch the board |
| Stick-on rubber foot, 8 mm wide, 3 mm high | 4 | Base |
| Coins, steel washers or strip weights | see [PARTS.md](PARTS.md) | Weight in three robots |
| CA glue, small cable ties | a little | Accents, plugs on the carrier |

Tools: PH1 screwdriver with a 100 mm shaft, small screwdriver for M2, 10 mm spanner for the dial nut (check yours), tweezers.

## Steps for every robot

1. Glue the accents and diffusers that sit in the outer shell.
2. Lay the display into its ribs from behind, picture side out, flex tail on the owner's left. Fix `shared_display_clamp` with three M2 screws, then two M2.5 x 8 screws into the posts. The open side of the clamp belongs to the display plug.
3. Push the dial board through its hole, tighten the nut gently and push the knob on. It needs about 1 mm of travel.
4. Click the Pause switch in from the front, then the key.
5. Put each light into its round pocket with the LED facing the diffuser. A drop of hot glue holds it. Order: 0 and 1 eyes, 2 and 3 signature light.
6. Screw the controller to the carrier, tie the two JST plugs to the carrier's slots, then fix the carrier from below with three M3 screws. The USB socket faces the rear opening.
7. Plug in display, dial, Pause and lights. Test before you close the cover.

**To move the electronics to another shell:** open the service cover, unplug the four leads, undo the clamp, the dial nut, the switch and the carrier. No soldering.

## Steps for each shell

**Shiftforge.** Screw the arms to the chest from inside, then the head from inside. Screw the spine and both legs to the pad from below. Set the chest on the knees, lead the cables down through the spine and close the back with four screws. Lights 0 and 1 sit behind the face, 2 and 3 behind the light bar of the pad. Glue the weights inside the pad, beside the controller. The pose is fixed; there is no folding version.

**Nightveil.** Fill the slate first and screw it to the knee from inside the robe, two screws. Fix the dial in the sash housing. Screw the torso on from below through the robe. Lights 2 and 3 go through the chest into the scarf slab. Hood and mask are glued last. Service cover at the bottom.

**Tux Terminal.** Fill the terminal box, set it in front of the body and screw both to the ice floe from below. Lights 0 and 1 go into the head from the front and are covered by the white eyes. Lights 2 and 3 lie in the floe with the LED facing down. Seven screws from below open the robot: the floe is the service cover.

**Raster.** Glue the feet into the underbody. Fill the case from the open rear. Lights 0 and 1 go into the box behind the amber slot. Lights 2 and 3 have no pocket: tape them inside, facing the side vents. Close the rear shell with four screws. This is the service seam.

**Keycap Cat.** Fill the keyboard from below. Lights 2 and 3 sit in rings under the deck and shine up into the tail. Screw the body on from below, lead two wires up through the neck, put lights 0 and 1 into the head before the visor goes on. Glue head, paws and tail. The right paw must not touch the dial.

**Vault Drake.** Fill the plinth from below, lights 2 and 3 in the rings beside the dial. Screw the body on from below. Wires run up inside the back into the head. In each eye: light, amber disc, then the green eyelid. Glue scales from the bottom up, then wings, tail and horns. Push the collar onto the dial and set the crystal in.

## Main sizes

| What | mm |
| --- | --- |
| Shell wall, control panel, service cover | 2.4, 2.5, 2.5 |
| Gap around inlays, around covers | 0.20, 0.25 per side |
| M3 pilot and clearance hole, M2.5 pilot | 2.6 and 3.4, 2.1 |
| USB opening, free room behind it | 13.5 x 8, 35 straight plus the bend |
| Screen lean, from upright | Shiftforge 10, Nightveil 26, Tux 18, Raster 8, Cat and Drake 35 degrees |

[Cut views](img/sections.png) show walls, boards, plugs and the USB room at true proportions. Sources for the bought parts: [display drawing](https://www.waveshare.com/img/devkit/LCD/1.9inch-LCD-Module/1.9inch-LCD-Module-details-size.jpg) and [display STEP file](https://files.waveshare.com/upload/9/98/1.9inch_LCD_Module_3D.zip), [dial drawing](https://cdn-shop.adafruit.com/product-files/5880/P5880+-+EC11+drawing.pdf), [Pause switch drawing](https://cdn-shop.adafruit.com/product-files/5124/5124_Kailh-CPG151101S03_C404350.pdf), [controller board files](https://github.com/adafruit/Adafruit-Feather-RP2040-PCB).

Two robots differ from the first targets. Tux is 112 mm deep instead of 100, because the terminal needs its depth in front of the body. Shiftforge, Nightveil, Tux, Cat and Drake are 122 to 136 mm tall instead of 120, because the screen, dial and Pause key set the size.

## What was checked, 2026-12-22

- All six assemblies built from source: 121 pieces, counted with the shared parts in each robot.
- All 110 STL files are closed, are one body each and fit a 220 mm printer.
- 2,768 pairs of pieces, bought parts and the USB plug were tested for overlap. None overlaps by more than 1 cubic millimetre.
- PrusaSlicer sliced all 110 files without an error. It printed a stability warning for many small or tall pieces when supports are off. Use a brim for those.
- Tipping and sliding were calculated, not measured: [table](PARTS.md#pressing-a-control-without-holding-the-robot). Pause is safe on all six without a second hand. **The front dials of Shiftforge, Nightveil, Tux and Raster are not**: a thumb press can slide them, and can tip Shiftforge and Raster. Hold a finger behind them. Cat and Drake are pressed from above and stay put.
- Seen exactly level from the front, the dial of Shiftforge and Tux covers part of the lowest screen line. From a normal seat, looking down, the line is free.

## Still to be measured or tested

1. Every print and every fit. The gaps are normal starting values, not proven ones.
2. The dial's press force. The maker's drawing gives none; 4 N is an assumption.
3. Whether your dial has the D shaft. One of the maker's drawings shows a knurled one.
4. The keycap's grip on the switch stem and the knob's grip on the shaft.
5. Height of the display with its cable plugged in, and the bend room of all cables. Lengths of the QT and JST plugs.
6. Brightness and evenness of each diffuser, and light leaks between pockets.
7. Heat inside after an hour at full brightness.
8. Friction of the rubber feet on your desk or mouse mat.

## If you want to sell them

- **Start with Raster and Keycap Cat.** Raster has 10 pieces and the shortest print. Cat works from above, so it needs no second finger. Shiftforge has 31 pieces and about 21 hours of printing: sell it as a kit or at a higher price.
- One printer makes about one robot per day. For more than some dozens a month, order the parts from a print service or in SLS nylon, which needs no supports.
- Replace screws into plastic with brass heat inserts at the service cover, because buyers will open it more than once.
- One custom board can replace the controller, dial board, light discs and soldered wires. This saves the most assembly work.
- Glued small pieces such as horns, dummy keys and pupils can come loose. Say "14 and over, not a toy" and test it. Electronics approval such as FCC and CE needs a test lab.
- Selling needs the permission of the owner of this repository ([licence](../README.md#licence)). Name Larry Ewing and The GIMP with every Tux.
- No retail box insert has been drawn yet. All six fit an inner space of 125 x 125 x 150 mm, measured on the models. A shared insert must still be designed and drop tested.
