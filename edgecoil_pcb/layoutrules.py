# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Each datasheet's layout guidance, checked on the copper.

A part's `layout` rules live in `datasheets.json` beside its constants. Each rule quotes its sheet
(`datasheet verify` finds the quote on the cited page) and carries EdgeCoil's distance limit, because a
sheet says "as close as possible", never a number. The limits were set from first principles before
any board was measured; see each rule's `basis`. Rule types:

  cap_at_pins     a capacitor between the nets of two pins (e.g. VIN and GND), each of its pads within
                  max_mm of the matching pin (pad edge to pad edge)
  gnd_via_at_pin  a GND via (or GND plated hole) within max_mm of each pad of that pin
  parts_near_pin  every part of the given kinds (R, C, L) on that pin's net within max_mm of the pin
  cap_gnd_via     each cap across those pins within near_mm has a GND via within max_mm of its GND pad
  thermal_vias    at least `min` vias inside the pad named (an exposed pad)

Plus one rule from practice, not from a sheet, applied to every current-sense resistor (a resistor
of 0.1 ohm or less): each narrow track (<= 0.3 mm) ending on its pads, a Kelvin tap, must land on the
half of the pad nearer the other pad, out of the current's path. Fault planting moved both taps of a
10 mohm shunt to the outer halves (2026-11-29) and DRC and an audit's value checks passed it.

A board accepts a measured miss in `layout-accept.json` beside its .kicad_pcb:
  [{"at": "U4.8", "rule": "gnd_via_at_pin", "max_mm": 1.5, "reason": "..."}]
which passes that pad only up to max_mm, so a later change that makes it worse fails again.

    python3 -m edgecoil_pcb.layoutrules BOARD.kicad_pcb [-v]
"""
import argparse
import json
import math
import os
import re
import sys

from . import datasheet as ds

SENSE_MAX_W = 0.3   # mm: a track this narrow ending on a shunt pad is a sense tap, not a power run
SHUNT_MAX_OHM = 0.1
KELVIN_TOL = 0.1    # mm: a tap on the pad's centre line (to the routing grid) is not on the current side
RAIL_PADS = 6       # a pin whose net has more pads than this is tied to a rail (a fixed-output part's FB)


def _mm(v):
    import pcbnew
    return pcbnew.ToMM(v)


def _box(p):
    bb = p.GetBoundingBox()
    return _mm(bb.GetLeft()), _mm(bb.GetTop()), _mm(bb.GetRight()), _mm(bb.GetBottom())


def gap(a, b):
    """Edge-to-edge distance between two pads' bounding boxes (0 if they overlap)."""
    ax0, ay0, ax1, ay1 = _box(a)
    bx0, by0, bx1, by1 = _box(b)
    return math.hypot(max(bx0 - ax1, ax0 - bx1, 0), max(by0 - ay1, ay0 - by1, 0))


def _ohms(value):
    m = re.match(r"^\s*([\d.]+)\s*(m|R|r|k|K|)?", value or "")
    if not m:
        return None
    return float(m.group(1)) * {"m": 1e-3, "k": 1e3, "K": 1e3}.get(m.group(2) or "", 1.0)


def load_accept(pcb):
    p = os.path.join(os.path.dirname(os.path.abspath(pcb)), "layout-accept.json")
    if not os.path.exists(p):
        return {}
    out = {}
    for a in json.load(open(p)):
        if not a.get("reason"):
            raise ValueError(f"{p}: {a.get('at')} has no reason")
        out[(a["at"], a["rule"])] = a
    return out


