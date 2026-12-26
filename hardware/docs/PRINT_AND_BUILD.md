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
| Printer | FDM, 0.4 mm nozzle, bed of 220 x 220 mm. Largest piece: about 130 mm |
| Layers, walls, infill | 0.2 mm, 3 walls, 15 % |
| Shell | Matte PLA, or PETG if the robot stands in the sun |
| Metal look | Silk PLA: Shiftforge armour in gunmetal, dragon horns, claws and collar in bronze, belly and wing in gold, dial knobs in grey or gold |
| Stone look | Stone or marble PLA for the dragon's plinth |
| Leather look | Fuzzy skin 0.1 mm on the outside walls of Tux, if your slicer has it |
| Fine layers | 0.12 to 0.16 mm for the dragon's head and body and the cat's head |
| Diffusers | Natural or white translucent PETG or PLA. `cat_tail` at 100 % infill |
| Orientation | The STL files already lie as they should be printed |
| Support | Tree support from the bed, 40 degrees, only where [PARTS.md](PARTS.md) says yes |
| Colours | Each colour is its own piece, so a single colour printer is enough. The smallest ones (claws, whiskers, pupils, glints) can be painted instead |

Swappable accents: Shiftforge nose panels and plates, Nightveil sash, Raster feet, cat hip patch, drake wing membrane.

## Ready plates

`hardware/cad/plates.py` arranges the pieces of each robot on plates, one filament per plate, writes them as 3MF and slices each one. Near colours share a roll: 19 rolls cover all six robots. Four plates use 0.16 mm layers and two are solid, as listed in the script.

| Robot | Plates | Hours | Grams |
| --- | ---: | ---: | ---: |
| Raster | 7 | 13.3 | 147 |
| Keycap Cat | 10 | 21.8 | 236 |
| Tux Terminal | 9 | 22.3 | 281 |
| Vault Drake | 11 | 23.6 | 234 |
| Nightveil | 9 | 31.9 | 364 |
| Shiftforge | 7 | 36.5 | 378 |

Slicer estimates from 2026-12-24, Raster and Shiftforge from 2026-12-26, at 60 mm/s, with tree support and a 3 mm brim. Nothing has been printed.

## Shell shopping list

| Item | Quantity per robot | Used for |
| --- | ---: | --- |
| M3 x 8 screw for plastic, pan head | 9 to 13, see [PARTS.md](PARTS.md) | Covers, body, carrier. Shiftforge takes 12 mm for the two hip screws and the four shoulder screws, Raster 10 mm for its four rear screws, Drake 10 mm for the two body screws |
| M2.5 x 5 screw for plastic | 4, Raster only | Black glass in the case |
| M2.5 x 6 screw for plastic | 4 | Controller on its carrier |
| M2.5 x 8 screw for plastic | 2 | Display clamp in the shell |
| M2 x 5 machine screw | 2 | Clamp on the display's brass posts. Longer ones can touch the board |
| Stick-on rubber foot, 8 mm wide, 3 mm high | 4 | Base |
| Coins, steel washers or strip weights | see [PARTS.md](PARTS.md) | Weight in Raster |
| CA glue, small cable ties | a little | Accents, plugs on the carrier |

Tools: PH1 screwdriver with a 100 mm shaft, small screwdriver for M2, 10 mm spanner for the dial nut (check yours), tweezers.

## Steps for every robot

1. Glue the accents and diffusers that sit in the outer shell.
2. Lay the display into its ribs from behind, picture side out, flex tail on the owner's left. Fix `shared_display_clamp` with two M2 screws, then two M2.5 x 8 screws into the posts. The open side of the clamp belongs to the display plug.
3. Push the dial board through its hole, tighten the nut gently and push the knob on. It needs about 1 mm of travel.
4. Click the Pause switch in from the front, then the key.
5. Put each light into its round pocket with the LED facing the diffuser. A drop of hot glue holds it. Order: 0 and 1 eyes, 2 and 3 signature light.
6. Screw the controller to the carrier, tie the two JST plugs to the carrier's slots, then fix the carrier from below with three M3 screws. The USB socket faces the rear opening.
7. Plug in display, dial, Pause and lights. Test before you close the cover.

**To move the electronics to another shell:** open the service cover, unplug the four leads, undo the clamp, the dial nut, the switch and the carrier. No soldering. The lights stay behind: their wires are soldered inside the shell and the eyes sit behind glued pieces. The robot runs without them.

## Steps for each shell

**Shiftforge.** Print the dark frame first, everything else hangs on it. Screw each axle to the chest from inside, slide the tyre on, then fix the shoulder with one screw from outside and push in the hub cap. Fill the chest from the back: display, dial, Pause, then the controller on the back cover with the USB socket pointing down. Two screws from below hold the chest on the frame. Glue the plates from the inside out: hips, thighs, calves, fenders, ankles, toes, then flanks and nose. Lights 0 and 1 go into the head, 2 and 3 into the shoulders from behind; their wires leave the chest through a small hole above each axle. The small waist light is only a coloured inlay. The pose is fixed.

**Nightveil.** Fill the slate first and screw it to the knee from inside the robe, two screws. Fix the dial in the sash housing. Screw the torso on from below through the robe. Lights 2 and 3 go through the chest behind the lit fold of the scarf. Eyes go into the mask from behind, then hood, mask, collar and scarf are glued. Service cover at the bottom.

