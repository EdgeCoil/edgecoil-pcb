# wiegand-reader-io: findings and what the board must do

Anchor U4. **Copper extent: x −5.44 … 18.07 mm, y −2.30 … 25.69 mm** from U4. Cut from the **wiegand-bridge Lite rev 3**
(board unchanged since ced7f50: DFM audit CLEAN at round 7) by `../sources/wiegand-bridge-lite/cut.py`; see
`buck-ap63200/FINDINGS.md` for how the cut is checked. Copper on F.Cu with 23 vias (21 to GND, two escapes where the
board picks up RDR_LED and RDR_BEEP on another layer) and one locked +3V3 escape; clearance 0.15 mm. It needs a ground
plane under it.

**Not simulated.** The Lite's SPICE covered the power path only; this block was designed and checked by the
arithmetic below and by four audit rounds, and has **no `model.inc`**. Nothing here has been on a bench yet.

## What is in it

Four identical bidirectional line cells (D0, D1, LED, BEEP: four columns, 5.9 mm apart, surge parts at the bottom
nearest the terminal), and the two Schmitt buffers that read them:

```
wire ──┬── SM712 (one per pair: D15 on D0/D1, D16 on LED/BEEP) ── GND
       ├── AO3400A drain      gate ← 100 Ω ← GPIO (drive)      4.7k gate → GND
       └── 1k ──┬── MMSZ5231B 5.1 V zener ── GND
                ├── 100 pF ── GND
                ├── 22k ── +3V3_PU
                └── SN74LVC2G17 Schmitt buffer (U4: D0/D1, U11: LED/BEEP) ── GPIO (sense)
```

- **Ports**: the raw wires (D0_RAW, D1_RAW, RDR_LED, RDR_BEEP) to the terminal; drive GPIOs (D0_TX … BEEP_TX);
  sense GPIOs (WG_D0, WG_D1, LED_RX, BEEP_RX); +3V3 (the buffers, with C16/C41 100 nF at their pins); **+3V3_PU**,
  the pull-ups' supply.
- **Reader mode**: the reader pulls D0/D1 low, read on the buffers; the board drives LED/BEEP low. **Emulation mode**
  (the board stands in for a reader at a controller): the board pulses D0/D1, reads LED/BEEP. The drive FET sits on
  the raw wire, before the 1k, so it sinks whatever pull-up the far end has. **The board hears its own pulses.**
- AO3400A (on at 3.3 V; a 2N7002, specified at a 5 V gate, sank only ~15–20 mA at 3.3 V). **Gate pull-downs 4.7k**:
  a pin pulled up through reset (the C6's IO6/MTCK, ~45k) puts 0.31 V on the gate at 45k and 0.63 V at 20k, under the
  AO3400A's 0.65 V minimum threshold; 100k let 2.3 V through and held D0 low at every boot (Lite audit round 1).
- SM712: 12 V standoff, breaks down from ~13 V (clamp 19 V at 1 A): a surge part, not a limiter for a wire held high.

## The figures it rests on (the Lite's design notes, audit rounds 2–10)

- **A reader must pull a line to 0.65 V or lower at the terminal** (at about 0.14 mA), and so must a controller's
  LED/BEEP outputs in emulation mode. The buffer node is the line's low plus 1/23 of the difference to the rail; the
  74LVC2G17's low threshold can be 0.8 V; with the rail at its highest (3.36 V, no drop in the pull-up diode) the bound
  is (0.8 × 23 − 3.36) / 22 = 0.684 V. Open-collector and open-drain readers meet it.
- **Idle-high against leakage**: datasheet maxima on a node add to ~12 µA at 25 °C (16 µA with the AO3400A at 55 °C);
  the 22k pull-up leaves room for ~31–38 µA (2.49 V at −40 °C with 16 µA, against VT+ ~2.18 V at a 3.24 V supply).
- **Cable**: with no pull-ups at the far end the line rises through 23 kΩ (~15 µs on the board alone). With 16 µA
  leakage: ~20 nF of cable for 1 ms between pulses, ~4 nF for 200 µs, ~2 nF for 100 µs (about 150 / 30 / 15 m of
  130 pF/m cable). A reader with its own pull-ups (most have 1k–10k to 5 V) is not limited by this.

## What a board using it must do

- **Feed +3V3_PU from +3V3 through a diode that cannot sink** (the Lite: D26 BAT54), **with a 4.7k to GND** on it
  (R95): otherwise a powered reader's own 5 V pull-ups back-feed a dead +3V3 through each 1k + 22k, and lift the
  pull-up rail to ~4.9 V. Neither part is in the block (they sit 30 mm away on the Lite).
- **Hold the drive GPIOs low through reset** if they have pull-ups (the 4.7k gate pull-downs cover a ~20k one).
- **Never let a door build send frames**: the cells make the board able to act as a reader. The Lite keeps
  emulation in a bench-only firmware package.
- Put the block's bottom row (D15, D16) **at the terminal**.

## Accepted (block.json `accepted_drc`)

- **Ten courtyard overlaps**: each cell's gate resistors against its zener (R24/R25 on D5, R26/R27 on D6, R6/R13 on
  D24, R7/R14 on D25; pads 0.45 mm apart), U4/C16 (0.459 mm) and U11/C41 (0.259 mm, the closest: ≥ 0.25 mm, the
  Lite's pad-gap rule). Courtyard margins only; JLC assembles them. Accepted in the Lite's audit.
