# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Every switching regulator's hot loop returns to ground through a via AT each ground pad.

The fast current loop of a buck (input capacitor -> VIN -> high-side switch -> GND -> back to the
capacitor), a boost's output loop, and both of a buck-boost's, must be short, so each datasheet's layout
section puts a ground via at the capacitor's ground pad and at the IC's ground pin. A dual boost + inverting converter (role
`boost-inverter`, the TPS65131 class) has three: the inverter's input (INN), the boost's output (VPOS) and
the inverter's output through its catch diode (VNEG). Take those vias away
and the board still passes DRC, ERC and parity: the pads stay connected through the pour, only by a
longer and more inductive path. Two audits in a row missed exactly that, so this check measures it.

For each IC that drives an inductor (a pad on a small net shared with an L*), the part's role and pins
come from `datasheets.json`; an inductor-driving IC with no entry is itself a failure (add one). Then:
  - each of the IC's pads on GND, and
  - the GND pad of each capacitor between the hot net (buck: VIN; boost: VOUT, or the catch diode's
    output; buck-boost: both) and GND within LOOP mm of the IC
must have a GND via (or GND plated hole) within MAX_GAP mm, pad edge to via edge. A role `controller`
(external FETs) is reported as not checked: its hot loop runs through parts this check doesn't model.

    python3 -m edgecoil_pcb.gndvia BOARD.kicad_pcb [--accept REF.PAD=reason ...] [--max-gap MM] [-v]

