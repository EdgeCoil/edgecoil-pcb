# buck-ap63200: findings and what the board must do

Anchor U2. **Copper extent: x −2.70 … 6.50 mm, y −9.24 … 6.56 mm** from U2, to the copper's edges (tracks and vias
with their widths; pads and courtyards reach further). Cut from the **wiegand-bridge Lite rev 3** (EdgeCoil
wiegand-bridge, `hardware/lite`; board unchanged since ced7f50: DFM audit CLEAN at round 7, 23feb1d; routed-copper
simulation with Monte Carlo, ebab2e5, `sim/REPORT.md`) by `../sources/wiegand-bridge-lite/cut.py`. The Lite is not a
toolkit board, so the toolkit's proof by canonical rebuild does not apply: the cut checks instead that the blocks'
copper and what is left are exactly the board's (731 items, none twice). Copper on F.Cu and In2.Cu (the +3V3 trunk
leaves on In2), six GND vias to the In1 plane: **a four-layer board** (block.json `copper_layers` 4), clearance 0.15 mm
(`min_clearance`).

## What is in it

- **U2 AP63200WU** (TSOT-26, C2071868; KiCad's AP63200WU symbol, the board library's EasyEDA land): adjustable,
  VIN 3.8–32 V (35 V absolute; EN tied to VIN, and EN is rated 35 V), VFB 792–808 mV (CCM, −40 … 85 °C), IPEAK
  2.5–3.1 A, **500 kHz**, UVLO rising 3.30–3.70 V. It replaced the fixed AP63203 on the Lite when JLC sold out of
  that part (2026-11-13): same die, pinout and land.
- **Divider R91 47k / R92 15k** (1 %, Basic): 0.8 × (1 + 47/15) = 3.307 V nominal, **3.22–3.39 V** on guaranteed
  VFB and 1 % resistors. **C47 470 pF** across R91: the datasheet's Table 1 feed-forward (100 pF with 196k) scaled
  to the same zero (7.2 vs 8.1 kHz). The FB node is laid by the generator (U2 pin 1 → R92 → R91, C47) and stays short.
