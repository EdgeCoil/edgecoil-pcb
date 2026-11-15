# esp32-c6-wroom-1: findings and what the board must do

Anchor U1. **Copper extent: x −25.60 … 8.90 mm, y −8.55 … 10.72 mm** from U1. Cut from the **wiegand-bridge Lite
rev 3** (board unchanged since ced7f50: DFM audit CLEAN at round 7; routed-copper simulation with Monte Carlo,
ebab2e5) by `../sources/wiegand-bridge-lite/cut.py`; see `buck-ap63200/FINDINGS.md` for how the cut is checked.
Copper on F.Cu, In2.Cu and B.Cu with 20 vias: **a four-layer board**, clearance 0.15 mm.

## What is in it

- **U1 ESP32-C6-WROOM-1-N8** (C5366877; the EasyEDA land with its twelve 0.3 mm thermal-via pads stripped, since a
  hole under 0.3 mm costs JLC's paid via option). JLC placed it on **Economic** PCBA (2026-11-13), where the S3
  modules were refused ("Standard only"). Pads from its EasyEDA symbol: 1 GND, 2 3V3, 3 EN, 4–7 IO4–IO7, 8 IO0,
  9 IO1, 10 IO8, 11 IO10, 12 IO11, 13 IO12 (USB D−), 14 IO13 (USB D+), 15 IO9, 16–21 IO18–IO23, 22 NC, 23 IO15,
  24 RXD0 (IO17), 25 TXD0 (IO16), 26 IO3, 27 IO2, 28–37 GND (29–37 the nine centre pads).
- **Four GND vias between the centre pads** (where four meet, 1.25 mm grid) and the nine centre pads **joined solid**
  to the pours (block.json `solid_pads`), as the Lite lays them.
- **C11 22 µF 0603 6.3 V and C12 100 nF** at pin 2 (U1.2 → C11 3.3 mm on the Lite).
- **EN RC**: R4 10k to +3V3, C13 1 µF. **EN is a port**: on the Lite a TPS3808G30 supervisor drives it through
  1 kΩ (that part stays with the Lite: it senses the far end of the +3V3 branch).
- **Straps**: R5 10k on IO9 (BOOT; internal, with SW1 to GND), R90 10k on IO8 (must be 1 for download boot; the
  Lite's FAULT LED sinks into it, off when high). IO15 selects JTAG only once an eFuse is burnt; IO4/IO5 (MTMS/MTDI)
  set SDIO-slave timing only.

The GPIO ports are as the Lite named them (WG_D0 … RS485_RO); a board renames them through `nets`.

## Validated (the Lite's sim1, copper / lumped)

The module's supply side: **+3V3 at U1 pin 2 stays 3.148–3.455 V** through a 350 mA burst in 1 µs at every corner
(3.168–3.442 V in Monte Carlo), with `buck-ap63200` as the source; **EN rises ≥ 23 ms after +3V3 crosses the
supervisor's threshold, with +3V3 ≥ 3.220 V** then. C11's DC-bias curve is ASSUMED (no maker curve to hand).

## What a board using it must do

- **Antenna**: the module's top ~6 mm is its antenna. On the Lite the board edge sits 0.95 mm above the first row
  of pads, so the antenna overhangs, and a rule area (all four copper layers) keeps pours, tracks and vias out of
  the strip between edge and pads. **The block lays no keep-out**: the board must, and must keep the overhang.
- **Drive EN**: through a supervisor (as the Lite) or at least an RC; the block's R4/C13 alone give ~10 ms.
- **IO20 and IO6 have pull-ups during and after reset** (IO20's weak pull-up is on at reset; IO6/MTCK is pulled up
  after reset while JTAG is enabled): anything they drive must tolerate a high, or be held by a stronger pull-down
  (the Lite: 4.7k on RS-485 DE and on the drive FETs' gates).
- **USB D+/D−** (IO13/IO12) leave the block as ports; the Lite routes them to its USB-C with no ESD part (the port
  is inside the enclosure). A board with an exposed port adds one.
- Module current in the model is a stimulus (45 mA base, 350–382 mA bursts in the Lite's sim).
