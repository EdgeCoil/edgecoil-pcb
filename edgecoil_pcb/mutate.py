# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Fault planting, automated: plant layout faults in copies of a board and see which check catches each.

Two hand-run rounds (2026-11) showed the pattern: a fault that leaves every net connected passes ERC,
DRC and parity, and audits miss most of them. Each operator below plants one such fault class in a
copy of the board, refills the pours, and runs every check: KiCad DRC (against the board's own
violation count), `gndvia`, `layoutrules`. A fault no check catches is a SURVIVOR: the next check to
write, or a class accepted with a reason. The score is the record of what the tools cover.

Operators (each applied to up to N sites on the board):
  drop_hot_vias    remove the GND vias at a switcher's ground pin and hot-loop caps (planted fault G2)
  drop_gnd_pin_via remove the GND via(s) at any IC ground pin a layout rule names (G6)
  kelvin_outer     move a current-sense tap to the outer half of its shunt pad (G4)
  thin_power       narrow every track of one power net to 0.2 mm
  drop_epad_vias   remove the vias inside an exposed pad
Removing a via also removes the track stubs that ended on it, as a fault planter would, so DRC sees
no dangling end; DRC still catches what a refill leaves starved.

    python3 -m edgecoil_pcb.mutate BOARD.kicad_pcb [--sites N] [--out REPORT.txt]

Heavy (one DRC per mutant): run it once per audit round, not in every build.
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

from . import datasheet as ds, gndvia

HERE = os.path.dirname(os.path.abspath(__file__))


def _mm(v):
    import pcbnew
    return pcbnew.ToMM(v)


def _nm(v):
    import pcbnew
    return pcbnew.FromMM(v)


def drc_count(pcb):
    rpt = pcb + ".drc.json"
    subprocess.run(["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", rpt, pcb],
                   capture_output=True)
    try:
        d = json.load(open(rpt))
    except (OSError, ValueError):
        return 10 ** 6
    return len(d.get("violations", [])) + len(d.get("unconnected_items", []))


def _gnd_vias_near(b, pads, r_mm):
    """GND vias whose edge is within r_mm of any of these pads' edges."""
    import pcbnew
    out = []
    for t in b.GetTracks():
        if t.GetClass() != "PCB_VIA" or t.GetNetname() != "GND":
            continue
        x, y, rad = _mm(t.GetPosition().x), _mm(t.GetPosition().y), _mm(t.GetWidth(pcbnew.F_Cu)) / 2
        for p in pads:
            bb = p.GetBoundingBox()
            x0, y0, x1, y1 = _mm(bb.GetLeft()), _mm(bb.GetTop()), _mm(bb.GetRight()), _mm(bb.GetBottom())
            if math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)) - rad < r_mm:
                out.append(t)
                break
    return out


def _remove_vias(b, vias):
    """Remove vias and every track whose end sat on one (repeat while stubs dangle)."""
    pts = {(v.GetPosition().x, v.GetPosition().y) for v in vias}
    stubs = [t for t in b.GetTracks() if t.GetClass() == "PCB_TRACK" and t.GetNetname() == "GND"
             and ((t.GetStart().x, t.GetStart().y) in pts or (t.GetEnd().x, t.GetEnd().y) in pts)]
    for item in list(vias) + stubs:
        b.Delete(item)   # Delete, not Remove: a removed-but-owned item crashed a later zone fill in CI


