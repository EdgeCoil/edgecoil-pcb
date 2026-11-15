# wiegand-reader-io: findings and what the board must do

Anchor U4. **Copper extent: x −5.44 … 18.07 mm, y −2.30 … 25.69 mm** from U4. Cut from the **wiegand-bridge Lite rev 3**
(board unchanged since ced7f50: DFM audit CLEAN at round 7) by `../sources/wiegand-bridge-lite/cut.py`; see
`buck-ap63200/FINDINGS.md` for how the cut is checked. Copper on F.Cu with 23 vias (21 to GND, two escapes where the
board picks up RDR_LED and RDR_BEEP on another layer); clearance 0.15 mm. It needs a ground plane under it. Reviewed
on its own 2026-11-16 (last section).

**Not transient-simulated, and no `model.inc`.** The cell's DC levels were simulated in ngspice by the Lite's rev 2
reviewers (`audit/lite/dfm3` `parent-sim/wc_pu.py`, `dfm4`: the 0.683 V low bound in all four cases, 2.49 V idle at
−40 °C with 16 µA of leakage); nothing here has been on a bench yet.

## What is in it

Four identical bidirectional line cells (D0, D1, LED, BEEP: four columns, 5.9 mm apart, surge parts nearest the
terminal), and the two Schmitt buffers that read them:

```
wire ──┬── PSM712 (one per pair: D15 on D0/D1, D16 on LED/BEEP) ── GND
       ├── AO3400A drain      gate ← 100 Ω ← GPIO (drive)      4.7k gate → GND
       └── 1k ──┬── MMSZ5231B 5.1 V zener ── GND
                ├── 100 pF ── GND
                ├── 22k ── +3V3_PU
                └── SN74LVC2G17 Schmitt buffer (U4: D0/D1, U11: LED/BEEP) ── GPIO (sense)
```

- **Ports**: the raw wires (D0_RAW, D1_RAW, RDR_LED, RDR_BEEP) to the terminal; drive GPIOs (D0_TX … BEEP_TX);
  sense GPIOs (WG_D0, WG_D1, LED_RX, BEEP_RX); +3V3 (the buffers, C16/C41 100 nF at their pins); **+3V3_PU**, the
  pull-ups' supply.
- **Reader mode**: the reader pulls D0/D1 low, read on the buffers; the board drives LED/BEEP low. **Emulation mode**
  (the board stands in for a reader at a controller): the board pulses D0/D1 and reads LED/BEEP. The drive FET sits on
  the raw wire, before the 1k, so it sinks whatever pull-up the far end has. **The board hears its own pulses.**
- **D15/D16 are ProTek PSM712-LF-T7** (C32677): 12 V standoff on one side, 7 V on the other, breakdown ≥ 13.3 V,
  clamp 19 V at 1 A, leakage 1 µA (12 V side) / 20 µA (7 V side). A surge part, not a limiter for a wire held high.
  The AO3400A also meets negative surges first: its body diode conducts before the PSM712's −7 V side.

## The figures it rests on, for a +3V3 of 3.22–3.39 V (the Lite rev 3's buck, guaranteed)

