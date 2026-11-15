# input-protect-12v: findings and what the board must do

Anchor D1. **Copper extent: x −1.62 … 5.46 mm, y −6.90 … 10.95 mm** from D1. Cut from the **wiegand-bridge Lite rev 3**
(board unchanged since ced7f50: DFM audit CLEAN at round 7; routed-copper simulation with Monte Carlo, ebab2e5) by
`../sources/wiegand-bridge-lite/cut.py`; see `buck-ap63200/FINDINGS.md` for how the cut is checked. Copper on F.Cu,
two GND vias and one +VIN via (an escape: the board joins +VIN on another layer there). It needs a ground plane under
it; it does not itself need four layers.

## What is in it

A terminal-block supply input for **8–16 V**, in this order:

- **F1 JK-mSMD050-24** (1812, C516067): 0.5 A hold / 1 A trip, 24 V; resistance 0.15 Ω (Rmin) … 1.0 Ω (R1max).
- **D2 SMAJ18CA** (C19077539, bidirectional): 18 V standoff each way, VBR 20.0–22.1 V at 1 mA, clamp 29.2 V at
  13.7 A (10/1000 µs), on +VIN_F (internal) **ahead of** D1, so a negative surge meets the TVS rather than D1.
- **D1 SS56** (C18199169, 60 V) in series for reverse polarity: a reversed 12 V supply sits under D2's standoff and
  is blocked by D1; a negative surge clamped at −29 V puts at most 45 V across it (the Lite's rev 2 moved from a
  40 V SS34 for this). IFSM 120 A (8.3 ms).
- **C1 10 µF 50 V X5R 1206** (C13585) on +VIN. Its DC-bias curve is ASSUMED in the model (no maker curve to hand).

## Validated (the Lite's sim1 s3 and Monte Carlo, with `buck-ap63200` downstream; copper / lumped)

| What | Worst | Limit | Margin |
|---|---|---|---|
| +VIN at the buck, 16 V hot-plugged, 0.3 / 3 / 10 m cable, F1/caps/TVS corners (fixed) | 18.21 / 18.52 V | 32 V operating (AP63200), 35 V absolute | 13.8 V / 16.8 V |
| The same, Monte Carlo 200 × 8 (cable, F1, caps, TVS drawn) | 18.61 / 18.94 V | 32 / 35 V | 13.4 V / 16.4 V |
| +VIN_F, worst ring | 19.3 V | D2 VBR 20.0 V min | **the TVS never conducts on a plug-in** |
| Inrush, short cable from a stiff 16 V supply | 37–40 A for a few µs (F1's 0.15 Ω minimum and the cable) | D1 IFSM 120 A (8.3 ms) | ample; F1 sees µs |

## What a board using it must do

- **Never on a 24 V supply** (common in access control): D2 conducts from about 20 V and F1 is rated 24 V, so a 24 V
  supply heats D2 until F1 trips and can then exceed F1's rating. Say so on the board's documentation.
- Put the block **at the terminal**, and the regulator's own input capacitor at the regulator (`buck-ap63200` has C2).
- F1's trip (seconds at 1 A) is not modelled; a sustained fault is the fuse's to handle.