**Tux Terminal.** Fill the terminal box, set it into the body and screw it on from below through the shelf. Lights 0 and 1 go into the head from the front and are covered by the white eyes. Glue pupils, glints, mouth and beak. Lights 2 and 3 lie in the floe and light it from inside. Screws from below open the robot: the floe is the service cover.

**Raster.** Glue the feet to the underbody. Press the amber window into its box from inside. The black glass carries the display, goes in through the open bottom and is fixed from behind with four M2.5 x 5 screws. Lights 0 and 1 go into the box behind the amber slot. Lights 2 and 3 have no pocket: tape them inside, facing the side vents. Close the rear shell with four screws. This is the service seam.

**Keycap Cat.** Fill the keyboard from below. Lights 2 and 3 sit in rings under the deck and shine up into the tail. Screw the body on from below, lead two wires up through the neck, put lights 0 and 1 into the head behind the face light, then glue the visor. Glue head, paws, hip and tail. The right paw must not touch the dial.

**Vault Drake.** Fill the plinth from below, lights 2 and 3 in the rings beside the dial. Screw the body on from below. Wires run up inside the back into the head. Drop each eye into its socket from inside the head, then its light. Glue chin, belly, horns, claws, tail spikes and the wing. Glue the crystal on the hub of the bronze collar and push both onto the dial. The claws must not touch the crystal when it turns.

**Nightveil desk figure.** The same body without electronics: closed slate with an emblem, closed back, a printed peg that holds the dial. Build it with `build.py --model nightveil_figure`, plates with `plates.py --model nightveil_figure`, pictures with `render_figure.py`. 16 pieces, 8 plates, about 31 hours and 360 g. Not printed yet.

## Main sizes

| What | mm |
| --- | --- |
| Shell wall, control panel, service cover | 2.4, 2.5, 2.5 |
| Gap around inlays, around covers | 0.20, 0.25 per side |
| M3 pilot and clearance hole, M2.5 pilot | 2.6 and 3.4, 2.1 |
| USB opening, free room behind it | 13.5 x 8, 35 straight plus the bend |
| Screen lean, from upright | Shiftforge 5, Nightveil 16, Tux 14, Raster 7, Cat and Drake 46 degrees |

[Cut views](img/sections.png) show walls, boards, plugs and the USB room at true proportions. Sources for the bought parts: [display drawing](https://www.waveshare.com/img/devkit/LCD/1.9inch-LCD-Module/1.9inch-LCD-Module-details-size.jpg) and [display STEP file](https://files.waveshare.com/upload/9/98/1.9inch_LCD_Module_3D.zip), [dial drawing](https://cdn-shop.adafruit.com/product-files/5880/P5880+-+EC11+drawing.pdf), [Pause switch drawing](https://cdn-shop.adafruit.com/product-files/5124/5124_Kailh-CPG151101S03_C404350.pdf), [controller board files](https://github.com/adafruit/Adafruit-Feather-RP2040-PCB).

The robots are bigger than the first 120 mm target. The real screen, dial and Pause key set the size, and the proportions of the original pictures need room around them. Sizes are in [PARTS.md](PARTS.md).

## What was checked, 2026-12-22

- All six assemblies built from source: 186 pieces, counted with the three shared parts in each robot.
- All 174 STL files, fit tests included, are closed and fit a 220 mm printer.
- 6,008 pairs of pieces, bought parts and the USB plug were tested for overlap. None overlaps by more than 1 cubic millimetre.
- The dial was turned through a full circle and pressed, and the Pause key pressed, in every robot model: nothing is hit, and no piece floats loose.
- PrusaSlicer sliced all 174 files without an error, with tree support where the parts list says so. Small or tall pieces need a brim.
- Tipping and sliding were calculated, not measured: [table](PARTS.md#pressing-a-control-without-holding-the-robot). Pause is safe on all six without a second hand. **The front dials of Shiftforge, Nightveil, Tux and Raster are not**: a thumb press can slide them, and can tip Shiftforge, Nightveil and Raster. Hold a finger behind them. Cat and Drake are pressed from above and stay put.
- Seen from the front at eye level, no dial covers the screen in the pictures of the models.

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

- **Start with Raster and Keycap Cat.** Raster has 14 pieces and the shortest print. Cat works from above, so it needs no second finger. Shiftforge has 71 pieces and about 36 hours of printing: sell it as a kit or at a higher price.
- One printer makes a Raster in about 13 hours and a Shiftforge in about 36, so plan one to two days per robot. For more than some dozens a month, order the parts from a print service or in SLS nylon, which needs no supports.
- Replace screws into plastic with brass heat inserts at the service cover, because buyers will open it more than once.
- One custom board can replace the controller, dial board, light discs and soldered wires. This saves the most assembly work.
- Glued small pieces such as horns, dummy keys and pupils can come loose. Say "14 and over, not a toy" and test it. Electronics approval such as FCC and CE needs a test lab.
- Selling needs the permission of the owner of this repository ([licence](../README.md#licence)). Name Larry Ewing and The GIMP with every Tux.
- No retail box insert has been drawn yet. All six fit an inner space of 170 x 125 x 180 mm, measured on the models. Glued spikes and horns need foam around them. A shared insert must still be designed and drop tested.