def sites(b, table):
    """[(operator, label, apply(board))]: every fault this board can host."""
    import pcbnew
    from .gndvia import resolve, SW_NET_MAX
    out = []
    netpads = {}
    for fp in b.GetFootprints():
        for p in fp.Pads():
            netpads.setdefault(p.GetNetname(), []).append((fp, p))
    for fp in b.GetFootprints():
        key = resolve(fp, table)
        ref = fp.GetReference()
        if not key:
            continue
        e = table[key]
        gpads = [p for p in fp.Pads() if p.GetNetname() == "GND" and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD]
        if e.get("role") in gndvia.HOT:
            pins = ds.pins(key, table)
            hot = {p.GetNetname() for p in fp.Pads() if p.GetNumber() in sum((pins.get(f, []) for f in gndvia.HOT[e["role"]]), [])}
            caps = [q for n in hot for f, q in netpads.get(n, []) if f.GetReference().startswith("C")]
            capg = [r for f in {q.GetParentFootprint().GetReference(): q.GetParentFootprint() for q in caps}.values()
                    for r in f.Pads() if r.GetNetname() == "GND"
                    and math.hypot(_mm(f.GetPosition().x - fp.GetPosition().x), _mm(f.GetPosition().y - fp.GetPosition().y)) < 8]
            targets = [(p.GetParentFootprint().GetReference(), p.GetNumber()) for p in gpads + capg]
            out.append(("drop_hot_vias", f"{ref} {key}", lambda bb, t=targets: _drop_at(bb, t)))
        if any(r["rule"] == "gnd_via_at_pin" for r in e.get("layout", [])):
            t = [(ref, p.GetNumber()) for p in gpads]
            out.append(("drop_gnd_pin_via", f"{ref} {key} GND pin", lambda bb, t=t: _drop_at(bb, t)))
        ep = [p for p in fp.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD
              and _mm(p.GetSize().x) * _mm(p.GetSize().y) > 2.0 and len(list(fp.Pads())) > 4]
        # One site per pad number: an exposed pad drawn as two pads (a copper pad and a paste pad, both "25" on the
        # TPS65131) was two sites, which spent the --sites cap twice (line-tap DFM round 2: U5.9 dropped out).
        for num in dict.fromkeys(p.GetNumber() for p in ep):
            out.append(("drop_epad_vias", f"{ref}.{num}", lambda bb, r=ref, n=num: _drop_epad(bb, r, n)))
    from .layoutrules import _ohms, SHUNT_MAX_OHM, SENSE_MAX_W
    for fp in b.GetFootprints():
        if fp.GetReference().startswith("R") and (_ohms(fp.GetValue()) or 1) <= SHUNT_MAX_OHM and len(list(fp.Pads())) == 2:
            out.append(("kelvin_outer", fp.GetReference(), lambda bb, r=fp.GetReference(): _kelvin_outer(bb, r)))
    seen = set()
    for t in b.GetTracks():
        n = t.GetNetname()
        if (t.GetClass() == "PCB_TRACK" and _mm(t.GetWidth()) >= 0.8 and n not in seen and n != "GND"
                and len(netpads.get(n, [])) <= 40):
            seen.add(n)
            out.append(("thin_power", n, lambda bb, n=n: _thin(bb, n)))
    return out


def _drop_at(b, targets):
    pads = [p for r, n in targets for p in b.FindFootprintByReference(r).Pads() if p.GetNumber() == n]
    v = _gnd_vias_near(b, pads, 2.0)   # everything a 'via at the pin' rule could count, accepted misses included
    _remove_vias(b, v)
    return len(v)


def _drop_epad(b, ref, num):
    p = [q for q in b.FindFootprintByReference(ref).Pads() if q.GetNumber() == num][0]
    v = [t for t in b.GetTracks() if t.GetClass() == "PCB_VIA" and p.HitTest(t.GetPosition())]
    _remove_vias(b, v)
    return len(v)


def _kelvin_outer(b, ref):
    from .layoutrules import SENSE_MAX_W
    fp = b.FindFootprintByReference(ref)
    pads = list(fp.Pads())
    n = 0
    for i, p in enumerate(pads):
        c, o = p.GetPosition(), pads[1 - i].GetPosition()
        for t in b.GetTracks():
            if t.GetClass() != "PCB_TRACK" or _mm(t.GetWidth()) > SENSE_MAX_W or t.GetNetname() != p.GetNetname():
                continue
            for setter, end, far in ((t.SetStart, t.GetStart(), t.GetEnd()), (t.SetEnd, t.GetEnd(), t.GetStart())):
                if p.HitTest(end) and not p.HitTest(far):
                    ax = (o.x - c.x, o.y - c.y)
                    ln = math.hypot(*ax) or 1
                    toward = ((end.x - c.x) * ax[0] + (end.y - c.y) * ax[1]) / ln
                    if toward > 0:   # mirror the tap across the pad centre, along the shunt's axis
                        import pcbnew
                        setter(pcbnew.VECTOR2I(int(end.x - 2 * toward * ax[0] / ln), int(end.y - 2 * toward * ax[1] / ln)))
                        n += 1
    return n


def _thin(b, net):
    n = 0
    for t in b.GetTracks():
        if t.GetClass() == "PCB_TRACK" and t.GetNetname() == net and _mm(t.GetWidth()) > 0.2:
            t.SetWidth(_nm(0.2))
            n += 1
    return n


