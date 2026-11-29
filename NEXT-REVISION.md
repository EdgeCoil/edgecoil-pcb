# Next revision: toolkit and block findings

Found on 2026-11-29 by running the design checks across every EdgeCoil board.

## Blocks

Fix each block from a reviewed board, then re-cut it (`edgecoil_pcb.blocks.cut`).

- [ ] **`ldo-ldl1117`:** U5's VIN cap is 5.49 mm from its pins and its VOUT cap (C4 with its ESR
  resistor) 7.29 mm, against the 2.0 mm limit. Source: LDL1117 DocID030319 p10, "The input/output
  capacitors should be placed as close as possible to the relative pins." The cec-bridge (6.23 / 2.21 mm)
  and room-sensor (5.49 / 4.31 mm) inherit it.
- [ ] **`efuse-tps25947`:** U4's IN cap is at 2.13 mm and its GND-pin via at 1.39 mm (limits 2.0 and
  1.0). The date-label-printer inherits both, accepted for rev B.1 at those values.

## Checks

- [ ] **Routed power-net width check.** The fault-planting run thinned power nets to 0.2 mm and every
  check passed them, on every board.
- [ ] **Thermal-via rules.** Removing the vias in matrix-clock U1's (LM5177) exposed pad survives every
  check. Add `thermal_vias` rules where a sheet gives a count.
- [ ] **TP4054 has no checkable entry.** Its sheet's pin table and float-voltage row don't extract as
  separate tokens. Find an English edition or the maker's own PDF.
- [ ] **`cap_at_pins` uses only the numbered pin.** On a SOT-223, the VOUT tab (pad 4) is not counted,
  so a cap near the tab reads farther than it is. Add the tab to the part's pins.
- [ ] **Not in `datasheets.json` yet:** ESP32-S3/H2 module decoupling, the TPD/SRV ESD arrays (their
  layout rule: close to the connector), SP3485 and DW01A. The bring-up checklists list these as
  "check by hand".
