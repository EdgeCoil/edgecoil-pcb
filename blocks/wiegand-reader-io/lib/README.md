# lib: this block's own library parts

The symbols and footprints of the block's parts that KiCad's libraries lack (U4 SN74LVC2G17 C10429, D15 SM712 C32677, D5 MMSZ5231B C19077422, Q3 AO3400A C20917),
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
