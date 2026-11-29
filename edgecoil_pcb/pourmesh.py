# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Pours and vias as copper, not ideal nodes: the ground-path impedance of each switcher hot-loop pad.

The board sims' copper extraction treats every filled pour island as one ideal node, so a pad's
distance from its nearest via cannot change anything it reports: removing a buck's input-loop vias
(fault planting, 2026-11-29) left every extracted number the same. This meshes the GND pours in a
window around the pads into square cells (sheet resistance rho/t per cell edge, sheet inductance
mu0 x the dielectric to the next copper layer per square), joins layers through each via's barrel
(resistance from its drill and plating, 0.5 nH per mm, the extractor's figure), and takes the board's
main GND plane (the layer with the most GND fill) as the reference. ngspice's AC analysis then gives,
for each pad, the impedance from the pad to that plane: R at DC and the effective inductance at 10 MHz.
A via at the pad reads a few tenths of a nH; a pad that reaches the plane only through millimetres of
pour reads more. Copper outside the window is ignored, so each figure is an upper bound and figures
compare only at the same window (default +-10 mm); a pad with no path inside it widens the window.

    python3 -m edgecoil_pcb.pourmesh BOARD.kicad_pcb [--pads U5.4 C40.2 ...] [--pitch 0.25] [--margin 10]

With no --pads it takes every switcher's hot-loop ground pads (as gndvia finds them). The figures are
for comparison and for the routed-copper sims (a series R + L in the switcher's ground return), not a
pass/fail gate: the loop's forward path (VIN copper) is not meshed, so this is the return half only.
Measured 2026-11-29 at +-10 mm: well-via'd switchers 0.13-0.31 nH; the planted G2 copy (input-loop vias
removed) 0.29-0.63 nH; matrix-clock rev A's TPS62933F 0.91-1.49 nH.
"""
import argparse
import math
import os
import re
import subprocess
import sys
import tempfile

RHO = 1.72e-8
PLATE = 18e-6
MU0 = 4e-7 * math.pi
VIA_L_PER_M = 0.5e-6        # 0.5 nH per mm of barrel (the board extractor's assumption)
F_AC = 10e6
MAX_CELLS = 6000           # per layer


def _mm(v):
    import pcbnew
    return pcbnew.ToMM(v)


def stackup(b):
    """{layer id: (copper thickness m, z of copper centre m, dielectric to the nearest other copper m)}."""
    import pcbnew
    layers = [L for L in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu) if b.IsLayerEnabled(L)]
    if len(layers) == 2:
        t = {layers[0]: 35e-6, layers[1]: 35e-6}
        gaps = [1.51e-3]
    else:   # JLC 4-layer 1.6 mm (JLC04161H-7628): 35/15.2/15.2/35 um, prepreg 0.2104, core 1.065
        t = {layers[0]: 35e-6, layers[1]: 15.2e-6, layers[2]: 15.2e-6, layers[3]: 35e-6}
        gaps = [0.2104e-3, 1.065e-3, 0.2104e-3]
    z, out = 0.0, {}
    for i, L in enumerate(layers):
        if i:
            z += t[layers[i - 1]] / 2 + gaps[i - 1] + t[L] / 2
        d = min(g for j, g in enumerate(gaps) if j in (i - 1, i) and 0 <= j < len(gaps))
        out[L] = (t[L], z, d)
    return out


def _raster(polys, x0, y0, nx, ny, pitch):
    """Grid cells (i, j) inside the filled polygons (outlines and holes, even-odd), by scanline."""
    edges = []
    x1, y1 = x0 + nx * pitch, y0 + ny * pitch
    for ps in polys:
        for o in range(ps.OutlineCount()):
            chains = [ps.Outline(o)] + [ps.Hole(o, h) for h in range(ps.HoleCount(o))]
            for ch in chains:
                n = ch.PointCount()
                pts = [(_mm(ch.CPoint(k).x), _mm(ch.CPoint(k).y)) for k in range(n)]
                for k in range(n):
                    (ax, ay), (bx, by) = pts[k], pts[(k + 1) % n]
                    if ay == by or max(ay, by) < y0 or min(ay, by) > y1 or min(ax, bx) > x1 and max(ax, bx) > x1:
                        continue
                    edges.append((ax, ay, bx, by))
    out = []
    for j in range(ny):
        y = y0 + j * pitch + 1e-7
        xs = sorted(ax + (y - ay) * (bx - ax) / (by - ay) for ax, ay, bx, by in edges if (ay <= y) != (by <= y))
        for a, b in zip(xs[0::2], xs[1::2]):
            i0, i1 = max(0, math.ceil((a - x0) / pitch)), min(nx - 1, math.floor((b - x0) / pitch))
            out += [(i, j) for i in range(i0, i1 + 1)]
    return out


def solve(pcb, pads, pitch=0.25, margin=10.0, net="GND"):
    """{pad label: (R ohm, L nH at 10 MHz)} from each pad to the main plane."""
    import pcbnew
    b = pcbnew.LoadBoard(pcb)
    st = stackup(b)
    zones = [z for z in b.Zones() if not z.GetIsRuleArea() and z.GetNetname() == net]
    area = {L: 0.0 for L in st}
    for z in zones:
        for L in z.GetLayerSet().Seq():
            if L in area:
                area[L] += abs(z.GetFilledPolysList(L).Area()) / 1e12
    ref = max(area, key=area.get)
    pobj = []
    for lab in pads:
        r, n = lab.split(".")
        fp = b.FindFootprintByReference(r)
        pobj += [(lab, p) for p in fp.Pads() if p.GetNumber() == n]
    xs = [_mm(p.GetPosition().x) for _, p in pobj]
    ys = [_mm(p.GetPosition().y) for _, p in pobj]
    x0, x1, y0, y1 = min(xs) - margin, max(xs) + margin, min(ys) - margin, max(ys) + margin
    # keep the mesh moderate: coarsen a large window to MAX_CELLS a layer
    pitch = max(pitch, math.sqrt((x1 - x0) * (y1 - y0) / MAX_CELLS))
    nx, ny = int((x1 - x0) / pitch) + 1, int((y1 - y0) / pitch) + 1
    node = {}

    def nid(k):
        if k not in node:
            node[k] = len(node) + 1
        return node[k]
    lines = []
    cells = {}
    for L in st:
        if L == ref:
            continue
        polys = [z.GetFilledPolysList(L) for z in zones if z.IsOnLayer(L)]
        if not polys:
            continue
        t, zc, d = st[L]
        for (i, j) in _raster(polys, x0, y0, nx, ny, pitch):
            cells[(L, i, j)] = True
        rs, ls = RHO / t, MU0 * d     # per square
        for (L2, i, j) in [k for k in cells if k[0] == L]:
            for di, dj in ((1, 0), (0, 1)):
                k2 = (L, i + di, j + dj)
                if k2 in cells:
                    a, c = nid((L, i, j)), nid(k2)
                    m = nid(("m", a, c))
                    lines.append(f"R{len(lines)} n{a} n{m} {rs:.6g}")
                    lines.append(f"L{len(lines)} n{m} n{c} {ls:.6g}")

    # a pad joins the pour across its thermal-relief gap (the spokes): reach that far, plus a cell
    gap = pitch
    gpads = []   # GND pads in the window: (layer set, bbox, node), each joined to the pour cells it touches
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetNetname() != net:
                continue
            bb = p.GetBoundingBox()
            box = (_mm(bb.GetLeft()), _mm(bb.GetTop()), _mm(bb.GetRight()), _mm(bb.GetBottom()))
            if box[2] < x0 or box[0] > x1 or box[3] < y0 or box[1] > y1:
                continue
            pn = nid(("pad", fp.GetReference(), p.GetNumber()))
            gpads.append((p, box, pn))
            for L in st:
                if not p.IsOnLayer(L) or L == ref:
                    continue
                for k in cells:
                    if k[0] == L and box[0] - gap <= x0 + k[1] * pitch <= box[2] + gap \
                            and box[1] - gap <= y0 + k[2] * pitch <= box[3] + gap:
                        lines.append(f"Rpad{len(lines)} n{pn} n{nid(k)} 1e-5")
            if p.IsOnLayer(ref):
                lines.append(f"Rpadref{len(lines)} n{pn} 0 1e-5")

    def cell_at(L, x, y):
        i, j = round((x - x0) / pitch), round((y - y0) / pitch)
        if L == ref:
            return "0"
        for p, box, pn in gpads:
            if p.IsOnLayer(L) and box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                return f"n{pn}"
        for (vx, vy, vr) in vianodes:
            if math.hypot(x - vx, y - vy) <= vr:
                return f"n{nid(('v', L, vx, vy))}"
        for di in (0, 1, -1, 2, -2):
            for dj in (0, 1, -1, 2, -2):
                if (L, i + di, j + dj) in cells:
                    return f"n{nid((L, i + di, j + dj))}"
        return None
    vianodes = [(_mm(v.GetPosition().x), _mm(v.GetPosition().y), _mm(v.GetWidth(pcbnew.F_Cu)) / 2)
                for v in b.GetTracks() if v.GetClass() == "PCB_VIA" and v.GetNetname() == net]
    vianodes = [(x, y, r) for x, y, r in vianodes if x0 <= x <= x1 and y0 <= y <= y1]

    def pour_at(L, x, y):
        """The pour cell under a point (within two cells), or None."""
        i, j = round((x - x0) / pitch), round((y - y0) / pitch)
        for di in (0, 1, -1, 2, -2):
            for dj in (0, 1, -1, 2, -2):
                if (L, i + di, j + dj) in cells:
                    return f"n{nid((L, i + di, j + dj))}"
        return None
    order = sorted(st, key=lambda L: st[L][1])
    nvia = 0
    for v in b.GetTracks():
        if v.GetClass() != "PCB_VIA" or v.GetNetname() != net:
            continue
        x, y = _mm(v.GetPosition().x), _mm(v.GetPosition().y)
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            continue
        nvia += 1
        dr = v.GetDrill() * 1e-9
        for L in order:
            if L != ref:
                c = pour_at(L, x, y)
                if c:
                    lines.append(f"Rvp{len(lines)} n{nid(('v', L, x, y))} {c} 1e-5")
        for La, Lb in zip(order, order[1:]):
            ln = st[Lb][1] - st[La][1]
            na = "0" if La == ref else f"n{nid(('v', La, x, y))}"
            nb = "0" if Lb == ref else f"n{nid(('v', Lb, x, y))}"
            m = nid(("vm", La, x, y))
            r = RHO * ln / (math.pi * (dr / 2 + PLATE / 2) * PLATE * 2)
            lines.append(f"R{len(lines)} {na} n{m} {r:.6g}")
            lines.append(f"L{len(lines)} n{m} {nb} {VIA_L_PER_M * ln:.6g}")
    for t in b.GetTracks():
        if t.GetClass() != "PCB_TRACK" or t.GetNetname() != net or t.GetLayer() not in st:
            continue
        L = t.GetLayer()
        a = cell_at(L, _mm(t.GetStart().x), _mm(t.GetStart().y))
        c = cell_at(L, _mm(t.GetEnd().x), _mm(t.GetEnd().y))
        if a and c and a != c:
            ln = t.GetLength() * 1e-9
            w = t.GetWidth() * 1e-9
            m = nid(("t", t.m_Uuid.AsString()))
            lines.append(f"R{len(lines)} {a} n{m} {RHO * ln / (w * st[L][0]):.6g}")
            lines.append(f"L{len(lines)} n{m} {c} {MU0 * st[L][2] / w * ln:.6g}")
    res = {}
    if os.environ.get("POURMESH_DEBUG"):
        from collections import Counter
        print("cells by layer", Counter(b.GetLayerName(k[0]) for k in cells), file=sys.stderr)
        print("pad joins", Counter(ln.split()[1] for ln in lines if ln.startswith("Rpad")).most_common(8), file=sys.stderr)
        print("via-pour joins", sum(1 for ln in lines if ln.startswith("Rvp")), "of", len(vianodes) * (len(st) - 1), file=sys.stderr)
        print("port pads", [(lab, next((n for q, box, n in gpads if q.GetParentFootprint().GetReference() == p.GetParentFootprint().GetReference() and q.GetNumber() == p.GetNumber()), None)) for lab, p in pobj], file=sys.stderr)
    for lab, p in pobj:
        pn = next((n for q, box, n in gpads if q.GetParentFootprint().GetReference() == p.GetParentFootprint().GetReference()
                   and q.GetNumber() == p.GetNumber()), None)
        if pn is None:
            res[lab] = (math.inf, math.inf)
            continue
        net_l = [f"Rp0 np n{pn} 1e-6"]
        # KLU: ngspice's default SPARSE 1.3 stalls on a large mesh
        deck = ["* pourmesh", ".options klu"] + lines + net_l + [f"Rlk{i} n{i} 0 1e9" for i in range(1, len(node) + 1)] + [
            "Iin 0 np AC 1", ".control", "ac lin 1 1e3 1e3", "print vr(np) vi(np)",
            f"ac lin 1 {F_AC:g} {F_AC:g}", "print vr(np) vi(np)", ".endc", ".end"]
        with tempfile.NamedTemporaryFile("w", suffix=".cir", delete=False) as f:
            f.write("\n".join(deck) + "\n")
            path = f.name
        out = subprocess.run(["ngspice", "-b", path], capture_output=True, text=True).stdout
        if os.environ.get("POURMESH_KEEP"):
            print(f"deck {path}", file=sys.stderr)
            open(path + ".out", "w").write(out)
        else:
            os.unlink(path)
        vr = [float(x) for x in re.findall(r"^vr\(np\) = ([-0-9.e+]+)", out, re.M)]
        vi = [float(x) for x in re.findall(r"^vi\(np\) = ([-0-9.e+]+)", out, re.M)]
        if len(vr) < 2 or len(vi) < 2:
            res[lab] = (math.nan, math.nan)
            continue
        r_dc = vr[0]
        l_eff = vi[1] / (2 * math.pi * F_AC)
        res[lab] = (r_dc, l_eff * 1e9)
    return res, {"ref_layer": b.GetLayerName(ref), "cells": len(cells), "vias": nvia, "pitch_mm": pitch, "margin_mm": margin}


def hot_loop_pads(pcb):
    from .gndvia import check
    _, _, rows = check(pcb)
    return [tag for tag, g, what in rows]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="edgecoil_pcb.pourmesh", description=__doc__.split("\n\n")[0])
    ap.add_argument("pcb")
    ap.add_argument("--pads", nargs="*")
    ap.add_argument("--pitch", type=float, default=0.25)
    ap.add_argument("--margin", type=float, default=10.0)
    a = ap.parse_args(argv)
    pads = a.pads or hot_loop_pads(a.pcb)
    if not pads:
        print("pourmesh: no switcher hot-loop pads on this board (name some with --pads)")
        return 0
    margin = a.margin
    res, info = solve(a.pcb, pads, a.pitch, margin)
    while any(not (r < 1.0) for r, l in res.values()) and margin < 22:
        # a pad with no path to the plane inside the window: its nearest connection is farther out
        margin += 6
        res, info = solve(a.pcb, pads, a.pitch, margin)
        print(f"note: a pad found no path to the plane; window widened to +-{margin:g} mm")
    print(f"pourmesh: GND to the {info['ref_layer']} plane, {info['cells']} cells at {info['pitch_mm']:.2f} mm, "
          f"{info['vias']} GND vias in a window of +-{info['margin_mm']:g} mm")
    for lab in pads:
        r, l = res.get(lab, (math.nan, math.nan))
        print(f"  {lab:10} R {r * 1e3:8.2f} mohm   L {l:6.2f} nH (10 MHz)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