- **A reader must pull a line to 0.65 V or lower at the terminal** (at about 0.14 mA), and so must a controller's
  LED/BEEP outputs in emulation mode. The buffer node is the line's low plus 1/23 of the difference to the rail; the
  74LVC2G17's low threshold can be 0.8 V (TI SCES381N); with the rail at its highest and no drop in the pull-up
  diode the bound is (0.8 × 23 − 3.39) / 22 = **0.682 V** (rev 2's 3.36 V rail gave 0.684 V). Open-collector and
  open-drain readers meet it.
- **Idle-high against leakage**: datasheet maxima on a node add to ~12 µA at 25 °C (LVC input 5 µA, MMSZ5231B 5 µA,
  AO3400A 1 µA, PSM712 1 µA; 16 µA with the AO3400A's 55 °C figure). Caveats: the zener's 5 µA is specified at 2 V
  while the node idles at 2.5–3.0 V, and no hot figure exists for the zener or the PSM712. The 22k pull-up leaves room
  for ~31–38 µA (simulated 2.49 V at −40 °C with 16 µA, rev 2), against VT+ ≈ 2.16 V at a 3.22 V supply.
- **Cable**: with no pull-ups at the far end the line rises through 23 kΩ (~15 µs on the board alone). With 16 µA
  leakage: ~20 nF of cable for 1 ms between pulses, ~4 nF for 200 µs, ~2 nF for 100 µs (about 150 / 30 / 15 m of
  130 pF/m cable). A reader with its own pull-ups (most have 1k–10k to 5 V) is not limited by this.
- **The drive FET's gate through reset** (honest margin, review S2): a GPIO with a pull-up during reset (the C6's
  IO6/MTCK, ~45k typical, no minimum published) puts 0.31 V on the gate at 45k and 0.63–0.645 V at 20k, against the
  AO3400A's 0.65 V minimum threshold, which is specified at 25 °C and 250 µA and falls ~3 mV/°C (≈ 0.45 V at 85 °C).
  At 45k that is ~0.14 V of hot margin; **at 20k it is none**: the FET can sink more than the 22k pull-up supplies
  and hold the line low, the Lite's round-1 failure. The 4.7k pull-downs are right only for drive pins with no
  reset-time pull-up, or one of ~45k or more. **For reuse, 1k pull-downs** would cover a 20k pull-up (0.16 V on the
  gate) at 3.3 mA per driven gate: the next revision of the source.

## What a board using it must do

- **Make the terminal joins the block leaves open** (block.json `board_joins`, checked by selftest): **Q4.3** (D1's
  FET drain) to D1_RAW, and **D16.1 / D16.2** to RDR_LED / RDR_BEEP, each with the PSM712 nearest the terminal pin.
  On the Lite the four cells are not joined alike: D0 passes D15 inside the block, D1's FET drain is fed from J3 on
  its own B.Cu branch, and LED/BEEP star at the terminal pad (D16 on F.Cu, the cells on B.Cu through the escape vias).
  A block drawn from scratch would enter each wire through its TVS pad: next revision.
- **Feed +3V3_PU** at 2.8–3.39 V (+3V3 less a Schottky drop): **from +3V3 through a diode that cannot sink** (the
  Lite: D26 BAT54) so a powered reader cannot back-feed a dead +3V3 through each 1k + 22k, **and hold it down with a
  4.7k to GND** (the Lite: R95), since the diode cannot sink and a reader's 5 V pull-ups would otherwise lift the rail
  to ~4.9 V. Where no powered reader can be attached to an unpowered board, +3V3_PU may simply be +3V3. Neither part is
  in the block (30 mm away on the Lite).
- **Give C41 (U11's bypass) a ground via**: its return on the Lite went 2.4 mm to a via it shared with the module
  block's C13; in the block its ground is the F.Cu pour alone.
- **Hold the drive GPIOs low through reset** if they have pull-ups (above).
- **Never let a door build send frames**: the cells let the board act as a reader. The Lite keeps emulation in a
  bench-only firmware package.

## Accepted (block.json `accepted_drc`)

- **Ten courtyard overlaps**: each cell's gate resistors against its zener (R24/R25 on D5, R26/R27 on D6, R6/R13 on
  D24, R7/R14 on D25; pads 0.45 mm apart), U4/C16 (0.459 mm) and U11/C41 (0.259 mm, the closest: ≥ 0.25 mm, the
  Lite's pad-gap rule). Courtyard margins only; JLC assembles them. Accepted in the Lite's audit.

## Review, 2026-11-16 (independent, on the block alone)

NOT CLEAN at first: 0 blockers, 6 should-fix, 2 suggestions. Responses: S1 terminal joins: declared in `board_joins`
(now machine-checked) and stated above; rework to enter through each TVS is the next revision. S2 gate pull-down
margin: the claim corrected (above); 1k is the next revision, and raised for the Lite itself (a value change only).
S3 simulation statement and figures: corrected to rev 3's rail and the rev 2 simulations, caveats restored. S4 C41's
ground: stated. S5 part number: PSM712-LF-T7 (cut.py's table fixed). S6 extent: recomputed (the locked +3V3 escape
it counted now belongs to `esp32-c6-wroom-1`, which feeds R4 by it). G1, G2: stated above.
