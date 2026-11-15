# esp32-c6-wroom-1: findings and what the board must do

Anchor U1. **Copper extent: x −25.60 … 8.90 mm, y −8.55 … 10.72 mm** from U1. Cut from the **wiegand-bridge Lite
rev 3** (board unchanged since ced7f50: DFM audit CLEAN at round 7; routed-copper simulation with Monte Carlo,
ebab2e5) by `../sources/wiegand-bridge-lite/cut.py`; see `buck-ap63200/FINDINGS.md` for how the cut is checked.
Copper on F.Cu, In2.Cu and B.Cu with 20 vias: **a four-layer board**, clearance 0.15 mm. Reviewed on its own
2026-11-16 (findings and responses in the last section).

## What is in it

- **U1 ESP32-C6-WROOM-1-N8** (C5366877). EasyEDA's land carries twelve 0.5 mm vias (0.3 mm drill) in the centre
  pads; the Lite strips them from the footprint and lays four standard 0.6 / 0.3 mm vias itself (below). JLC placed
  the module on **Economic** PCBA (2026-11-13), where the S3 modules were refused ("Standard only";
  `edgecoil_pcb.jlc_parts` checks this). Pads from its EasyEDA symbol: 1 GND, 2 3V3, 3 EN, 4–7 IO4–IO7, 8 IO0,
  9 IO1, 10 IO8, 11 IO10, 12 IO11, 13 IO12 (USB D−), 14 IO13 (USB D+), 15 IO9, 16–21 IO18–IO23, 22 NC, 23 IO15,
  24 RXD0, 25 TXD0, 26 IO3, 27 IO2, 28–37 GND (29–37 the nine centre pads).
- **Ports by the module's pin names**: +3V3, GND, EN, IO8, USB_DN, USB_DP required; every other GPIO (IO0–IO7,
  IO10, IO11, IO15, IO18–IO23, RXD0, TXD0) optional, unconnected unless the board maps it. IO9 is internal.
- **Four GND vias between the centre pads** (where four meet, 1.25 mm grid) and the nine centre pads **joined
  solid** to the pours (`solid_pads`). Each via ring comes within ~0.02 mm of four pad corners and touches their mask
  openings by 0.002–0.003 mm² (tented vias; accepted in the Lite's audit round 4). `edgecoil_pcb.viapad` takes the
  centre pads as exempt: `U1.29,…,U1.37`.
- **C11 22 µF 0603 6.3 V** 3.3 mm from pin 2. **C12 100 nF** sits on the same x = −12.75 F.Cu spine behind C11,
  ~8.4 mm of track from pin 2: the Lite's audit accepted it because the WROOM-1 carries its own decoupling. A block
  drawn from scratch would put the 100 nF at the pin (next revision of the source).
- **EN RC**: R4 10k to +3V3, C13 1 µF: Espressif's recommended RC (τ 10 ms; EN reaches VIH ~14 ms after a step).
  R4's +3V3 comes down the spine from the block's +3V3 via and **over the place of the Lite's C41** (U11's bypass
  capacitor, in `wiegand-reader-io`): on the Lite R4 was fed only through C41's pad, which the cut could not see,
  so the block takes the Lite's three segments of that run (`_move` in cut.py). With both blocks placed as on the
  Lite this is the Lite's copper; with this block alone the run is continuous without C41.
- **Straps**: R5 10k on IO9 (BOOT, with SW1 to GND; the chip also has a pull-up), R90 10k on IO8 (must be 1 for
  download boot; floating by default).

## Validated (the Lite's sim1, copper / lumped) — for the Lite's feed and supervisor

With `buck-ap63200` and the Lite's +3V3 path (L1 → U1 pin 2: 35.4 mΩ / 10.7 nH, mostly the board's In2 trunk), +3V3
at pin 2 stayed **3.148–3.455 V** through a 350 mA burst in 1 µs at every corner (3.168–3.442 V in Monte Carlo); with
the Lite's TPS3808 (td 12–28 ms) EN rose **≥ 23 ms after +3V3 crossed its threshold, with +3V3 ≥ 3.220 V**. These are
the Lite's numbers: **a board re-checks its own path to pin 2 and its own EN source.** C11's DC-bias curve is ASSUMED
(no maker curve: 8.6 µF at 3.3 V in the model).