- **Input**: C2 10 µF 50 V X5R 1206 (CL31A106KBHNNNE, C13585) by VIN, and the input loop closed on F.Cu: a 0.4 mm
  run from U2 pin 4 (GND) past two vias (2.10 and 3.20 mm out) to C2's ground (the Lite's audit round 1 fix). **A
  known compromise**: C2's +VIN pad is its far one, 3.6 mm of track from VIN past the GND pad, so the hot loop
  U2.3 → C2 → U2.4 encloses ~6–7 mm², and there is no small capacitor across pins 3/4 (the datasheet: "as close to
  the device as possible"; `buck-ap63203` puts 100 nF across its pins, a ~1.9 mm loop). Next revision of the source:
  a 100 nF straight across U2.3/U2.4, or C2 turned to straddle them.
  **The block has no other input capacitor**: on the Lite C1 (in `input-protect-12v`) sits about 7 mm upstream (C1 → C2 → U2 VIN 10 + 3.6 mΩ, ~6 nH).
- **C3** 100 nF bootstrap (pins 5/6), **L1** SWPA5040S6R8MT 6.8 µH (C36411; 2.5 A rated, 2.9 A saturation, 56 mΩ;
  ripple 0.78 A p-p at 16 V in). L1 pad 1 (right) is +3V3, beside C4/C5; pad 2 the switch node by U2's SW pin.
- **Output** C4, C5 22 µF 25 V X5R 0805 (C45783), L1 → C5 → C4 on locked copper; +3V3 leaves the block on In2.
- **FB sense**: R91/C47 sense the C4/C5 node through their own In2 branch (via at (6.2, −5.15), 0.5 mm then 0.25 mm
  to (0.5, 5.55); the Lite's audit round 2 fix), not the load's trunk. **A board joins +3V3 at the output via and
  never loads the sense branch.**

## Validated (the Lite's sim1: lumped and on routed copper, 60 fixed corners, Monte Carlo 200 × 8 on each)

The loop in `model.inc` is **fitted to the datasheet's Figure 17** load step (gp 18, wi 1.5e5; the slow corner
gp 14 is 20 % worse than the plot), not assumed. VIN corners: 8 / 12 / 16 V from the terminal, and the Lite's USB
path at 3.79–3.83 V (its guaranteed worst; about 0.44 V of headroom over a 3.39 V output, and no worse than 16 V).
**These figures are at the Lite's module pin**: they include the Lite's +3V3 trunk and the module's C11, which a board
supplies itself.

| What | Worst, copper / lumped | Limit | Margin on copper |
|---|---|---|---|
| +3V3 at the module under a 350 mA burst in 1 µs (fixed corners) | 3.148 / 3.160 V min; 3.455 / 3.457 V max | 3.0 / 3.6 V | 148 mV low / 145 mV high |
| The same, Monte Carlo (350 mA in 1 µs and 382 mA in 0.2 µs) | 3.168 / 3.180 V; 3.442 / 3.444 V | 3.0 / 3.6 V | 168 mV low / 158 mV high |
| Burst trains 0.5–50 kHz | as above: no resonance | | |
| Start-up peak; +3V3 when the module's EN rises (released by the Lite's TPS3808; U2's own EN is tied to VIN) | 3.399 V; ≥ 3.220 V | 3.6 V; 3.0 V | 0.20 V; 0.22 V |
| VIN at U2 on a 16 V hot-plug, 0.3–10 m cable (with `input-protect-12v`; MC) | 18.61 / 18.94 V | 32 V operating, 35 V absolute | 13.4 V / 16.4 V |

The Lite's copper, mostly outside this block, costs about 12 mV of dip (L1 → U1 pin 2: 35 mΩ / 10.7 nH). **Not modelled**: the 500 kHz ripple, PFM at light load (the datasheet guarantees VFB in CCM only; at ~60 mA
the part is likely in PFM), spread spectrum. The Lite's first bench test is a scope on +3V3 during continuous Wi-Fi
transmit; it has not been run.

## Current

**Validated by simulation to 350–382 mA bursts on a 45–60 mA base.** The rated limit is set by L1, not U2: L1
(SWPA5040S6R8MT) is 2.5 A rated, 2.9 A saturation (JLC's listing; no datasheet to hand), below U2's IPEAK limit of
2.5–3.1 A, so **in overload or a short L1 saturates before U2 limits**, and the datasheet's ≥ 1.35 × load rule
caps a continuous load at ~1.85 A. Accepted for the Lite (its load is ~0.15 A at 12 V, and F1 in `input-protect-12v`
trips first); a board drawing more, or wanting a clean short-circuit, fits a 6.8 µH part with Isat ≥ 3.1 A.

## What a board using it must do

- **Feed VIN 3.8–32 V and keep transients under 35 V.** The Lite does it with `input-protect-12v`.
- **Give it a ground plane under it** (In1 on the Lite) and **join +3V3 on In2** at the block's via; the module's
  decoupling (C11 22 µF, C12 100 nF) sits at the module, not here.
- Light load runs PFM: if the board has a load that minds ripple, check it on the bench.

## Accepted (block.json `accepted_drc`)

- **R91/R92 and C47/R92 courtyards overlap** (pads 0.50 mm apart): the courtyard margins only; JLC assembles them.
  Accepted in the Lite's audit.

## Review, 2026-11-16 (independent, on the block alone)

NOT CLEAN at first: 1 blocker, 3 should-fix, 5 suggestions. Responses: **B1** U2.4's ground run had stayed with the
board (the cut keeps a track whole, and this one ran past U2.4's own via): the block takes it and its via now, and
`cut.py` fails on any such track unless it is moved in or accepted with a reason (it had only printed this one).
S1 input loop: stated above as a known compromise, fix at the next revision. S2 current: the Current section. S3 the
copper's 12 mV and the figures' scope: corrected. Suggestions: the USB "dropout" claim corrected; EN attributed to the
module; the FB sense path described; `ilim` exposed in model.inc; the datasheet copied to the Lite's sim folder.
