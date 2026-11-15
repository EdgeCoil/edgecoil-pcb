# input-protect-12v: findings and what the board must do

Anchor D1. **Copper extent: x −1.62 … 5.46 mm, y −6.90 … 10.95 mm** from D1. Cut from the **wiegand-bridge Lite rev 3**
(board unchanged since ced7f50: DFM audit CLEAN at round 7; routed-copper simulation with Monte Carlo, ebab2e5) by
`../sources/wiegand-bridge-lite/cut.py`; see `buck-ap63200/FINDINGS.md` for how the cut is checked. Copper on F.Cu and
two GND vias (the Lite's +VIN stub and via at D1, which carried +VIN on In2 to its USB diode, stay with the board). It
needs a ground plane under it; it does not itself need four layers.

## What is in it

A terminal-block supply input for **8–16 V**, in this order:

- **F1 JK-mSMD050-24** (1812, C516067): 0.5 A hold / 1 A trip at 25 °C, 24 V, Imax 100 A; resistance 0.15 Ω (Rmin)
  … 1.0 Ω (R1max). **Hold current derates**: 0.45 A at 40 °C, 0.35 A at 60 °C, 0.30 A at 70 °C, 0.23 A at 85 °C. That
  is the block's load budget: at 85 °C and 8 V in, ~0.4 A from a 3.3 V buck. The datasheet gives a trip time only at
  8 A (≤ 0.15 s).
- **D2 SMAJ18CA** (C19077539, bidirectional): 18 V standoff each way, VBR 20.0–22.1 V at 1 mA, clamp 29.2 V at
  13.7 A, 400 W (10/1000 µs), 1 W average, on +VIN_F (internal) **ahead of** D1, so a negative surge meets the TVS
  rather than D1.
- **D1 SS56** (C18199169, 60 V) in series for reverse polarity: a reversed 12 V supply sits under D2's standoff and
  is blocked by D1; a negative surge clamped at −29 V puts at most 45 V across it (the Lite's rev 2 moved from a
  40 V SS34 for this). IFSM 120 A (8.3 ms).
- **C1 10 µF 50 V X5R 1206** (C13585) on +VIN. Its DC-bias curve is ASSUMED in the model (no maker curve to hand).
- Reverse polarity: D1 blocks it, but its leakage hot (10 mA at 60 V and 100 °C) pulls +VIN slightly negative through
  the regulator (the AP63200's VIN minimum is −0.3 V): small, noted.

## Validated (the Lite's sim1 s3 and Monte Carlo, with `buck-ap63200` downstream; copper / lumped)

| What | Worst | Limit | Margin |
|---|---|---|---|
| +VIN at the buck, 16 V hot-plugged, 0.3 / 3 / 10 m cable, F1/caps/TVS corners (fixed) | 18.21 / 18.52 V | 32 V operating (AP63200), 35 V absolute | 13.8 V / 16.8 V |
| The same, Monte Carlo 200 × 8 (cable, F1, caps, TVS drawn) | 18.61 / 18.94 V | 32 / 35 V | 13.4 V / 16.4 V |
| +VIN_F, worst ring | 19.3 V | D2 VBR 20.0 V min | **the TVS never conducts on a plug-in** (the model's TVS sits 0.55 V high, `models.inc`; against the true 20.0 V this still holds) |
| Inrush, short cable from a stiff 16 V supply | 37–40 A for a few µs (F1's 0.15 Ω minimum and the cable) | D1 IFSM 120 A (8.3 ms) | ample; F1 sees µs |

## What a board using it must do

- **Never on a 24 V supply** (common in access control): D2 conducts from 20.0–22.1 V with ~0.52 Ω, so 24 V drives
  several amps (~4 A, ~90 W in D2) until F1 trips, which the datasheet times only at 8 A. D2 is rated 1 W average
  and 400 W for 1 ms: **a 24 V connection likely destroys D2**, which usually fails short and leaves the board dead
  behind a tripped F1. A "24 V" supply's tolerance also exceeds F1's 24 V rating. Say so on the board's
  documentation.
- **Give D1 its copper**: on the Lite `dfm_post.py` pours ~24 mm² of +VIN and ~18 mm² of +VIN_F round D1 (its ratings
  assume ~25 mm²; the bare pads have ~4). Blocks carry no zones, so **the board pours them**. D1 dissipates ~0.2 W at
  F1's 0.5 A hold and ~0.5 W at its 1 A trip (RθJA 60 °C/W on rated copper).
- Put the block **at the terminal**, and the regulator's own input capacitor at the regulator (`buck-ap63200` has C2).
- F1's trip is not modelled; a sustained fault is the fuse's to handle.

## Review, 2026-11-16 (independent, on the block alone)

NOT CLEAN at first: 0 blockers, 5 should-fix, 5 suggestions. Responses: S1 D1's thermal pours: the board's, stated
(blocks carry no zones). S2 F1's derating: given, with the load budget. S3 24 V: the damage stated. S4 the +VIN
escape via was the Lite's USB join: dropped from the block (`_drop` in cut.py). S5 the TVS model's clamp sits 0.55 V
above `bv`: documented in `models.inc` with the mapping (the Lite's results still hold). Suggestions: SS56 fit
comment, F1 trip claim, ratings, reverse leakage, the test stimulus comment: corrected.
