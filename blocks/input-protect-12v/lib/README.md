# lib: this block's own library parts

The symbols and footprints of the block's parts that KiCad's libraries lack (F1 0.5A 24V C516067, D1 SS56 C18199169, D2 SMAJ18CA C19077539),
library nickname `wb`. They are LCSC/EasyEDA's own, converted with easyeda2kicad, as the wiegand-bridge
uses them, so that JLC's placement matches pad for pad. Third-party: not covered by the block's
CERN-OHL-S-2.0 licence, and their terms of reuse have not yet been reviewed.

Footprints copied byte for byte from the wiegand-bridge library (`hardware/lib/wb.pretty`, at c255b91).
The symbols are that library's `wb.kicad_sym` (easyeda2kicad's older format) saved in KiCad 9's format
by `kicad-cli sym upgrade`, then copied by
`python3 -m edgecoil_pcb.blocks bundle <block dir> wb=<upgraded library dir>`, which also writes
SHA256SUMS (checked in CI). `bundle --check` compares the copy with a board library. Never edit these
files here: change the board's library, then re-bundle.

A board may use this copy (`local_libs={"wb": ("<path to this lib>", "")}`) or its own
(`parts(libs={"wb": "mylib"})`).