## What a board using it must do

- **Antenna.** The module's top 6.05 mm overhangs the board edge on the Lite (module top 15.75 mm above U1's origin,
  board edge 9.70 mm above it, the top pad row's top 8.70 mm above: 1.00 mm of board under the antenna's foot). A rule
  area on all four copper layers keeps pours, tracks and vias out of that strip (y −10.7 … −8.75 from U1, x ±10). **The
  block lays no keep-out**: the board draws the edge and the keep-out, and keeps the overhang. The block's copper comes
  to 0.2 mm from it.
- **Stitch the ground under U1**: of the 11 GND vias under the module on the Lite, the four centre vias are the
  block's; the other six are the board's 4 mm stitching grid.
- **EN**: the block's RC alone is enough. If anything else drives EN (a supervisor, a reset button, a programmer),
  limit its discharge of C13's 1 µF (the Lite: 1 kΩ, for the TPS3808's 5 mA RESET maximum). The block has no RESET
  button (the Lite's is on its supervisor's MR, left with the board).
- **Pins with pull-ups through reset** (C6 datasheet pin table, "At reset: WPU"): **IO18–IO23** (the SDIO pins, all
  six), **TXD0 and RXD0** (TXD0 also carries the ROM boot log), and **IO6/MTCK after reset** while JTAG is enabled;
  **IO13 (USB D+)** has the USB pull-up while USB Serial/JTAG is on. Whatever these drive must tolerate a high from
  reset (the Lite holds RS-485 DE on IO20 with 4.7k, and the cell FET gates on IO6/IO7 with 4.7k: see
  `wiegand-reader-io`).
- **IO8 must read high through reset** (VIH 0.75 × VDD ≈ 2.48 V, held 3 ms after EN): nothing on the board may load
  it below that through R90's 10k (an LED from IO8 to GND would break download boot; the Lite's FAULT LED sinks from
  +3V3 into IO8, which is fine).
- **IO15**: selects JTAG only once `EFUSE_JTAG_SEL_ENABLE` is burnt; then it must be driven, never floating.
- **USB D+/D−** leave the block as ports; the Lite routes them to its USB-C with no ESD part (the port is inside the
  enclosure). A board with an exposed port adds one.
- Module current in the model is a stimulus (the Lite: 45 mA base, 350–382 mA bursts).

## Review, 2026-11-16 (independent, on the block alone)

NOT CLEAN at first: 1 blocker, 5 should-fix, 6 suggestions. Responses:

| Finding | Response |
|---|---|
| B1 R4.1 had no block copper (fed through another block's C41 on the Lite) | Fixed: the block takes the Lite's run to R4.1 (above). The class: `selftest` now fails on a port pad the block's copper never reaches while it joins other pads of that net, unless block.json `board_joins` says the board joins it; it found three more in older blocks (declared there). |
| S1 reset-time pull-ups and straps incomplete | Fixed: listed above. |
| S2 ports by the Lite's names, unused pins unusable | Fixed: ports by pin name, all GPIOs optional, IO3/IO15/IO21–23/RXD0/TXD0 named. |
| S3 EN guidance muddled | Fixed: the block is Espressif's RC; discharge limit and the missing RESET button stated. |
| S4 C12 is not at pin 2 | Stated (8.4 mm, why accepted); at the pin is the next revision of the source. |
| S5 Validated figures are the Lite's | Stated as the Lite's; a board re-checks. |
| Antenna numbers; keep-out as block data | Numbers measured and given. Keep-out as data declined for now: it depends on where the board puts its edge, and the C3 block does not carry one either. |
| Stitching vias; centre-via mask touch | Stated. |
| model.inc comment vs the Lite's sim | Fixed (model.inc). |
| C11 0603 → 0805 | Declined here (it would change the reviewed layout); next revision of the source. |
| "0.3 mm" thermal-via wording | Checked against EasyEDA's land: twelve 0.5 / 0.3 mm vias; reworded. |
