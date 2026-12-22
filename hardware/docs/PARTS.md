# Printed parts, time and cost

This file is written by `hardware/cad/make_docs.py`. Grams and hours come from PrusaSlicer 2.7.2: 0.4 mm nozzle, 0.2 mm layers, 3 walls, 15 % infill, PLA, walls at 60 mm/s. They are estimates of the slicer, not of a finished print.

Cost: filament at $20 per kg plus 5 % waste, M3 screws at $0.06, $1.50 for small screws, feet and glue. These three are planning figures, not shop prices. Electronics are $48.04, read in the shops on 2026-12-22 by the electronics work.

| Robot | Size with feet (mm) | Printed pieces | Filament | Print time | Shell and screws | Complete, no USB cable |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [Shiftforge](#shiftforge) | 108 x 95 x 136 | 31 | 248 g | 21 h 33 | $8.15 | **$56.19** |
| [Nightveil](#nightveil) | 104 x 98 x 129 | 14 | 215 g | 18 h 47 | $6.68 | **$54.72** |
| [Tux Terminal](#tux-terminal) | 110 x 112 x 133 | 17 | 181 g | 14 h 21 | $5.91 | **$53.95** |
| [Raster](#raster) | 84 x 104 x 98 | 10 | 135 g | 12 h 13 | $5.00 | **$53.04** |
| [Keycap Cat](#keycap-cat) | 104 x 92 x 122 | 21 | 163 g | 13 h 55 | $5.46 | **$53.50** |
| [Vault Drake](#vault-drake) | 104 x 95 x 128 | 28 | 179 g | 15 h 18 | $5.81 | **$53.85** |

The depth includes the dial. The files of the three shared parts are the same for every robot; Vault Drake has its own Pause rune.

## Fit test, print this first

| File | Size as printed (mm) | Checks | Grams | Time |
| --- | --- | --- | ---: | ---: |
| `fit_test_piece` | 84 x 30 x 21 | USB opening, M3 and M2.5 screw holes, Pause cutout, dial hole, light pocket, diffuser recess | 7.8 | 0 h 47 |
| `fit_test_diffuser` | 18 x 10 x 2 | Push fit of a translucent insert | 0.4 | 0 h 02 |
| `fit_test_display_frame` | 62 x 42 x 8 | Real display window with ribs and clamp posts | 4.8 | 0 h 26 |

## Shiftforge

M3 x 8 screws: 24. Inside weight: 150 g of coins or steel washers.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `shiftforge_pad` | 104 x 95 x 20 | PLA or PETG, matte | yes | 43.0 | 3 h 01 | Print upside down, the top face on the plate. |
| `shiftforge_service_cover` | 98 x 90 x 2 | PLA or PETG, matte | no | 21.4 | 1 h 38 | Print flat. Glue 12 to 16 coins to its inside front as weight. |
| `shiftforge_underglow` | 8 x 34 x 4 | translucent PETG or PLA | no | 0.8 | 0 h 04 | Status light bar. |
| `shiftforge_chest` | 74 x 75 x 22 | PLA or PETG, matte | yes | 26.8 | 2 h 14 | Print face down. |
| `shiftforge_nose_left` | 75 x 37 x 2 | PLA or PETG, matte | no | 2.0 | 0 h 10 | Print flat. The swappable accent panel. |
| `shiftforge_nose_right` | 71 x 49 x 2 | PLA or PETG, matte | no | 2.6 | 0 h 13 | Print flat. The swappable accent panel. |
| `shiftforge_back_spine` | 85 x 70 x 52 | PLA or PETG, matte | yes | 52.1 | 4 h 42 | Four M3 screws from behind open the chest. |
| `shiftforge_leg_left` | 37 x 46 x 48 | PLA or PETG, matte | yes | 13.4 | 1 h 11 | Print standing on the boot sole. |
| `shiftforge_toe_cap_left` | 34 x 15 x 13 | PLA or PETG, matte | no | 2.5 | 0 h 11 | Print on the sole. |
| `shiftforge_fender_left` | 29 x 40 x 10 | PLA or PETG, matte | no | 3.9 | 0 h 18 | Print with the inside on the plate. |
| `shiftforge_arm_left` | 65 x 40 x 17 | PLA or PETG, matte | yes | 10.0 | 0 h 56 | Print with the flat inside on the plate. |
| `shiftforge_tyre_left` | 28 x 28 x 13 | PLA or PETG, matte | no | 4.5 | 0 h 28 | Print flat. Slides on the hub, glue it. |
| `shiftforge_forearm_plate_left` | 15 x 23 x 5 | PLA or PETG, matte | no | 0.8 | 0 h 04 | Print flat. |
| `shiftforge_shoulder_plate_left` | 14 x 18 x 17 | PLA or PETG, matte | no | 1.6 | 0 h 13 | Print on its flat inner side. |
| `shiftforge_leg_right` | 37 x 46 x 48 | PLA or PETG, matte | yes | 13.3 | 1 h 10 | Print standing on the boot sole. |
| `shiftforge_toe_cap_right` | 34 x 15 x 13 | PLA or PETG, matte | no | 2.5 | 0 h 11 | Print on the sole. |
| `shiftforge_fender_right` | 29 x 40 x 10 | PLA or PETG, matte | no | 3.9 | 0 h 18 | Print with the inside on the plate. |
| `shiftforge_arm_right` | 65 x 40 x 17 | PLA or PETG, matte | yes | 10.0 | 0 h 56 | Print with the flat inside on the plate. |
| `shiftforge_tyre_right` | 28 x 28 x 13 | PLA or PETG, matte | no | 4.5 | 0 h 28 | Print flat. Slides on the hub, glue it. |
| `shiftforge_forearm_plate_right` | 15 x 23 x 5 | PLA or PETG, matte | no | 0.8 | 0 h 04 | Print flat. |
| `shiftforge_shoulder_plate_right` | 14 x 18 x 17 | PLA or PETG, matte | no | 1.6 | 0 h 13 | Print on its flat inner side. |
| `shiftforge_head` | 36 x 31 x 26 | PLA or PETG, matte | yes | 10.0 | 0 h 54 | Print standing on the neck. |
| `shiftforge_face` | 10 x 28 x 7 | PLA or PETG, matte | no | 1.7 | 0 h 12 | Print with the back on the plate. |
| `shiftforge_eye_bar` | 7 x 26 x 7 | translucent PETG or PLA | no | 0.6 | 0 h 05 | Eye diffuser for two LEDs. |
| `shiftforge_ear_left` | 24 x 16 x 6 | PLA or PETG, matte | no | 0.6 | 0 h 04 | Print flat, glue to the helmet. |
| `shiftforge_ear_right` | 24 x 16 x 6 | PLA or PETG, matte | no | 0.6 | 0 h 04 | Print flat, glue to the helmet. |
| `shiftforge_wheel_rim` | 22 x 22 x 3 | PLA or PETG, matte | no | 0.5 | 0 h 02 | Print flat, press onto the wheel. |
| `shared_display_clamp` | 34 x 57 x 3 | PLA or PETG, matte | no | 2.2 | 0 h 12 | Print flat. Holds the display with three M2 screws. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 20 x 20 x 8 | PLA or PETG, matte | no | 1.3 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `shiftforge_dial_knob` | 21 x 21 x 15 | PLA or PETG, matte | no | 3.1 | 0 h 18 | Print bore down, face up. |

## Nightveil

M3 x 8 screws: 11. Inside weight: 100 g of coins or steel washers.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `nightveil_slate` | 75 x 69 x 19 | PLA or PETG, matte | yes | 18.5 | 1 h 23 | Print face down. |
| `nightveil_robe` | 103 x 97 x 71 | PLA or PETG, matte | yes | 70.0 | 5 h 33 | Print standing. The longest print of the set. |
| `nightveil_service_cover` | 98 x 82 x 2 | PLA or PETG, matte | no | 17.9 | 1 h 22 | Print flat. Glue 10 coins to its front half as weight. |
| `nightveil_torso` | 104 x 54 x 56 | PLA or PETG, matte | yes | 41.4 | 3 h 33 | Print standing on the waist. |
| `nightveil_hood` | 50 x 52 x 43 | PLA or PETG, matte | yes | 22.5 | 1 h 47 | Print standing. |
| `nightveil_mask` | 31 x 35 x 22 | PLA or PETG, matte | yes | 7.2 | 0 h 43 | Print with the back on the plate. |
| `nightveil_eyes` | 8 x 26 x 10 | translucent PETG or PLA | no | 0.5 | 0 h 05 | Eye diffuser, goes in from behind. |
| `nightveil_scarf` | 67 x 60 x 54 | PLA or PETG, matte | yes | 22.0 | 2 h 38 | Accent panel. Print standing. |
| `nightveil_scarf_light` | 28 x 12 x 4 | translucent PETG or PLA | no | 0.5 | 0 h 03 | Lit fold, press in from the front. |
| `nightveil_sash` | 47 x 35 x 2 | PLA or PETG, matte | no | 1.5 | 0 h 08 | Print flat. Swappable accent panel. |
| `shared_display_clamp` | 33 x 61 x 3 | PLA or PETG, matte | no | 2.2 | 0 h 12 | Print flat. Holds the display with three M2 screws. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 24 x 24 x 8 | PLA or PETG, matte | no | 1.3 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `nightveil_dial_knob` | 22 x 22 x 15 | PLA or PETG, matte | yes | 4.7 | 0 h 31 | Print bore down, face up. |

## Tux Terminal

M3 x 8 screws: 10.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `tux_terminal_box` | 82 x 80 x 35 | PLA or PETG, matte | yes | 21.1 | 1 h 39 | Print face down. |
| `tux_body` | 83 x 73 x 122 | PLA or PETG, matte | yes | 77.3 | 5 h 11 | Print standing, open side down. |
| `tux_belly` | 51 x 17 x 25 | PLA or PETG, matte | yes, brim | 2.8 | 0 h 19 | Print standing on its lower edge. |
| `tux_eye_left` | 20 x 14 x 6 | translucent white PETG or PLA | no | 0.7 | 0 h 04 | Diffuser, covers the eye LED. |
| `tux_pupil_left` | 9 x 6 x 2 | PLA or PETG, matte | no | 0.1 | 0 h 01 | Print flat, glue into the eye. |
| `tux_eye_right` | 20 x 14 x 6 | translucent white PETG or PLA | no | 0.7 | 0 h 04 | Diffuser, covers the eye LED. |
| `tux_pupil_right` | 9 x 6 x 2 | PLA or PETG, matte | no | 0.1 | 0 h 01 | Print flat, glue into the eye. |
| `tux_beak` | 13 x 29 x 21 | PLA or PETG, matte | yes | 3.0 | 0 h 20 | Print with the back on the plate. The pin centres it. |
| `tux_flipper_left` | 16 x 31 x 45 | PLA or PETG, matte | no | 5.3 | 0 h 33 | Glue to the side of the body. |
| `tux_flipper_right` | 16 x 31 x 45 | PLA or PETG, matte | no | 5.3 | 0 h 33 | Glue to the side of the body. |
| `tux_foot_left` | 23 x 52 x 16 | PLA or PETG, matte | no | 5.3 | 0 h 26 | Print flat on the sole. |
| `tux_foot_right` | 23 x 52 x 16 | PLA or PETG, matte | no | 5.3 | 0 h 26 | Print flat on the sole. |
| `tux_ice_floe` | 110 x 108 x 8 | translucent PETG or PLA | yes | 41.1 | 3 h 15 | Print flat. Service cover: seven screws from below open the robot. |
| `shared_display_clamp` | 34 x 59 x 3 | PLA or PETG, matte | no | 2.2 | 0 h 12 | Print flat. Holds the display with three M2 screws. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 22 x 22 x 8 | PLA or PETG, matte | no | 1.3 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `tux_dial_knob` | 21 x 21 x 15 | PLA or PETG, matte | yes | 4.5 | 0 h 29 | Print bore down, face up. |

## Raster

M3 x 8 screws: 11. Inside weight: 60 g of steel strip weights.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `raster_case` | 79 x 91 x 80 | PLA or PETG, matte | yes | 60.9 | 5 h 43 | Print face down. The rim is the first layer, so it takes the texture of the plate. |
| `raster_rear_shell` | 60 x 68 x 12 | PLA or PETG, matte | yes | 20.3 | 1 h 41 | Print with the outside on the plate. Four M3 x 10 screws: this is the service seam. |
| `raster_underbody` | 79 x 86 x 17 | PLA or PETG, matte | yes | 27.6 | 2 h 16 | Print floor down. Holds the controller and the USB opening. |
| `raster_foot_left` | 17 x 70 x 11 | PLA or PETG, matte | no | 6.2 | 0 h 30 | Print flat, glue the two pins into the underbody. |
| `raster_foot_right` | 17 x 70 x 11 | PLA or PETG, matte | no | 6.2 | 0 h 30 | Print flat, glue the two pins into the underbody. |
| `raster_slot_diffuser` | 12 x 24 x 3 | translucent PETG or PLA | no | 0.6 | 0 h 03 | Swap the colour to change the drive light. |
| `shared_display_clamp` | 34 x 56 x 3 | PLA or PETG, matte | no | 2.2 | 0 h 12 | Print flat. Holds the display with three M2 screws. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 20 x 20 x 8 | PLA or PETG, matte | no | 1.3 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `raster_dial_knob` | 21 x 21 x 15 | PLA or PETG, matte | yes | 4.6 | 0 h 31 | Print bore down, face up. |

## Keycap Cat

M3 x 8 screws: 9.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `cat_keyboard_base` | 104 x 92 x 39 | PLA or PETG, matte | yes | 63.2 | 4 h 47 | Print standing. The slope and the window print without support. |
| `cat_service_cover` | 98 x 87 x 2 | PLA or PETG, matte | no | 21.0 | 1 h 36 | Print flat. |
| `cat_dummy_key_mint` | 16 x 13 x 8 | PLA or PETG, matte | no | 1.0 | 0 h 06 | Print flat, glue into its pocket. |
| `cat_dummy_key_pink` | 16 x 13 x 8 | PLA or PETG, matte | no | 1.0 | 0 h 06 | Print flat, glue into its pocket. |
| `cat_dummy_key_lavender` | 16 x 13 x 8 | PLA or PETG, matte | no | 1.0 | 0 h 06 | Print flat, glue into its pocket. |
| `cat_body` | 75 x 41 x 37 | PLA or PETG, matte | yes | 20.0 | 1 h 43 | Print standing, open side down. The inside is a dome. |
| `cat_hip_patch` | 22 x 10 x 22 | PLA or PETG, matte | no, brim | 1.1 | 0 h 14 | Accent panel, print standing on its flat lower edge. |
| `cat_head_top` | 57 x 43 x 46 | PLA or PETG, matte | yes | 20.9 | 1 h 56 | Print standing on the seam, ears up. |
| `cat_head_bottom` | 51 x 38 x 11 | PLA or PETG, matte | yes | 4.3 | 0 h 23 | Print upside down on the seam. |
| `cat_visor` | 42 x 10 x 19 | PLA or PETG, matte | yes, brim | 2.0 | 0 h 19 | Print standing on its flat lower edge. |
| `cat_eye_left` | 6 x 12 x 6 | translucent PETG or PLA | no | 0.1 | 0 h 02 | Press in from the front. |
| `cat_eye_right` | 6 x 12 x 6 | translucent PETG or PLA | no | 0.1 | 0 h 02 | Press in from the front. |
| `cat_inner_ear_left` | 18 x 12 x 4 | PLA or PETG, matte | no | 0.4 | 0 h 02 | Print flat, glue in. |
| `cat_inner_ear_right` | 18 x 12 x 4 | PLA or PETG, matte | no | 0.4 | 0 h 02 | Print flat, glue in. |
| `cat_paw_right` | 34 x 21 x 18 | PLA or PETG, matte | no | 3.5 | 0 h 15 | Print flat side down. Rests just behind the dial and never touches it. |
| `cat_paw_left` | 20 x 25 x 15 | PLA or PETG, matte | no | 2.4 | 0 h 12 | Print flat side down. |
| `cat_tail` | 34 x 52 x 10 | translucent PETG or PLA, 100 % infill | no | 5.2 | 0 h 20 | Print flat side down. Light pipe for the two status LEDs. |
| `shared_display_clamp` | 39 x 61 x 3 | PLA or PETG, matte | no | 2.2 | 0 h 12 | Print flat. Holds the display with three M2 screws. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 24 x 24 x 8 | PLA or PETG, matte | no | 1.3 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `cat_dial_knob` | 27 x 27 x 16 | PLA or PETG, matte | yes | 6.5 | 0 h 39 | Print bore down, face up. |

## Vault Drake

M3 x 8 screws: 9.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `drake_plinth` | 104 x 92 x 39 | PLA or PETG, matte | yes | 60.8 | 4 h 31 | Print standing. The slope and the window print without support. |
| `drake_service_cover` | 98 x 87 x 2 | PLA or PETG, matte | no | 20.8 | 1 h 35 | Print flat. |
| `drake_body` | 82 x 43 x 52 | PLA or PETG, matte | yes | 29.4 | 2 h 53 | Print standing. The wire channel in the back is vertical. |
| `drake_head` | 58 x 46 x 30 | PLA or PETG, matte | yes | 13.2 | 1 h 13 | Print standing, 0.12 mm layers look best here. |
| `drake_horn_left` | 15 x 20 x 17 | PLA or PETG, matte | no, brim | 1.0 | 0 h 09 | Print standing on the root. |
| `drake_horn_right` | 15 x 20 x 17 | PLA or PETG, matte | no, brim | 1.0 | 0 h 09 | Print standing on the root. |
| `drake_belly_scale_1` | 8 x 27 x 4 | PLA or PETG, matte | no | 0.7 | 0 h 03 | Print flat, glue in from the bottom up. |
| `drake_belly_scale_2` | 8 x 24 x 4 | PLA or PETG, matte | no | 0.6 | 0 h 03 | Print flat, glue in from the bottom up. |
| `drake_belly_scale_3` | 8 x 21 x 4 | PLA or PETG, matte | no | 0.5 | 0 h 03 | Print flat, glue in from the bottom up. |
| `drake_belly_scale_4` | 8 x 17 x 4 | PLA or PETG, matte | no | 0.5 | 0 h 03 | Print flat, glue in from the bottom up. |
| `drake_eyelid_left` | 13 x 13 x 2 | PLA or PETG, matte | no | 0.2 | 0 h 02 | Print flat. Gives the eye its scowl. |
| `drake_eye_left` | 13 x 13 x 2 | translucent PETG or PLA | no | 0.4 | 0 h 02 | Draw the slit with a black marker. Sits between LED and eyelid. |
| `drake_eyelid_right` | 13 x 13 x 2 | PLA or PETG, matte | no | 0.2 | 0 h 02 | Print flat. Gives the eye its scowl. |
| `drake_eye_right` | 13 x 13 x 2 | translucent PETG or PLA | no | 0.4 | 0 h 02 | Draw the slit with a black marker. Sits between LED and eyelid. |
| `drake_wing_left` | 59 x 44 x 8 | PLA or PETG, matte | no | 6.3 | 0 h 29 | Print flat on the outside. A pin and glue hold it to the back. |
| `drake_membrane_left_1` | 10 x 14 x 2 | PLA or PETG, matte | no | 0.3 | 0 h 02 | Print flat, accent panel. |
| `drake_membrane_left_2` | 11 x 15 x 2 | PLA or PETG, matte | no | 0.3 | 0 h 02 | Print flat, accent panel. |
| `drake_membrane_left_3` | 14 x 14 x 2 | PLA or PETG, matte | no | 0.2 | 0 h 02 | Print flat, accent panel. |
| `drake_wing_right` | 59 x 44 x 8 | PLA or PETG, matte | no | 6.3 | 0 h 29 | Print flat on the outside. A pin and glue hold it to the back. |
| `drake_membrane_right_1` | 10 x 14 x 2 | PLA or PETG, matte | no | 0.3 | 0 h 02 | Print flat, accent panel. |
| `drake_membrane_right_2` | 11 x 15 x 2 | PLA or PETG, matte | no | 0.3 | 0 h 02 | Print flat, accent panel. |
| `drake_membrane_right_3` | 14 x 14 x 2 | PLA or PETG, matte | no | 0.2 | 0 h 01 | Print flat, accent panel. |
| `drake_tail` | 36 x 65 x 19 | PLA or PETG, matte | no | 5.4 | 0 h 24 | Print flat side down. |
| `drake_crystal` | 38 x 39 x 34 | translucent PETG, 10 % infill | no | 10.8 | 0 h 46 | Swappable. Lifts out of the collar upwards. Print point up. |
| `shared_display_clamp` | 39 x 61 x 3 | PLA or PETG, matte | no | 2.2 | 0 h 12 | Print flat. Holds the display with three M2 screws. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `drake_pause_rune` | 24 x 24 x 8 | PLA or PETG, matte | no | 1.3 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `drake_dial_knob` | 42 x 42 x 14 | PLA or PETG, matte | yes | 11.2 | 1 h 00 | Print bore down, face up. |

## Pressing a control without holding the robot

Calculated by `hardware/cad/stability.py` with an assumed 4 N for the dial and 0.6 N for Pause. Friction needed above about 0.8 means that the robot will probably slide on a smooth desk. Margin below 1 means that it tips.

| Robot | Mass | Dial: tip margin | Dial: friction needed | Pause: friction needed |
| --- | ---: | ---: | ---: | ---: |
| Shiftforge | 415 g | 0.96 | 0.83 | 0.14 |
| Nightveil | 324 g | 1.74 | 0.97 | 0.16 |
| Tux Terminal | 208 g | cannot tip | 1.16 | 0.26 |
| Raster | 218 g | 0.79 | 1.47 | 0.27 |
| Keycap Cat | 186 g | cannot tip | 0.0 | 0.23 |
| Vault Drake | 206 g | cannot tip | 0.0 | 0.21 |
