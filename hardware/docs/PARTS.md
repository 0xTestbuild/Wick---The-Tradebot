# Printed parts, time and cost

This file is written by `hardware/cad/make_docs.py`. Grams and hours come from PrusaSlicer 2.7.2: 0.4 mm nozzle, 0.2 mm layers, 3 walls, 15 % infill, PLA, walls at 60 mm/s. They are estimates of the slicer, not of a finished print.

Cost: filament at $20 per kg, silk and stone filament at $28, plus 5 % waste, M3 screws at $0.06, $1.50 for small screws, feet and glue. These are planning figures, not shop prices. Electronics are $48.04, read in the shops on 2026-12-22 by the electronics work.

| Robot | Size with feet (mm) | Printed pieces | Filament | Print time | Shell and screws | Complete, no USB cable |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [Shiftforge](#shiftforge) | 164 x 76 x 175 | 71 | 370 g | 35 h 37 | $11.30 | **$59.34** |
| [Nightveil](#nightveil) | 139 x 118 x 168 | 16 | 361 g | 31 h 21 | $9.77 | **$57.81** |
| [Tux Terminal](#tux-terminal) | 142 x 119 x 156 | 21 | 278 g | 21 h 42 | $8.02 | **$56.06** |
| [Raster](#raster) | 86 x 105 x 105 | 14 | 146 g | 13 h 10 | $5.22 | **$53.26** |
| [Keycap Cat](#keycap-cat) | 124 x 96 x 129 | 27 | 235 g | 20 h 38 | $6.97 | **$55.01** |
| [Vault Drake](#vault-drake) | 128 x 97 x 128 | 37 | 225 g | 21 h 29 | $7.70 | **$55.74** |

The depth includes the dial. The files of the three shared parts are the same for every robot.

## Fit test, print this first

| File | Size as printed (mm) | Checks | Grams | Time |
| --- | --- | --- | ---: | ---: |
| `fit_test_piece` | 84 x 30 x 21 | USB opening, M3 and M2.5 screw holes, Pause cutout, dial hole, light pocket, diffuser recess | 7.8 | 0 h 47 |
| `fit_test_diffuser` | 18 x 10 x 2 | Push fit of a translucent insert | 0.4 | 0 h 02 |
| `fit_test_display_frame` | 62 x 42 x 8 | Real display window with ribs and clamp posts | 4.5 | 0 h 24 |

## Shiftforge

M3 x 8 screws: 13.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `shiftforge_chest` | 66 x 65 x 53 | PLA or PETG, matte | yes | 44.5 | 3 h 46 | Print face down. |
| `shiftforge_service_cover` | 58 x 60 x 5 | silk PLA | yes | 11.9 | 0 h 59 | Radiator back. Carries the controller, four screws open the robot. |
| `shiftforge_nose_left` | 87 x 28 x 17 | PLA or PETG, matte | yes | 5.4 | 0 h 41 | The swappable accent panel, glue or tape. |
| `shiftforge_nose_right` | 48 x 22 x 17 | PLA or PETG, matte | yes | 3.1 | 0 h 23 | The swappable accent panel, glue or tape. |
| `shiftforge_nose_tip` | 24 x 22 x 2 | PLA or PETG, matte | no | 0.4 | 0 h 02 | Glue or tape under the dial. |
| `shiftforge_console` | 39 x 36 x 2 | PLA or PETG, matte | no | 0.6 | 0 h 04 | Print flat. Fills the V under the dial. |
| `shiftforge_display_frame` | 31 x 54 x 2 | PLA or PETG, matte | no | 0.7 | 0 h 03 | Print flat. |
| `shiftforge_flank_left` | 25 x 18 x 7 | PLA or PETG, matte | yes | 1.4 | 0 h 09 | Glue to the side of the chest. |
| `shiftforge_flank_right` | 25 x 18 x 7 | PLA or PETG, matte | yes | 1.3 | 0 h 08 | Glue to the side of the chest. |
| `shiftforge_rib_left` | 44 x 34 x 10 | silk PLA | yes | 2.2 | 0 h 16 | Glue to the side of the chest. |
| `shiftforge_rib_right` | 44 x 34 x 10 | silk PLA | yes | 2.8 | 0 h 20 | Glue to the side of the chest. |
| `shiftforge_belly_1_left` | 13 x 28 x 6 | silk PLA | no | 0.1 | 0 h 02 | Glue to the side of the chest. |
| `shiftforge_belly_1_right` | 13 x 28 x 6 | silk PLA | no | 0.1 | 0 h 02 | Glue to the side of the chest. |
| `shiftforge_belly_2_left` | 25 x 33 x 19 | silk PLA | yes | 1.2 | 0 h 13 | Glue to the side of the chest. |
| `shiftforge_belly_2_right` | 25 x 33 x 19 | silk PLA | yes | 1.6 | 0 h 16 | Glue to the side of the chest. |
| `shiftforge_frame` | 138 x 64 x 80 | PLA or PETG, matte | yes | 76.2 | 6 h 05 | Print standing. Two M3 x 12 screws from below hold the chest. |
| `shiftforge_pelvis` | 16 x 22 x 15 | silk PLA | yes | 2.5 | 0 h 18 | Glue to the frame. |
| `shiftforge_waist_light` | 4 x 13 x 3 | PLA or PETG, matte | no | 0.1 | 0 h 02 | Plain cyan inlay, not lit. |
| `shiftforge_toe_left` | 32 x 29 x 16 | PLA or PETG, matte | yes | 5.0 | 0 h 24 | Print on the sole. |
| `shiftforge_toe_right` | 32 x 29 x 16 | PLA or PETG, matte | yes | 5.0 | 0 h 24 | Print on the sole. |
| `shiftforge_ankle_left` | 19 x 19 x 11 | silk PLA | no | 1.7 | 0 h 09 | Glue on. |
| `shiftforge_ankle_right` | 19 x 19 x 11 | silk PLA | no | 1.7 | 0 h 09 | Glue on. |
| `shiftforge_calf_left` | 29 x 47 x 43 | silk PLA | yes | 11.0 | 0 h 55 | Slides over the frame from the front. |
| `shiftforge_calf_right` | 29 x 47 x 43 | silk PLA | yes | 10.9 | 0 h 54 | Slides over the frame from the front. |
| `shiftforge_calf_inner_left` | 26 x 47 x 45 | silk PLA | yes | 9.2 | 1 h 02 | Glue to the frame. |
| `shiftforge_calf_inner_right` | 26 x 47 x 45 | silk PLA | yes | 9.2 | 1 h 02 | Glue to the frame. |
| `shiftforge_fender_left` | 48 x 26 x 24 | PLA or PETG, matte | yes | 6.0 | 0 h 36 | Accent panel, glue to the calf. |
| `shiftforge_fender_right` | 48 x 26 x 24 | PLA or PETG, matte | yes | 6.4 | 0 h 39 | Accent panel, glue to the calf. |
| `shiftforge_thigh_left` | 28 x 22 x 20 | silk PLA | yes | 3.6 | 0 h 22 | Glue on. |
| `shiftforge_thigh_right` | 28 x 22 x 20 | silk PLA | yes | 3.6 | 0 h 22 | Glue on. |
| `shiftforge_hip_left` | 27 x 37 x 34 | silk PLA | yes | 7.1 | 0 h 40 | Glue on. |
| `shiftforge_hip_right` | 27 x 37 x 34 | silk PLA | yes | 7.1 | 0 h 40 | Glue on. |
| `shiftforge_hub_cap_left` | 10 x 12 x 8 | silk PLA | yes | 0.9 | 0 h 08 | Push in over the axle screw. |
| `shiftforge_hub_cap_right` | 10 x 12 x 8 | silk PLA | no | 0.5 | 0 h 06 | Push in over the axle screw. |
| `shiftforge_axle_left` | 18 x 18 x 26 | PLA or PETG, matte | yes | 4.8 | 0 h 39 | One M3 screw from inside the chest, one from the outside of the cowl. |
| `shiftforge_axle_right` | 18 x 18 x 26 | PLA or PETG, matte | no | 3.9 | 0 h 30 | One M3 screw from inside the chest, one from the outside of the cowl. |
| `shiftforge_tyre_left` | 29 x 29 x 17 | TPU or PLA, matte | no | 6.1 | 0 h 31 | Slides on the axle. TPU feels like a real tyre. |
| `shiftforge_tyre_right` | 29 x 29 x 17 | TPU or PLA, matte | no | 6.1 | 0 h 31 | Slides on the axle. TPU feels like a real tyre. |
| `shiftforge_cowl_left` | 41 x 42 x 53 | silk PLA | yes | 21.9 | 2 h 01 | Shoulder and upper arm in one piece. |
| `shiftforge_cowl_right` | 41 x 42 x 53 | silk PLA | yes | 21.8 | 2 h 01 | Shoulder and upper arm in one piece. |
| `shiftforge_cowl_trim_left` | 23 x 13 x 5 | PLA or PETG, matte | no | 0.4 | 0 h 03 | Thin accent, glue in. |
| `shiftforge_cowl_trim_right` | 23 x 13 x 5 | PLA or PETG, matte | no | 0.4 | 0 h 03 | Thin accent, glue in. |
| `shiftforge_lamp_rim_left` | 14 x 16 x 4 | PLA or PETG, matte | no | 0.1 | 0 h 02 | Thin accent, glue in. |
| `shiftforge_lamp_rim_right` | 14 x 16 x 4 | PLA or PETG, matte | no | 0.1 | 0 h 01 | Thin accent, glue in. |
| `shiftforge_lamp_left` | 5 x 12 x 8 | translucent PETG or PLA | no | 0.4 | 0 h 04 | Shoulder light, press in from the front. |
| `shiftforge_lamp_right` | 5 x 12 x 8 | translucent PETG or PLA | no | 0.4 | 0 h 04 | Shoulder light, press in from the front. |
| `shiftforge_shoulder_plate_left` | 22 x 22 x 9 | PLA or PETG, matte | yes | 1.9 | 0 h 12 | Accent panel, glue on. |
| `shiftforge_shoulder_plate_right` | 22 x 22 x 9 | PLA or PETG, matte | yes | 1.9 | 0 h 11 | Accent panel, glue on. |
| `shiftforge_hand_left` | 19 x 28 x 49 | PLA or PETG, matte | yes | 6.1 | 0 h 46 | Elbow and fist in one piece. Glue into the forearm. |
| `shiftforge_hand_right` | 19 x 28 x 49 | PLA or PETG, matte | yes | 6.2 | 0 h 46 | Elbow and fist in one piece. Glue into the forearm. |
| `shiftforge_forearm_left` | 28 x 28 x 30 | silk PLA | yes | 6.0 | 0 h 31 | Glue to the elbow. |
| `shiftforge_forearm_right` | 28 x 28 x 30 | silk PLA | yes | 6.0 | 0 h 32 | Glue to the elbow. |
| `shiftforge_knuckle_plate_left` | 15 x 17 x 5 | silk PLA | no | 0.6 | 0 h 04 | Glue on. |
| `shiftforge_knuckle_plate_right` | 15 x 17 x 5 | silk PLA | no | 0.6 | 0 h 04 | Glue on. |
| `shiftforge_forearm_plate_left` | 24 x 16 x 9 | PLA or PETG, matte | no | 1.1 | 0 h 07 | Accent panel, glue on. |
| `shiftforge_forearm_plate_right` | 24 x 16 x 9 | PLA or PETG, matte | yes | 1.6 | 0 h 11 | Accent panel, glue on. |
| `shiftforge_helmet` | 33 x 33 x 25 | PLA or PETG, matte | yes | 7.5 | 0 h 41 | Print standing on the neck. |
| `shiftforge_face` | 10 x 25 x 8 | PLA or PETG, matte | no | 1.1 | 0 h 07 | Print with the back on the plate. |
| `shiftforge_jaw` | 8 x 20 x 19 | PLA or PETG, matte | yes, brim | 1.7 | 0 h 16 | Glue on. |
| `shiftforge_eye_bar` | 9 x 24 x 7 | translucent PETG or PLA | no | 0.6 | 0 h 05 | Eye diffuser for two LEDs. |
| `shiftforge_cheek_left` | 12 x 15 x 7 | PLA or PETG, matte | no | 0.3 | 0 h 04 | Glue on. |
| `shiftforge_cheek_right` | 12 x 15 x 7 | PLA or PETG, matte | no | 0.3 | 0 h 04 | Glue on. |
| `shiftforge_ear_left` | 22 x 17 x 11 | PLA or PETG, matte | yes | 1.2 | 0 h 09 | Glue to the helmet. |
| `shiftforge_ear_right` | 22 x 17 x 11 | PLA or PETG, matte | no | 0.9 | 0 h 07 | Glue to the helmet. |
| `shiftforge_ear_disc_left` | 11 x 11 x 5 | PLA or PETG, matte | no | 0.4 | 0 h 03 | Glue to the helmet. |
| `shiftforge_ear_disc_right` | 11 x 11 x 5 | PLA or PETG, matte | no | 0.4 | 0 h 03 | Glue to the helmet. |
| `shiftforge_dial_ring` | 23 x 23 x 2 | PLA or PETG, matte | no | 0.2 | 0 h 01 | Press onto the dial. |
| `shared_display_clamp` | 27 x 15 x 3 | PLA or PETG, matte | no | 0.8 | 0 h 06 | Print flat. Two M2 screws into the display, two M2.5 into the shell. |
| `shared_controller_carrier` | 47 x 7 x 55 | PLA or PETG, matte | no, brim | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 19 x 19 x 8 | PLA or PETG, matte | no | 1.4 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `shiftforge_dial_knob` | 24 x 24 x 14 | silk PLA | yes | 3.9 | 0 h 22 | Print bore down, face up. |

## Nightveil

M3 x 8 screws: 11.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `nightveil_slate` | 63 x 66 x 22 | PLA or PETG, matte | yes | 18.8 | 1 h 41 | Print face down. |
| `nightveil_robe` | 137 x 118 x 86 | PLA or PETG, matte | yes | 127.2 | 10 h 15 | Print standing. The longest print of the set. |
| `nightveil_service_cover` | 67 x 64 x 2 | PLA or PETG, matte | no | 9.7 | 0 h 46 | Print flat. |
| `nightveil_torso` | 126 x 90 x 93 | PLA or PETG, matte | yes | 90.0 | 7 h 38 | Print standing on the waist. |
| `nightveil_hood` | 66 x 62 x 68 | PLA or PETG, matte | yes | 41.2 | 3 h 22 | Print standing. |
| `nightveil_mask` | 35 x 33 x 30 | PLA or PETG, matte | yes | 9.0 | 0 h 55 | Print with the back on the plate. |
| `nightveil_eyes` | 12 x 26 x 15 | translucent PETG or PLA | yes | 1.4 | 0 h 12 | Eye diffuser, goes in from behind. |
| `nightveil_collar` | 35 x 22 x 15 | PLA or PETG, matte | no | 2.8 | 0 h 17 | Glue inside the lower edge of the hood. |
| `nightveil_scarf` | 78 x 67 x 45 | PLA or PETG, matte | yes | 28.2 | 2 h 24 | Accent panel. Print standing. |
| `nightveil_scarf_light` | 23 x 48 x 34 | translucent PETG or PLA | yes | 2.2 | 0 h 26 | Lit fold, press in from the front. |
| `nightveil_sash` | 58 x 76 x 62 | PLA or PETG, matte | yes | 18.8 | 2 h 05 | Swappable accent panel. |
| `shared_display_clamp` | 28 x 18 x 3 | PLA or PETG, matte | no | 0.8 | 0 h 06 | Print flat. Two M2 screws into the display, two M2.5 into the shell. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 20 x 20 x 8 | PLA or PETG, matte | no | 1.4 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `nightveil_dial_knob` | 23 x 23 x 14 | silk PLA | yes | 3.8 | 0 h 21 | Print bore down, face up. |
| `nightveil_dial_ring` | 22 x 22 x 2 | PLA or PETG, matte | no | 0.2 | 0 h 01 | Press onto the dial. |

## Tux Terminal

M3 x 8 screws: 11.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `tux_terminal_box` | 66 x 70 x 25 | PLA or PETG, matte | yes | 24.8 | 1 h 52 | Print face down. |
| `tux_foot_left` | 49 x 41 x 44 | PLA or PETG, matte | yes | 13.0 | 0 h 59 | One screw from below through the floe. |
| `tux_foot_right` | 49 x 41 x 44 | PLA or PETG, matte | yes | 13.0 | 0 h 59 | One screw from below through the floe. |
| `tux_body` | 134 x 100 x 142 | PLA or PETG, matte | yes | 142.1 | 10 h 08 | Print standing, open side down. |
| `tux_belly_low` | 15 x 56 x 12 | PLA or PETG, matte | yes | 3.5 | 0 h 22 | Accent panel, print lying on its back. |
| `tux_belly_side_left` | 44 x 6 x 10 | PLA or PETG, matte | yes | 0.5 | 0 h 06 | Accent panel, print lying on its back. |
| `tux_belly` | 18 x 57 x 12 | PLA or PETG, matte | yes | 3.5 | 0 h 26 | Accent panel, print lying on its back. |
| `tux_belly_side_right` | 44 x 6 x 10 | PLA or PETG, matte | yes | 0.5 | 0 h 06 | Accent panel, print lying on its back. |
| `tux_eye_left` | 24 x 19 x 7 | translucent white PETG or PLA | no | 1.4 | 0 h 07 | Diffuser, covers the eye LED. |
| `tux_pupil_left` | 14 x 11 x 5 | PLA, matte | no | 0.4 | 0 h 03 | Glue into the eye. |
| `tux_glint_left` | 3 x 2 x 2 | PLA or PETG, matte | no | 0.0 | 0 h 00 | A dot of white paint does the same job. |
| `tux_eye_right` | 24 x 19 x 7 | translucent white PETG or PLA | no | 1.4 | 0 h 07 | Diffuser, covers the eye LED. |
| `tux_pupil_right` | 14 x 11 x 5 | PLA, matte | no | 0.4 | 0 h 03 | Glue into the eye. |
| `tux_glint_right` | 2 x 2 x 1 | PLA or PETG, matte | no | 0.0 | 0 h 00 | A dot of white paint does the same job. |
| `tux_beak` | 26 x 42 x 21 | PLA or PETG, matte | yes | 4.9 | 0 h 32 | Print with the back on the plate. The pin centres it. |
| `tux_mouth` | 32 x 12 x 16 | PLA or PETG, matte | no | 1.3 | 0 h 12 | Slides in from the front. |
| `tux_ice_floe` | 124 x 113 x 11 | translucent PETG or PLA | yes | 56.1 | 4 h 23 | Print flat. Service cover: screws from below open the robot. |
| `shared_display_clamp` | 28 x 17 x 3 | PLA or PETG, matte | no | 0.8 | 0 h 06 | Print flat. Two M2 screws into the display, two M2.5 into the shell. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 20 x 20 x 8 | PLA or PETG, matte | no | 1.4 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `tux_dial_knob` | 23 x 23 x 14 | silk PLA, gold | no | 3.4 | 0 h 18 | Print bore down, face up. |

## Raster

M3 x 8 screws: 11. Inside weight: 60 g of steel strip weights.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `raster_glass` | 58 x 81 x 10 | PLA, gloss | yes | 14.2 | 1 h 24 | Carries the display. Goes in from behind with four M2.5 x 5 screws. Two coats of gloss varnish make it a tube. |
| `raster_case` | 93 x 94 x 77 | PLA or PETG, matte | yes | 73.2 | 6 h 37 | Print face down. |
| `raster_rear_shell` | 73 x 71 x 14 | PLA or PETG, matte | yes | 19.1 | 1 h 39 | Four M3 x 10 screws: this is the service seam. |
| `raster_underbody` | 80 x 83 x 10 | PLA or PETG, matte | no | 19.7 | 1 h 33 | Print floor down. Holds the controller and the USB opening. |
| `raster_foot_front_left` | 22 x 19 x 9 | PLA or PETG, matte | no | 2.1 | 0 h 10 | Glue to the underbody. The screw stays reachable. |
| `raster_foot_rear_left` | 22 x 19 x 9 | PLA or PETG, matte | no | 2.0 | 0 h 09 | Glue to the underbody. The screw stays reachable. |
| `raster_foot_front_right` | 22 x 19 x 9 | PLA or PETG, matte | no | 2.1 | 0 h 10 | Glue to the underbody. The screw stays reachable. |
| `raster_foot_rear_right` | 22 x 19 x 9 | PLA or PETG, matte | no | 2.2 | 0 h 11 | Glue to the underbody. The screw stays reachable. |
| `raster_slot` | 7 x 25 x 1 | PLA, gloss | no | 0.1 | 0 h 01 | Print flat. |
| `raster_slot_diffuser` | 12 x 24 x 3 | translucent PETG or PLA | no | 0.6 | 0 h 03 | Goes in from behind. Swap the colour to change the drive light. |
| `shared_display_clamp` | 27 x 15 x 3 | PLA or PETG, matte | no | 0.8 | 0 h 06 | Print flat. Two M2 screws into the display, two M2.5 into the shell. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 19 x 19 x 8 | PLA or PETG, matte | no | 1.4 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `raster_dial_knob` | 22 x 22 x 13 | PLA or PETG, matte | no | 2.9 | 0 h 18 | Print bore down, face up. |

## Keycap Cat

M3 x 8 screws: 9.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `cat_keyboard_base` | 124 x 96 x 27 | PLA or PETG, matte | yes | 60.6 | 4 h 51 | Print standing. |
| `cat_display_frame` | 54 x 54 x 3 | PLA, gloss | yes | 1.0 | 0 h 05 | Print flat, glue into its pocket. |
| `cat_service_cover` | 122 x 94 x 6 | PLA or PETG, matte | no | 32.5 | 2 h 29 | Print flat. Base pan with the controller. |
| `cat_dummy_key_mint` | 17 x 17 x 18 | PLA or PETG, matte | no | 1.8 | 0 h 12 | Print flat, glue into its pocket. |
| `cat_dummy_key_pink` | 17 x 17 x 18 | PLA or PETG, matte | no | 1.8 | 0 h 12 | Print flat, glue into its pocket. |
| `cat_body` | 84 x 47 x 45 | PLA or PETG, matte | yes | 25.5 | 1 h 57 | Print standing, open side down. |
| `cat_haunch` | 36 x 18 x 34 | PLA or PETG, matte | yes | 5.3 | 0 h 28 | Glue to the body. |
| `cat_haunch_patch` | 20 x 23 x 24 | PLA or PETG, matte | yes | 2.5 | 0 h 21 | Accent panel. |
| `cat_head_top` | 66 x 53 x 39 | PLA or PETG, matte | yes | 30.7 | 2 h 45 | Print standing on the seam. |
| `cat_head_bottom` | 66 x 53 x 29 | PLA or PETG, matte | yes | 20.5 | 1 h 55 | Print upside down on the seam. |
| `cat_visor` | 25 x 50 x 20 | PLA, gloss | yes | 4.7 | 0 h 40 | Print lying down. |
| `cat_face_light` | 21 x 46 x 20 | translucent PETG or PLA | yes | 4.1 | 0 h 32 | Eyes and mouth in one piece, sits behind the visor. |
| `cat_ear_left` | 41 x 27 x 14 | PLA or PETG, matte | yes | 3.7 | 0 h 23 | Peg and glue. |
| `cat_inner_ear_left` | 29 x 20 x 9 | PLA or PETG, matte | yes | 1.4 | 0 h 09 | Print flat, glue in. |
| `cat_ear_right` | 40 x 28 x 16 | PLA or PETG, matte | yes | 3.9 | 0 h 23 | Peg and glue. |
| `cat_inner_ear_right` | 28 x 20 x 9 | PLA or PETG, matte | yes | 1.5 | 0 h 09 | Print flat, glue in. |
| `cat_whisker_left_1` | 4 x 11 x 1 | PLA or PETG, matte | no | 0.0 | 0 h 00 | Or draw it with a brown marker. |
| `cat_whisker_left_2` | 7 x 10 x 1 | PLA or PETG, matte | no | 0.0 | 0 h 00 | Or draw it with a brown marker. |
| `cat_whisker_right_1` | 7 x 9 x 1 | PLA or PETG, matte | no | 0.0 | 0 h 00 | Or draw it with a brown marker. |
| `cat_whisker_right_2` | 8 x 8 x 1 | PLA or PETG, matte | no | 0.0 | 0 h 00 | Or draw it with a brown marker. |
| `cat_leg_left` | 38 x 20 x 19 | PLA or PETG, matte | no | 3.4 | 0 h 16 | Print flat side down. |
| `cat_leg_right` | 21 x 42 x 30 | PLA or PETG, matte | yes | 5.5 | 0 h 29 | The paw hovers 1.2 mm over the dial and never touches it. |
| `cat_tail` | 50 x 63 x 15 | translucent PETG or PLA, 100 % infill | yes | 12.6 | 0 h 49 | Print flat side down. Light pipe for the two status LEDs. |
| `shared_display_clamp` | 26 x 26 x 3 | PLA or PETG, matte | no | 0.8 | 0 h 06 | Print flat. Two M2 screws into the display, two M2.5 into the shell. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 23 x 23 x 8 | PLA or PETG, matte | no | 1.4 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `cat_dial_knob` | 27 x 27 x 14 | PLA or PETG, matte | no | 4.4 | 0 h 28 | Print bore down, face up. |

## Vault Drake

M3 x 8 screws: 9.

| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |
| --- | --- | --- | --- | ---: | ---: | --- |
| `drake_display_frame` | 54 x 54 x 3 | PLA, gloss | no | 0.7 | 0 h 03 | Print face down, push in from the front. |
| `drake_plinth` | 128 x 96 x 27 | stone PLA, matte | yes | 54.1 | 4 h 27 | Print standing. The slope and the window print without support. |
| `drake_service_cover` | 126 x 94 x 5 | stone PLA, matte | no | 26.0 | 2 h 08 | Print flat. |
| `drake_head` | 61 x 60 x 45 | PLA or PETG, matte | yes | 22.1 | 2 h 25 | Print standing on the neck, 0.12 mm layers. |
| `drake_chin` | 29 x 31 x 14 | silk PLA | yes | 2.9 | 0 h 17 | Glue under the snout. |
| `drake_horn_left` | 14 x 39 x 29 | silk PLA | yes | 3.1 | 0 h 23 | Glue into the head. |
| `drake_cheek_spike_left` | 10 x 19 x 5 | silk PLA | no | 0.4 | 0 h 03 | Glue into the cheek. |
| `drake_eye_left` | 10 x 12 x 13 | translucent PETG or PLA, gloss | no | 0.8 | 0 h 08 | Drop in from behind, the LED disc follows. |
| `drake_pupil_left` | 6 x 2 x 1 | PLA, gloss | no | 0.0 | 0 h 00 | Or a drop of black paint. |
| `drake_horn_right` | 28 x 30 x 30 | silk PLA | yes | 3.0 | 0 h 23 | Glue into the head. |
| `drake_cheek_spike_right` | 20 x 8 x 6 | silk PLA | no | 0.4 | 0 h 03 | Glue into the cheek. |
| `drake_eye_right` | 13 x 8 x 13 | translucent PETG or PLA, gloss | no, brim | 0.8 | 0 h 08 | Drop in from behind, the LED disc follows. |
| `drake_pupil_right` | 6 x 3 x 1 | PLA, gloss | no | 0.0 | 0 h 00 | Or a drop of black paint. |
| `drake_body` | 121 x 68 x 66 | PLA or PETG, matte | yes | 69.8 | 6 h 26 | Print standing with tree support, 0.16 mm layers. Two M3 x 10 screws from below. |
| `drake_belly` | 28 x 16 x 42 | silk PLA | yes | 5.3 | 0 h 38 | Glue to the chest. |
| `drake_claw_right_1` | 5 x 6 x 8 | silk PLA | no | 0.1 | 0 h 02 | Tiny part. A brim helps; or paint the claws. |
| `drake_claw_right_2` | 6 x 6 x 9 | silk PLA | no | 0.1 | 0 h 02 | Tiny part. A brim helps; or paint the claws. |
| `drake_claw_right_3` | 6 x 7 x 9 | silk PLA | no | 0.1 | 0 h 02 | Tiny part. A brim helps; or paint the claws. |
| `drake_claw_left_1` | 6 x 6 x 8 | silk PLA | no | 0.1 | 0 h 02 | Tiny part. A brim helps; or paint the claws. |
| `drake_claw_left_2` | 6 x 6 x 9 | silk PLA | no | 0.1 | 0 h 02 | Tiny part. A brim helps; or paint the claws. |
| `drake_claw_left_3` | 6 x 6 x 9 | silk PLA | no | 0.1 | 0 h 02 | Tiny part. A brim helps; or paint the claws. |
| `drake_claw_foot_1` | 5 x 9 x 5 | silk PLA | no | 0.1 | 0 h 02 | Tiny part. A brim helps; or paint the claws. |
| `drake_claw_foot_2` | 5 x 9 x 5 | silk PLA | no | 0.1 | 0 h 02 | Tiny part. A brim helps; or paint the claws. |
| `drake_claw_foot_3` | 2 x 5 x 4 | silk PLA | no | 0.0 | 0 h 00 | Tiny part. A brim helps; or paint the claws. |
| `drake_tail_spike_1` | 10 x 6 x 6 | silk PLA | no | 0.2 | 0 h 03 | Glue into the tail. |
| `drake_tail_spike_2` | 13 x 7 x 6 | silk PLA | no | 0.3 | 0 h 03 | Glue into the tail. |
| `drake_tail_spike_3` | 15 x 10 x 6 | silk PLA | no | 0.3 | 0 h 03 | Glue into the tail. |
| `drake_tail_spike_4` | 9 x 16 x 6 | silk PLA | no | 0.3 | 0 h 03 | Glue into the tail. |
| `drake_tail_spike_5` | 8 x 18 x 6 | silk PLA | no | 0.3 | 0 h 03 | Glue into the tail. |
| `drake_tail_blade` | 18 x 11 x 7 | silk PLA | no | 0.6 | 0 h 05 | Glue to the end of the tail. |
| `drake_wing` | 68 x 51 x 13 | PLA or PETG, matte | yes | 5.6 | 0 h 35 | The root goes into the socket in the back. |
| `drake_wing_membrane` | 60 x 40 x 4 | silk PLA | yes | 3.3 | 0 h 19 | Print flat, glue into the frame. Translucent gold filament looks best. |
| `drake_crystal` | 32 x 33 x 27 | translucent PETG or PLA, gloss | no | 6.5 | 0 h 28 | Print standing, 100 percent infill or 6 walls. Glue on the hub. |
| `shared_display_clamp` | 26 x 26 x 3 | PLA or PETG, matte | no | 0.8 | 0 h 06 | Print flat. Two M2 screws into the display, two M2.5 into the shell. |
| `shared_controller_carrier` | 47 x 55 x 7 | PLA or PETG, matte | no | 5.2 | 0 h 36 | Print flat, posts up. |
| `shared_pause_key` | 23 x 23 x 8 | PLA or PETG, matte | no | 1.4 | 0 h 08 | Print symbol side down. Print a second one if the stem is loose. |
| `drake_dial_knob` | 45 x 45 x 12 | silk PLA | yes | 9.7 | 0 h 51 | Print bore down, face up. |

## Pressing a control without holding the robot

Calculated by `hardware/cad/stability.py` with an assumed 4 N for the dial and 0.6 N for Pause. Friction needed above about 0.8 means that the robot will probably slide on a smooth desk. Margin below 1 means that it tips.

| Robot | Mass | Dial: tip margin | Dial: friction needed | Pause: friction needed |
| --- | ---: | ---: | ---: | ---: |
| Shiftforge | 351 g | 0.29 | 1.05 | 0.17 |
| Nightveil | 336 g | 0.89 | 1.02 | 0.17 |
| Tux Terminal | 294 g | 1.37 | 1.05 | 0.2 |
| Raster | 224 g | 0.94 | 1.48 | 0.26 |
| Keycap Cat | 241 g | cannot tip | 0.0 | 0.15 |
| Vault Drake | 236 g | cannot tip | 0.0 | 0.15 |