def check(pcb, table=None, accept=None):
    """(failures, notes, rows). rows: (rule, where, measured mm, limit mm)."""
    import pcbnew
    from .gndvia import resolve
    table = table or ds.load()
    accept = load_accept(pcb) if accept is None else accept
    b = pcbnew.LoadBoard(pcb)
    fps = list(b.GetFootprints())
    netpads = {}
    for fp in fps:
        for p in fp.Pads():
            netpads.setdefault(p.GetNetname(), []).append((fp, p))
    vias = [t for t in b.GetTracks() if t.GetClass() == "PCB_VIA"]
    fails, notes, rows = [], [], []

    def judge(rule, where, got, limit, what):
        rows.append((rule, where, got, limit))
        if got <= limit:
            return
        a = accept.get((where, rule))
        msg = f"{where} {rule}: {what} {got:.2f} mm, over {limit:.2f} mm"
        if a and got <= a["max_mm"]:
            notes.append(f"accepted up to {a['max_mm']:.2f} mm: {msg} ({a['reason']})")
        else:
            fails.append(msg + (f" (accepted only up to {a['max_mm']:.2f} mm)" if a else ""))

    covered = 0
    for fp in fps:
        key = resolve(fp, table)
        if not key or not table[key].get("layout"):
            continue
        covered += 1
        ref = fp.GetReference()
        pins = ds.pins(key, table)
        bypad = {}
        for p in fp.Pads():
            bypad.setdefault(p.GetNumber(), []).append(p)

        def pads_of(fn):
            return [q for n in pins.get(fn, []) for q in bypad.get(n, [])]
        for r in table[key]["layout"]:
            kind = r["rule"]
            if kind == "cap_at_pins":
                pa, pb = pads_of(r["pins"][0]), pads_of(r["pins"][1])
                na = {q.GetNetname() for q in pa}
                nb = {q.GetNetname() for q in pb}
                best = math.inf
                for f, q in [x for n in na for x in netpads.get(n, [])]:
                    if not f.GetReference().startswith("C") or f is fp:
                        continue
                    other = [x for x in f.Pads() if x.GetNetname() in nb]
                    if not other:
                        # a capacitor with a series ESR resistor (an LDO's stability network): follow the
                        # cap's other pad through one resistor to the second pin's net
                        mid = [x.GetNetname() for x in f.Pads() if x.GetNetname() not in na]
                        if mid and len(netpads.get(mid[0], [])) == 2:
                            rr = [g for g, y in netpads[mid[0]] if g is not f and g.GetReference().startswith("R")]
                            other = [y for g in rr for y in g.Pads() if y.GetNetname() in nb]
                    if not other:
                        continue
                    d = max(min(gap(q, x) for x in pa), min(gap(o, y) for o in other for y in pb))
                    best = min(best, d)
                judge(kind, f"{ref} {'-'.join(r['pins'])}", best, r["max_mm"],
                      f"nearest capacitor across {'/'.join(r['pins'])} at")
            elif kind == "cap_gnd_via":
                pa, pb = pads_of(r["pins"][0]), pads_of(r["pins"][1])
                na, nb = {q.GetNetname() for q in pa}, {q.GetNetname() for q in pb}
                holes = [v for v in vias if v.GetNetname() in nb]
                for f, q in [x for n in na for x in netpads.get(n, [])]:
                    if not f.GetReference().startswith("C") or min(gap(q, x) for x in pa) > r["near_mm"]:
                        continue
                    for g in [x for x in f.Pads() if x.GetNetname() in nb]:
                        x0, y0, x1, y1 = _box(g)
                        best = math.inf
                        for v in holes:
                            x, y, rad = _mm(v.GetPosition().x), _mm(v.GetPosition().y), _mm(v.GetWidth(pcbnew.F_Cu)) / 2
                            best = min(best, math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)) - rad)
                        judge(kind, f"{f.GetReference()}.{g.GetNumber()}", max(best, 0.0), r["max_mm"],
                              f"{ref}'s {r['pins'][0]} cap: nearest GND via")
            elif kind == "gnd_via_at_pin":
                net = "GND"
                holes = [v for v in vias if v.GetNetname() == net]
                for q in pads_of(r["pin"]):
                    x0, y0, x1, y1 = _box(q)
                    best = math.inf
                    for v in holes:
                        x, y, rad = _mm(v.GetPosition().x), _mm(v.GetPosition().y), _mm(v.GetWidth(pcbnew.F_Cu)) / 2
                        best = min(best, math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)) - rad)
                    for f, h in netpads.get(net, []):
                        if h.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                            best = min(best, gap(q, h))
                    judge(kind, f"{ref}.{q.GetNumber()}", max(best, 0.0), r["max_mm"], "nearest GND via")
            elif kind == "parts_near_pin":
                if r.get("adjustable_only") and table[key].get("fixed_output"):
                    continue   # a fixed-output part's FB is tied to its output: no feedback parts to place
                for q in pads_of(r["pin"]):
                    if len(netpads.get(q.GetNetname(), [])) > RAIL_PADS:
                        notes.append(f"{ref}.{q.GetNumber()} ({r['pin']}) is on {q.GetNetname()}, a rail: parts_near_pin not applied")
                        continue
                    for f, x in netpads.get(q.GetNetname(), []):
                        if f is fp or f.GetReference()[0] not in r.get("kinds", "RCL"):
                            continue
                        judge(kind, f"{ref}.{q.GetNumber()}->{f.GetReference()}", gap(q, x), r["max_mm"],
                              f"{f.GetReference()} on {q.GetNetname()} at")
            elif kind == "thermal_vias":
                for q in bypad.get(r["pad"], []):
                    n = sum(1 for v in vias if q.HitTest(v.GetPosition()))
                    rows.append((kind, f"{ref}.{q.GetNumber()}", n, r["min"]))
                    if n < r["min"]:
                        fails.append(f"{ref}.{q.GetNumber()} thermal_vias: {n} vias in the pad, want {r['min']}")
            else:
                fails.append(f"{key}: unknown layout rule {kind}")

    # practice rule: Kelvin taps on current-sense resistors land on the inner half of each pad
    for fp in fps:
        ref = fp.GetReference()
        if not ref.startswith("R"):
            continue
        ohm = _ohms(fp.GetValue())
        pads = list(fp.Pads())
        if ohm is None or ohm > SHUNT_MAX_OHM or len(pads) != 2:
            continue
        c = [(_mm(p.GetPosition().x), _mm(p.GetPosition().y)) for p in pads]
        for i, p in enumerate(pads):
            me, other = c[i], c[1 - i]
            ax = (other[0] - me[0], other[1] - me[1])
            ln = math.hypot(*ax) or 1.0
            for t in b.GetTracks():
                # a tap: narrow, on the pad's own net and layer, and leaving the pad (not a stub inside it)
                if (t.GetClass() != "PCB_TRACK" or _mm(t.GetWidth()) > SENSE_MAX_W
                        or t.GetNetname() != p.GetNetname() or not p.IsOnLayer(t.GetLayer())):
                    continue
                for end, far in ((t.GetStart(), t.GetEnd()), (t.GetEnd(), t.GetStart())):
                    if not p.HitTest(end) or p.HitTest(far):
                        continue
                    e = (_mm(end.x) - me[0], _mm(end.y) - me[1])
                    toward = (e[0] * ax[0] + e[1] * ax[1]) / ln   # mm from the pad centre toward the other pad
                    rows.append(("kelvin_inner", f"{ref}.{p.GetNumber()}", toward, 0.0))
                    if toward < -KELVIN_TOL:
                        where = f"{ref}.{p.GetNumber()}"
                        fails.append(f"{where} kelvin_inner: the {t.GetNetname()} sense tap lands {-toward:.2f} mm on the "
                                     f"outer half of the pad (in the current path), at ({_mm(end.x):.2f}, {_mm(end.y):.2f})")
    notes.insert(0, f"{covered} part(s) with datasheet layout rules")
    return fails, notes, rows


def main(argv=None):
    ap = argparse.ArgumentParser(prog="edgecoil_pcb.layoutrules", description=__doc__.split("\n\n")[0])
    ap.add_argument("pcb")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args(argv)
    fails, notes, rows = check(a.pcb)
    if a.v:
        for r in rows:
            print(f"  {r[0]:15} {r[1]:22} {r[2]:7.2f}  (limit {r[3]:g})")
    for n in notes:
        print("note:", n)
    for f in fails:
        print("FAIL:", f)
    if not fails:
        print(f"layoutrules: {len(rows)} measurements within their limits")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
