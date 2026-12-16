# CAD: sensor head and chest box

Parametric OpenSCAD model: `swallow_logger.scad`. Every dimension is a variable at the top of the file.

> **Status:** not printed or validated yet. All module sizes (boards, battery) are typical values and
> must be measured with calipers before printing.

## Layout of Mark 1

```
neck band --[ sensor head ]--( thin 7-wire cable, ~40 cm )--[ chest box ]
              INMP441 + LIS2DW12                       ESP32-S3, microSD, Li-Po,
              (nothing else on the neck)               TP4056, MT3608, DS3231, buttons
```

Only the two sensors sit on the neck. The battery and the heavier electronics are in a flat box on the chest,
because a Li-Po cell under a sleeping head is a safety risk and the box is easier to make comfortable.
The two side pods (`power_pod`, `logic_pod`) are kept as a spare variant ("Mark 1b").

| `part` | What it is |
|---|---|
| `head`, `head_cap` | sensor head and its back cap (cable channel and zip-tie strain relief) |
| `chest_box`, `chest_lid` | box for the chest; lid with REC, MARK, LED and power switch holes |
| `ring` | optional TPU ring (a bought 22 x 1.5 mm silicone O-ring works too) |
| `plate` | head, cap, box and lid on one print layout |
| `power_pod`, `power_lid`, `logic_pod`, `logic_lid`, `plate_1b` | Mark 1b, electronics split into two pods on the sides of the neck |

Export one part at a time:

```
openscad -o stl/head.stl -D 'part="head"' cad/swallow_logger.scad
```

## The acoustic chamber (the "funnel")

The INMP441 is an air microphone. To record sounds of the larynx and not the room, the head presses a small
**closed cavity** against the skin and the microphone listens to the air inside it (contact auscultation).

```
        neck skin
   ============================
      silicone ring      ring        <- seals the rim against the skin
   +-------+          +-------+
   |        \        /        |      <- cone, opening 18-22 mm on the skin
   |         \      /         |         (default 20 mm), depth 3-5 mm (default 4 mm)
   |          \____/          |
   |          |    |          |      <- short port, about 3 mm in diameter
   +----------+ PCB+----------+
               INMP441 (port facing the skin)
```

Why this shape (design intent, not yet validated):

- **Closed cavity.** The ring seals the rim, so skin motion moves the trapped air and the room noise is
  attenuated. An open microphone would mostly record the bedroom.
- **Wide opening.** About 20 mm of skin is coupled to the cavity, which collects more of the vibration than a
  3 mm hole would.
- **Cone, narrowing to a small port.** The funnel shape leaves no flat dead volume and ends in a short port at the
  microphone. The volume stays small, so the pressure change inside the cavity is large for a given skin motion.
- **Silicone ring.** Soft, follows the curvature of the neck, and it is the only part of the head that carries
  the seal. The rigid body behind it keeps the cavity shape fixed.

Numbers with the default parameters:

| Parameter | Default | Range in the drawing |
|---|---|---|
| opening on the skin `cone_top_d` | 20 mm | 18-22 mm |
| depth `cone_d` | 4 mm | 3-5 mm |
| narrow end `cone_bot_d` | 6 mm | |
| port `port_d` | 3 mm | about 3 mm |
| volume | 0.58 cm3 | 0.3-1 cm3 (0.37 to 0.85 cm3 over the ranges above) |

The volume of the cone is V = pi * h / 3 * (R^2 + R*r + r^2), with R and r the radii of the wide and narrow ends.

A rough estimate of the resonance of the port and cavity (rigid walls, order of magnitude only) gives about 3 to 5 kHz,
above the 100-2000 Hz audio band of the analysis. The skin is not rigid, so this must be **measured** with a
known source before it is trusted.

The **LIS2DW12** sits in the same head, 20 mm further down the neck, on solid plastic that touches the skin.
It measures vibration of the tissue directly, not through air, so the two channels see the same swallow by
different paths. This is the idea behind the cross-modal check in `tools/read_log.py`.

## What to measure before printing

| Variable | Part |
|---|---|
| `pcb_x`, `pcb_y`, `pcb_t` | INMP441 breakout |
| `lis_x`, `lis_y`, `lis_t` | LIS2DW12 breakout |
| `esp_dim`, `sd_dim`, `tp_dim`, `mt_dim`, `rtc_dim` | the boards in the chest box |
| `batt_dim` | the Li-Po cell, width x length x thickness |
| `usb_w` | width of the USB-C cut-out on the DevKit (both ports) |

A gasket of about 0.5 mm with a 3 mm hole sits between the INMP441 board and the housing. Without it the cavity leaks.

## Print notes

- Head: PETG, skin side down on the bed, cone opening on the bed, no supports. 0.12-0.16 mm layers, 3-4 perimeters.
- Caps and lids: outer face down.
- Chest box: flat, no supports. Pods of Mark 1b have a concave skin face: use supports, or set `neck_R = 0`.
- Screws: M2 x 8 self-tapping, pan head.
- Plastic against the skin: use a soft liner (silicone or TPU 85A-95A) and a washable fabric cover, not bare FDM
  plastic. Make a patch test on the forearm before wearing it overnight.