A board accepts a pad only with a reason, as the audit's ACCEPTED list does. Exit 1 on any failure.
"""
import argparse
import math
import sys

from . import datasheet as ds

MAX_GAP = 1.0   # mm, pad edge to via edge: one via (0.6 mm) and its clearance, i.e. a via AT the pad
LOOP = 8.0      # mm, IC centre to capacitor centre: the caps that can be in the hot loop
SW_NET_MAX = 6  # pads: a switch node is a small net (IC pins, inductor, bootstrap cap, catch diode)
# each switching role's hot-loop pins (the nets whose capacitors to GND carry the switched current)
HOT = {"buck": ["VIN"], "boost": ["VOUT"], "buck-boost": ["VIN", "VOUT"], "boost-inverter": ["INN", "VPOS", "VNEG"]}
SWITCHERS = tuple(HOT)


def _mm(v):
    import pcbnew
    return pcbnew.ToMM(v)


def resolve(fp, table):
    """The table key for a footprint: its MPN field, else an entry whose aliases name its MPN or value."""
    mpn = fp.GetFieldText("MPN") if fp.HasFieldByName("MPN") else ""
    if mpn in table:
        return mpn
    # A reel or tape suffix after "/" (TI's "INA137UA/2K5", "PGA2310UA/1K") names the same part.
    if "/" in mpn and mpn.split("/")[0] in table:
        return mpn.split("/")[0]
    for k, e in table.items():
        if mpn and mpn in e.get("aliases", []) or fp.GetValue() in e.get("aliases", []):
            return k
    return None


def _gap(pad, holes):
    bb = pad.GetBoundingBox()
    x0, y0, x1, y1 = _mm(bb.GetLeft()), _mm(bb.GetTop()), _mm(bb.GetRight()), _mm(bb.GetBottom())
    best = (math.inf, None)
    for x, y, r in holes:
        d = math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)) - r
        best = min(best, (d, (x, y)))
    return best


def check(pcb, accept=None, max_gap=MAX_GAP, table=None, gnd="GND"):
    """(failures, notes, measured rows). Each row: (ref.pad, gap mm, what)."""
    import pcbnew
    table = table or ds.load()
    accept = accept or {}
    b = pcbnew.LoadBoard(pcb)
    fps = list(b.GetFootprints())
    netpads = {}
    for fp in fps:
        for p in fp.Pads():
            netpads.setdefault(p.GetNetname(), []).append((fp, p))
    holes = [(_mm(t.GetPosition().x), _mm(t.GetPosition().y), _mm(t.GetWidth(pcbnew.F_Cu)) / 2)
             for t in b.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetname() == gnd]
    holes += [(_mm(p.GetPosition().x), _mm(p.GetPosition().y), _mm(min(p.GetSize().x, p.GetSize().y)) / 2)
              for fp, p in netpads.get(gnd, []) if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
    fails, notes, rows = [], [], []

    def need(fp, p, what):
        tag = f"{fp.GetReference()}.{p.GetNumber()}"
        g, at = _gap(p, holes)
        rows.append((tag, g, what))
        if g > max_gap:
            msg = (f"{tag} ({what}): nearest GND via {g:.2f} mm from the pad"
                   + (f" at ({at[0]:.2f}, {at[1]:.2f})" if at else "") + f", over {max_gap:.2f} mm")
            if tag in accept:
                notes.append(f"accepted: {msg}: {accept[tag]}")
            else:
                fails.append(msg)

    for fp in fps:
        ref = fp.GetReference()
        if not ref.startswith("U"):
            continue
        sw = [p for p in fp.Pads() if p.GetNetname() and p.GetNetname() != gnd
              and len(netpads[p.GetNetname()]) <= SW_NET_MAX
              and any(f.GetReference().startswith("L") for f, _ in netpads[p.GetNetname()])]
        if not sw:
            continue
        key = resolve(fp, table)
        if key is None:
            fails.append(f"{ref} ({fp.GetValue()}) drives an inductor from pad {sw[0].GetNumber()} "
                         f"({sw[0].GetNetname()}) but has no datasheets.json entry: add its role and pins")
            continue
        role = table[key].get("role", "")
        if role == "controller":
            notes.append(f"{ref} {key}: controller with external FETs, hot loop not checked here")
            continue
        if role not in HOT:
            fails.append(f"{ref} {key}: drives an inductor but its table role is '{role}'")
            continue
        pins = ds.pins(key, table)
        bypad = {p.GetNumber(): p for p in fp.Pads()}
        hot = set()
        fns = HOT[role]
        for fn in fns:
            for n in pins.get(fn, []):
                if n in bypad:
                    hot.add(bypad[n].GetNetname())
        if role == "boost" and not pins.get("VOUT"):   # asynchronous: the catch diode's output
            for p in sw:
                for f, q in netpads[p.GetNetname()]:
                    if f.GetReference().startswith("D"):
                        hot |= {r.GetNetname() for r in f.Pads() if r.GetNetname() != p.GetNetname()}
        hot.discard(gnd)
        hot.discard("")
        for p in fp.Pads():
            if p.GetNetname() == gnd and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                need(fp, p, f"{key} ground pin")
        cx, cy = _mm(fp.GetPosition().x), _mm(fp.GetPosition().y)
        caps = []
        for net in sorted(hot):
            for f, q in netpads.get(net, []):
                if not f.GetReference().startswith("C") or f in caps:
                    continue
                if not any(r.GetNetname() == gnd for r in f.Pads()):
                    continue
                if math.hypot(_mm(f.GetPosition().x) - cx, _mm(f.GetPosition().y) - cy) <= LOOP:
                    caps.append(f)
                    for r in f.Pads():
                        if r.GetNetname() == gnd:
                            need(f, r, f"{ref} hot-loop cap on {net}")
        if not caps:
            fails.append(f"{ref} {key}: no capacitor from {', '.join(sorted(hot)) or '(no hot net found)'} "
                         f"to GND within {LOOP:g} mm")
    return fails, notes, rows


def main(argv=None):
    ap = argparse.ArgumentParser(prog="edgecoil_pcb.gndvia", description=__doc__.split("\n\n")[0])
    ap.add_argument("pcb")
    ap.add_argument("--accept", action="append", default=[], metavar="REF.PAD=reason")
    ap.add_argument("--max-gap", type=float, default=MAX_GAP)
    ap.add_argument("-v", action="store_true", help="print every pad measured")
    a = ap.parse_args(argv)
    acc = {}
    for s in a.accept:
        k, _, why = s.partition("=")
        if not why.strip():
            ap.error(f"--accept {k} needs a reason")
        acc[k] = why.strip()
    fails, notes, rows = check(a.pcb, acc, a.max_gap)
    if a.v:
        for tag, g, what in rows:
            print(f"  {g:6.2f} mm  {tag}  {what}")
    for n in notes:
        print("note:", n)
    for f in fails:
        print("FAIL:", f)
    if not fails:
        print(f"gndvia: {len(rows)} hot-loop ground pads, each with a GND via within {a.max_gap:g} mm" if rows
              else "gndvia: no switching regulator on this board")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