def run_checks(pcb, table):
    """{check: set of FAIL lines}. A mutant is caught by a check when it adds a line the board lacks."""
    out = {}
    for mod in ("gndvia", "layoutrules"):
        r = subprocess.run([sys.executable, "-m", f"edgecoil_pcb.{mod}", pcb], capture_output=True, text=True,
                           cwd=os.path.dirname(HERE))
        # drop measured numbers' positions so a moved coordinate is not a "new" line on its own
        out[mod] = {ln.split(":")[1].split()[0] + " " + ln.split()[2] for ln in r.stdout.splitlines()
                    if ln.startswith("FAIL:") and len(ln.split()) > 2}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="edgecoil_pcb.mutate", description=__doc__.split("\n\n")[0])
    ap.add_argument("pcb", nargs="?")
    ap.add_argument("--sites", type=int, default=3, help="sites per operator (default 3)")
    ap.add_argument("--out")
    ap.add_argument("--one", nargs=4, metavar=("OP", "LABEL", "SRC", "DST"), help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    import pcbnew
    table = ds.load()
    if a.one:
        import faulthandler
        faulthandler.enable()   # a native crash in pcbnew prints the Python line it happened on
        op, label, src, dst = a.one
        b = pcbnew.LoadBoard(src)
        fn = [f for o, l, f in sites(b, table) if (o, l) == (op, label)][0]
        n = fn(b)
        if n:
            b.BuildConnectivity()
            pcbnew.ZONE_FILLER(b).Fill(b.Zones())
            b.Save(dst)
        print(n, flush=True)
        # pcbnew can segfault freeing a board whose vias were removed (seen in CI's KiCad image): the
        # result is out and saved, so skip the destructors
        os._exit(0)
    src = os.path.abspath(a.pcb)
    d0 = os.path.dirname(src)
    lines = []
    with tempfile.TemporaryDirectory(prefix="mutate-") as tmp:
        def copy_board(tag):
            d = os.path.join(tmp, tag)
            os.makedirs(d)
            for f in os.listdir(d0):
                if f.endswith((".kicad_pro", ".kicad_dru", ".kicad_prl")) or f == "layout-accept.json":
                    shutil.copy(os.path.join(d0, f), d)
            return os.path.join(d, os.path.basename(src))
        p0 = copy_board("base")
        shutil.copy(src, p0)
        base = drc_count(p0)
        base_fails = run_checks(p0, table)
        lines.append(f"baseline: DRC {base} items; failures on the unmutated board: "
                     + (", ".join(f"{k} {len(v)}" for k, v in base_fails.items() if v) or "none"))
        plan = sites(pcbnew.LoadBoard(src), table)  # the one LoadBoard in this process
        per = {}
        todo = []
        for op, label, fn in plan:
            if per.get(op, 0) < a.sites:
                per[op] = per.get(op, 0) + 1
                todo.append((op, label))
        results = []
        for i, (op, label) in enumerate(todo):
            pm = copy_board(f"m{i}")
            # one process per mutant: a second LoadBoard in a process can come back as a bare SwigPyObject
            r = subprocess.run([sys.executable, "-m", "edgecoil_pcb.mutate", "--one", op, label, src, pm],
                               capture_output=True, text=True, cwd=os.path.dirname(HERE))
            try:
                n = int(r.stdout.strip().splitlines()[-1])
            except (ValueError, IndexError):
                err = [ln for ln in r.stderr.splitlines() if "Debug:" not in ln and "swig" not in ln]
                results.append((op, label, f"planting failed (rc {r.returncode}): {' | '.join(err[-6:])[:600]}", []))
                continue
            if not n:
                results.append((op, label, "not applicable (nothing to change)", []))
                continue
            caught = []
            if drc_count(pm) > base:
                caught.append("DRC")
            caught += [k for k, v in run_checks(pm, table).items() if v - base_fails[k]]
            results.append((op, label, f"{n} items changed", caught))
            print(f"  {op:17} {label:28} -> {', '.join(caught) or 'SURVIVED'}", flush=True)
    caught_n = sum(1 for r in results if r[3])
    applied = [r for r in results if not r[2].startswith(("not applicable", "planting failed"))]
    if any(r[2].startswith("planting failed") for r in results):
        lines.append("PLANTING ERRORS: the rows marked 'planting failed' were not tested")
    lines.append(f"{len(applied)} mutants, {caught_n} caught, {len(applied) - caught_n} survived")
    for op, label, what, caught in results:
        lines.append(f"{op:17} {label:28} {what:24} {'caught by ' + ', '.join(caught) if caught else '' if what.startswith(('not', 'planting')) else 'SURVIVED'}")
    rep = "\n".join(lines) + "\n"
    print(rep)
    if a.out:
        open(a.out, "w").write(rep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
