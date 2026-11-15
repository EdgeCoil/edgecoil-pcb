# rs485-thvd1420: findings and what the board must do

Anchor U9. **Copper extent: x −14.10 … 4.87 mm, y −10.15 … 9.62 mm** from U9. Cut from the **wiegand-bridge Lite rev 3**
(board unchanged since ced7f50: DFM audit CLEAN at round 7) by `../sources/wiegand-bridge-lite/cut.py`; see
`buck-ap63200/FINDINGS.md` for how the cut is checked. Copper on F.Cu, In2.Cu and B.Cu with 12 vias (one an escape:
RS485_DE, joined by the board on another layer): **a four-layer board**, clearance 0.15 mm. **JP2 is on the back.**

**Not simulated.** The Lite's SPICE covered the power path only; this block was checked by audit, and has no
`model.inc`. Nothing here has been on a bench yet.

## What is in it

A half-duplex RS-485 / OSDP port at 3.3 V:

- **U9 THVD1420DR** (SOIC-8, C3235215): full fail-safe receiver, so the bus needs **no bias resistors**. Pin 1 RO,
  2 /RE and 3 DE tied (RS485_DE), 4 DI, 6 A, 7 B, 8 VCC. **C37 100 nF** at VCC (1.6 mm on the Lite).
- **D19 SM712** on A/B at the terminal side (+12 / −7 V standoff, asymmetric for RS-485's common-mode range), then
  **R88, R89 10 Ω** (Vishay CRCW0603…HP, pulse-proof, C844519, as TI's reference BOM) between it and the transceiver.
- **R65 4.7k DE pull-down**: receive by default, and through reset. On the Lite DE is the C6's IO20, whose weak
  pull-up is on at reset: DE = 3.3 × 4.7k / (4.7k + R_PU) is 0.31 V at the typical 45k and stays under the
  THVD1420's 0.8 V VIL down to R_PU = 15k (Lite audit round 1).
- **R75 10k RO pull-up**: RO is high-Z while transmitting (/RE tied to DE).
- **R68 120 Ω + JP2** (solder jumper, open; on the back): termination, bridged by hand on the board at the end of
  the line.

Ports: RS485_A, RS485_B (to the terminal), RS485_RO, RS485_DI, RS485_DE (to a UART: the Lite uses the C6's UART1 on
IO18–IO20, so the ROM's boot log on UART0 never reaches the bus), +3V3, GND.

## What a board using it must do

- Put D19's side **at the terminal**; keep the A/B pair together to it.
- **Hold DE low through reset** if its GPIO has a pull-up stronger than ~15k (R65 covers the C6's IO20).
- **JP2 is hand-bridged**: keep the board's other-net copper and pour 0.4 mm from its pads (the Lite's `.kicad_dru`
  rule and audit check), and say in the board's documentation which end of the line bridges it.
- Long lines: ground the far end's GND to the board's (RS-485's common-mode range is −7 … +12 V).

## Accepted (block.json `accepted_drc`)

- **A via 0.175 mm from JP2's pad 1, inside the toolkit's 0.25 mm via-free margin round a hand-soldered back part.**
  It is JP2_A, pad 1's own net, and tented; it is 0.630 mm from pad 2 (RS485_B). A bridge from pad 1 to it changes
  nothing electrically, and the Lite's own hand-solder check (other-net copper and pour 0.4 mm off) passes it.
  **Next revision of the source board: move it out of the margin.**
