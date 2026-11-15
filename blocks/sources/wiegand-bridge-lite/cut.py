# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Cut the wiegand-bridge Lite rev 3 blocks from its committed, reviewed board.

The Lite is not built through the toolkit (it has its own generator, netlist.py + build_pcb.py), so
`blocks cut` (which reads a toolkit gen.py) cannot take it. This does the same with the same
`blocks.cut()`: the parts come from the Lite's netlist.py (nets, LCSC) and its board file (position,
rotation, footprint), and the copper from its frozen routing.json, which holds every track and via on
the board (731 items, checked equal to the board file's copper). Symbols: the board library's (`wb`,
easyeda2kicad) by LCSC number where it has the part, KiCad's stock ones otherwise.

    python3 cut.py <lite hardware/lite dir> <blocks dir>

Each block is cut from what the previous one left, as the toolkit's own cuts are. What those prove by
rebuilding the source board canonically (README, check 1) cannot be done here, since the Lite does not
build through the toolkit; instead this checks that the blocks' copper plus what is left is exactly the
board's copper, and no item is in two blocks.

Left with the board, deliberately: the reset supervisor (U3, C44, R86, C45, SW2), which senses +3V3 at
the far end of the module's branch (U3 at 1.8 mm from U9) and so is placed by the board, not with the
module; and the cells' pull-up supply (D26, R95), 30 mm from the cells.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))
from edgecoil_pcb import blocks  # noqa: E402

SOURCE = "wiegand-bridge Lite rev 3 (EdgeCoil wiegand-bridge, hardware/lite, board as at 23feb1d: audit CLEAN round 7; routed-copper sim ebab2e5)"

LITE_AUDIT = "accepted in the Lite's DFM audit (rounds 2-7; docs/lite.md, audit/lite-c6/dfm3 Verified)"


def overlap(a, b, gap):
    return {"type": "courtyards_overlap", "items": [f"Footprint {a}", f"Footprint {b}"],
            "reason": f"closest pad-to-pad {gap} mm (measured on the Lite, polygon distance): courtyard "
                      f"margins only, assembled by JLC; {LITE_AUDIT}"}


BLOCKS = [
    # name, anchor, refs, extra block.json keys
    ("esp32-c6-wroom-1", "U1",
     "U1 C11 C12 R4 C13 R5 SW1 R90",
     # the nine centre pads join the pours solidly, as route.py sets them (their four vias sit between them)
     {"solid_pads": [["U1", str(n)] for n in range(29, 38)],
      # GPIO ports by the module's own pin names, and every one a board may leave free; IO8 (strap, R90),
      # EN, USB and the supply stay required
      "optional_ports": ["IO0", "IO1", "IO2", "IO3", "IO4", "IO5", "IO6", "IO7", "IO10", "IO11", "IO15",
                         "IO18", "IO19", "IO20", "IO21", "IO22", "IO23", "RXD0", "TXD0"],
      "_rename": {"WG_D0": "IO4", "WG_D1": "IO5", "D0_TX": "IO6", "D1_TX": "IO7", "LED_TX": "IO0", "BEEP_TX": "IO1",
                  "LED_RX": "IO10", "BEEP_RX": "IO11", "RS485_RO": "IO18", "RS485_DI": "IO19", "RS485_DE": "IO20"},
      # the module's pins the Lite leaves free, named, so a board can use them (pad numbers: netlist.py)
      "_pins": {"U1": {"19": "IO21", "20": "IO22", "21": "IO23", "23": "IO15", "24": "RXD0", "25": "TXD0", "26": "IO3"}},
      # R4.1 (EN pull-up) reaches +3V3 on the Lite only through C41.1, U11's bypass cap in wiegand-reader-io,
      # so the cut leaves it unjoined (review, 2026-11-16). The block takes the Lite's own run from its +3V3
      # via over C41.1's place to R4.1 (local mm): on a board with both blocks it is the Lite's copper.
      "_move": [("+3V3", (-12.75, 2.2), (-12.75, 3.125)), ("+3V3", (-12.75, 3.125), (-12.85, 3.425)),
                ("+3V3", (-12.85, 3.425), (-11.5, 3.325))]}),
    ("buck-ap63200", "U2", "U2 R91 R92 C47 C2 C3 L1 C4 C5",
     {"accepted_drc": [overlap("R91", "R92", 0.5), overlap("C47", "R92", 0.5)],
      # U2.4's ground run (route.py buck_ground: the input loop closed on F.Cu) runs via to via past U2.4's own via,
      # so the cut left it whole with the board; both its ends are the block's (review B1)
      "_move": [("GND", (0.95, -1.2), (3.2, -1.2)), ("GND", (2.1, -1.2), None)]}),
    ("input-protect-12v", "D1", "F1 D1 D2 C1",
     # the +VIN stub and via at D1.1 carry +VIN on In2 to the Lite's USB OR-ing diode (D3): the board's join, not
     # the block's (review S4)
     {"_drop": [("+VIN", (0.01, 2.4), (1.305, 2.433)), ("+VIN", (1.407, 2.433), None)]}),
    ("wiegand-reader-io", "U4",
     "U4 C16 U11 C41 D15 D16 "
     "R9 D5 C14 R11 R24 R25 Q3 R10 D6 C15 R12 R26 R27 Q4 "
     "R20 D24 C42 R22 R6 R13 Q1 R21 D25 C43 R23 R7 R14 Q2",
     {"board_joins": {
         "Q4.3": "D1's drive FET drain: on the Lite J3.4 reaches it on its own B.Cu branch (not through D15); the board "
                 "must join it to D1_RAW, the TVS (D15.2) nearest the terminal",
         "D16.1": "the LED wire's TVS: on the Lite J3.5 feeds D16 on F.Cu and the cell on B.Cu (a star at the terminal "
                  "pad); the board must join D16.1 to RDR_LED at the terminal",
         "D16.2": "the BEEP wire's TVS: as D16.1, for RDR_BEEP"},
      "accepted_drc": [overlap(r, d, 0.45) for r, d in (("R24", "D5"), ("R25", "D5"), ("R26", "D6"), ("R27", "D6"),
                                                         ("R6", "D24"), ("R13", "D24"), ("R7", "D25"), ("R14", "D25"))]
      + [overlap("U4", "C16", 0.459), overlap("U11", "C41", 0.259)]}),
    ("rs485-thvd1420", "U9", "U9 R88 R89 C37 R65 R75 R68 JP2 D19",
     {"board_joins": {"R68.1": "the termination's A end: on the Lite it runs from the terminal (J3.7); the board must "
                               "join it to RS485_A on the bus side of R88"},
      # the Lite's .kicad_dru rule hand_smd_pad_pour, as a block rule (references renamed with the block)
      "dru_rules": ['(rule "jp2_hand_pad_pour"\n  (condition "A.Type == \'Pad\' && A.memberOfFootprint(\'JP2\') && B.Type == \'Zone\'")\n  (constraint clearance (min 0.4mm)))'],
      "accepted_drc": [{"type": "items_not_allowed", "items": ["Via [JP2_A]"],
                        "reason": "the toolkit keeps vias 0.25 mm off a hand-soldered back part's pads; this one is "
                                  "0.175 mm from JP2 pad 1, of its own net (JP2_A), tented, and 0.630 mm from pad 2 "
                                  "(RS485_B). Bridging pad 1 to it changes nothing; the Lite's own check (other-net "
                                  "copper and pour 0.4 mm off hand-soldered pads, audit.py section 7) passes it. "
                                  "Next revision: move it out of the margin"}]}),
]

STOCK = {  # LCSC numbers the board library has no symbol for
    "C2071868": "Regulator_Switching:AP63200WU",
    "C19077539": "Device:D_TVS",
    "C36411": "Device:L",
}
MPN = {
    "C5366877": "ESP32-C6-WROOM-1-N8", "C2071868": "AP63200WU-7", "C189211": "TPS3808G30DBVR",
    "C10429": "SN74LVC2G17DBVR", "C3235215": "THVD1420DR", "C32677": "PSM712-LF-T7", "C20917": "AO3400A",
    "C19077422": "MMSZ5231B", "C22466368": "BAT54", "C18199169": "SS56", "C19077539": "SMAJ18CA",
    "C516067": "JK-mSMD050-24", "C36411": "SWPA5040S6R8MT", "C318884": "TS-1187A-B-A-B",
    "C844519": "CRCW060310R0FKEAHP",
}


def wb_symbols(path):
    out = {}
    t = open(path).read()
    for m in re.finditer(r'\n  \(symbol "([^"]+)"(.*?)(?=\n  \(symbol "|\Z)', t, re.S):
        lc = re.search(r'\(property\s+"LCSC Part"\s+"([^"]*)"', m.group(2))
        if lc:
            out[lc.group(1)] = "wb:" + m.group(1)
    return out


def main(lite, root):
    import pcbnew
    sys.path.insert(0, lite)
    import netlist
    board_path = os.path.join(lite, "wiegand-bridge-lite.kicad_pcb")
    board = pcbnew.LoadBoard(board_path)
    allcu = json.load(open(os.path.join(lite, "routing.json")))
    total = len(allcu)
    # The Lite's routing.json marks the copper its generator laid itself (route.py: thermal vias, the buck's
    # power runs, USB, ground links) "locked": that is the toolkit's locked copper (power.items()), and is cut
    # as such, so a lone ground via (the module's centre-pad vias) goes with the part whose pad is nearest.
    routing = [i for i in allcu if not i.get("locked")]
    locked = [i for i in allcu if i.get("locked")]
    wb = wb_symbols(os.path.join(lite, "lib", "wb.kicad_sym"))
    table = {r: (fpk, val, lcsc, pads) for r, fpk, val, lcsc, pads in netlist.PARTS}
    taken = {}
    for name, anchor, refs, extra in BLOCKS:
        refs = refs.split()
        rename = extra.get("_rename", {})
        c = blocks.cut(board_path, routing, set(refs), anchor, locked)
        a0 = board.FindFootprintByReference(anchor).GetPosition()
        def board_pt(p):
            return (round(a0.x + p[0] * 1e6), round(a0.y + p[1] * 1e6))

        def same(i, net, p, q):   # a segment p-q, or a via at p (q None), within 2 um
            near = lambda u, v: abs(u[0] - v[0]) <= 2000 and abs(u[1] - v[1]) <= 2000  # noqa: E731
            if i["net"] != net:
                return False
            if q is None:
                return "via" in i and near(i["via"], board_pt(p))
            return "start" in i and ((near(i["start"], board_pt(p)) and near(i["end"], board_pt(q))) or
                                     (near(i["start"], board_pt(q)) and near(i["end"], board_pt(p))))
        for net, p, q in extra.get("_move", ()):
            found = False
            for pool in (c.rest, c.rest_locked):
                for i in list(pool):
                    if same(i, net, p, q):
                        pool.remove(i)
                        c.block.append(i)
                        found = True
            if not found:
                raise SystemExit(f"{name}: _move {net} {p} {q}: no such item left")
        for net, p, q in extra.get("_drop", ()):
            hit = [i for i in c.block if same(i, net, p, q)]
            if not hit:
                raise SystemExit(f"{name}: _drop {net} {p} {q}: not in the block")
            for i in hit:
                c.block.remove(i)
                (c.rest_locked if i.get("locked") else c.rest).append(i)
        # A track the block needs only part of stays with the board whole, and its part of the block's job is
        # lost (buck-ap63200's U2.4 ground run, found by review after this was only printed): each must be moved
        # into the block (_move) or left with a reason (_split_ok), or the cut fails.
        open_split = [i for i in c.split if i not in c.block and not any(
            same(i, net, p, q) for net, p, q in extra.get("_split_ok", ()))]
        if open_split:
            raise SystemExit(f"{name}: track(s) the block needs only part of, left to the board: "
                             + "; ".join(f"{i['net']} {i['layer']} {i['start']} {i['end']}" for i in open_split)
                             + ": _move them into the block or list them in _split_ok with a reason")
        routing, locked = c.rest, c.rest_locked   # the next block is cut from what is left, as the toolkit's own
        a = board.FindFootprintByReference(anchor).GetPosition()
        rows = []
        for r in refs:
            fpk, val, lcsc, pads = table[r]
            fp = board.FindFootprintByReference(r)
            p = fp.GetPosition()
            if fpk in ("r0603",):
                sym = "Device:R"
            elif fpk.startswith("c0") or fpk == "c1206":
                sym = "Device:C"
            elif fpk == "sj":
                sym = "Jumper:SolderJumper_2_Open"
            else:
                sym = STOCK.get(lcsc) or wb.get(lcsc)
            if not sym:
                raise SystemExit(f"{r}: no symbol for {lcsc}")
            pads = {k: rename.get(v, v) for k, v in pads.items()}
            pads.update(extra.get("_pins", {}).get(r, {}))
            row = {"ref": r, "sym": sym, "fp": ":".join(netlist.FP[fpk]), "value": val, "pins": dict(sorted(pads.items(), key=lambda kv: (len(kv[0]), kv[0]))),
                   "at": [round((p.x - a.x) / 1e6, 6), round((p.y - a.y) / 1e6, 6)],
                   # the toolkit sets rot, then flips a back part left-right (angle -> 180 - angle);
                   # the board file holds the angle after the flip
                   "rot": round((180 - fp.GetOrientationDegrees()) if fp.IsFlipped() else fp.GetOrientationDegrees(), 6) % 360,
                   "mpn": MPN.get(lcsc, ""), "lcsc": lcsc or "", "side": "B" if fp.IsFlipped() else "F"}
            rows.append(row)
        # A via on a port net that the block's own tracks reach on one layer only is where the board
        # joins it on another (as a locked escape track is): on the block alone it dangles.
        def ends_at(i, v):
            return any(abs(i[k][0] - v[0]) < 1000 and abs(i[k][1] - v[1]) < 1000 for k in ("start", "end"))
        marked = []
        for i in c.block:
            if "via" in i and i["net"] in c.ports and i["net"] != "GND":
                layers = {t["layer"] for t in c.block if "start" in t and t["net"] == i["net"] and ends_at(t, i["via"])}
                if len(layers) < 2:
                    i = dict(i, escape=True)
            marked.append(i)
        copper = [dict(i, net=rename.get(i["net"], i["net"])) for i in blocks.to_local(marked, c.anchor)]
        copper.sort(key=lambda i: (i["net"], "via" in i, json.dumps(i)))
        for i in c.block:
            k = json.dumps(i, sort_keys=True)
            if k in taken:
                raise SystemExit(f"{name}: copper item already in {taken[k]}: {k}")
            taken[k] = name
        opt = set(extra.get("optional_ports", ()))
        data = {"name": name, "anchor": anchor, "source": SOURCE,
                "ports": sorted(rename.get(n, n) for n in c.ports if rename.get(n, n) not in opt), "internal": c.internal}
        if any(i.get("layer", "F.Cu") not in ("F.Cu", "B.Cu") for i in copper):
            data["copper_layers"] = 4
        data["local_libs"] = {"wb": "the wiegand-bridge board library (hardware/lib: wb.pretty, wb.kicad_sym; easyeda2kicad); carried in lib/"}
        data["min_clearance"] = 0.15   # the Lite's rules (4 layers, JLC04161H-7628)
        widths = [i["w"] for i in copper if "w" in i]
        if widths:
            data["min_track_width"] = round(min(widths) / 1e6, 4)
        data.update({k: v for k, v in extra.items() if not k.startswith("_")})
        data["parts"], data["copper"] = rows, copper
        os.makedirs(os.path.join(root, name), exist_ok=True)
        blocks.write_json(os.path.join(root, name, "block.json"), data)
        vias = sum(1 for i in copper if "via" in i)
        print(f"{name}: {len(rows)} parts, {len(copper)} copper items ({vias} vias); ports {c.ports}; internal {c.internal}")
    assert len(taken) + len(routing) + len(locked) == total, (len(taken), len(routing), len(locked), total)
    print(f"{len(taken)} of {total} board copper items in blocks; {len(routing) + len(locked)} left to the board")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]))
