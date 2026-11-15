# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Routed-copper extraction for SPICE: each named net's tracks, vias and pours as an R-L network.

    python3 -m edgecoil_pcb.copper <board.kicad_pcb> <outdir> NET[,NET...] [--paths paths.json]
                                   [--ground GND] [--inner-oz 0.5]

From the wiegand-bridge Lite rev 3's sim1 extractor (itself from the room-sensor and cec-bridge ones), which
it reproduces (checked on the Lite: cu.inc, lumped.inc and extract.txt identical but for their header line). For each net, a
network of every track segment (R and partial L), every via (one node per copper layer, the barrel split by
layer spacing), every pad (joined to each track end whose round cap touches it, and to every pour island its
shape touches), and each filled pour island as an ideal node. Copper at 20 C: outer 35 um (1 oz), inner
`--inner-oz` (JLC's 4-layer default is 0.5 oz). Stack: four layers, JLC04161H-7628 (F / 0.21 / In1 / 1.065 /
In2 / 0.21 / B, In1 a solid ground plane); two layers, 1.6 mm (F / 1.51 / B). Partial inductance per segment
as microstrip over the nearest plane (four layers: F h 0.21 mm, In2 0.6 mm, B 1.28 mm; two: 1.51 mm each,
ASSUMED: a 2-layer board's return is its pour on the far side), mutual inductance ignored.

The ground net is written IDEAL (every pad on SPICE node 0): its pad-to-pad R is reported in extract.txt
and is usually ~1 mohm on a plane, and its hundreds of tiny elements make every run take minutes. Every
other net is REDUCED: series chains through non-pad nodes summed, dangling copper dropped, parallel branches
merged (R exactly, L as parallel inductors). On the Lite that ran in 1 s against 4 minutes for the full
network, with the same answer to 0.1 mV. Branches over 0.02 nH get a parallel damping R (10 ohm per nH:
L/R = 0.1 ns, above ~1.6 GHz) so ngspice's timestep stays off nH-pF resonances.

Writes <outdir>/cu.inc (pad nodes P<net>_<ref>_<pad>), lumped.inc (each net's pads tied by 1 uohm: the
no-copper control; run every check on both, the difference is what the copper costs), extract.txt.
paths.json: [[net, ["REF.PAD", ...], ["REF.PAD", ...], "note"], ...]: effective R and shortest-path L
between pad groups, for the report.
"""
import heapq
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict

import pcbnew

RHO = 1.72e-8
VIA_PLATE = 25e-6
ER = 4.4


def stackup(b, inner_oz=0.5):
    """Thickness, microstrip height and via spans by layer, for this board's copper layer count."""
    F, I1, I2, B = pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu
    if b.GetCopperLayerCount() == 4:
        ti = 35e-6 * inner_oz
        T = {F: 35e-6, I1: ti, I2: ti, B: 35e-6}
        HL = {F: 0.21e-3, I1: 0.21e-3, I2: 0.6e-3, B: 1.28e-3}
        STACK = [(F, I1, 0.21e-3 + 26e-6), (I1, I2, 1.065e-3 + ti), (I2, B, 0.21e-3 + 26e-6)]
        return T, HL, STACK, (F, I1, I2, B)
    if b.GetCopperLayerCount() == 2:
        return {F: 35e-6, B: 35e-6}, {F: 1.51e-3, B: 1.51e-3}, [(F, B, 1.51e-3 + 35e-6)], (F, B)
    raise SystemExit("copper: two or four copper layers only")


def lprime(w, h):
    """nH per m, microstrip of width w over a plane at h (Hammerstad)."""
    u = w / h
    ee = (ER + 1) / 2 + (ER - 1) / 2 / math.sqrt(1 + 12 / u)
    z0 = 60 / math.sqrt(ee) * math.log(8 / u + u / 4) if u < 1 else 120 * math.pi / math.sqrt(ee) / (u + 1.393 + 0.667 * math.log(u + 1.444))
    return z0 * math.sqrt(ee) / 3e8 * 1e9


def safe(s):
    return re.sub(r"[^A-Za-z0-9]", "_", s.replace("+", "p"))


def build(b, net, T, HL, STACK, LAYERS):
    nodes = {}; edges = []          # (a, b, R, L nH, length mm, kind)
    def nid(k):
        if k not in nodes: nodes[k] = len(nodes)
        return nodes[k]
    segs = [t for t in b.GetTracks() if t.GetClass() == "PCB_TRACK" and t.GetNetname() == net]
    vias = [t for t in b.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetname() == net]
    pads = [(fp.GetReference(), p) for fp in b.Footprints() for p in fp.Pads() if p.GetNetname() == net]
    Q = lambda x: int(round(x / 1000.0)) * 1000
    rep = {}
    ends = [(t.GetLayer(), (Q(p.x), Q(p.y)), t.GetWidth()) for t in segs for p in (t.GetStart(), t.GetEnd())]
    for i, (L1, p1, w1) in enumerate(ends):
        for L2, p2, w2 in ends[:i]:
            if L1 == L2 and p1 != p2 and math.hypot(p1[0] - p2[0], p1[1] - p2[1]) < min(w1, w2) / 2:
                rep[(L1, p1)] = rep.get((L2, p2), p2)
    Q2 = lambda L, x, y: rep.get((L, (Q(x), Q(y))), (Q(x), Q(y)))
    ENDW = {}
    for t in segs:
        for pp in (t.GetStart(), t.GetEnd()):
            k = (t.GetLayer(), Q2(t.GetLayer(), pp.x, pp.y)); ENDW[k] = max(ENDW.get(k, 0), t.GetWidth())
    pts = defaultdict(set)
    for t in segs:
        for pp in (t.GetStart(), t.GetEnd()): pts[t.GetLayer()].add(Q2(t.GetLayer(), pp.x, pp.y))
    for v in vias:
        for L in LAYERS: pts[L].add((Q(v.GetPosition().x), Q(v.GetPosition().y)))
    for t in segs:
        L = t.GetLayer(); a = Q2(L, t.GetStart().x, t.GetStart().y); c = Q2(L, t.GetEnd().x, t.GetEnd().y)
        dx, dy = c[0] - a[0], c[1] - a[1]; ll = math.hypot(dx, dy)
        if ll == 0: continue
        on = [a, c]
        for p in pts[L]:
            if p in (a, c): continue
            s = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ll ** 2
            d = abs((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / ll
            if 0 < s < 1 and d < t.GetWidth() / 2: on.append(p)
        on.sort(key=lambda p: (p[0] - a[0]) * dx + (p[1] - a[1]) * dy)
        w = t.GetWidth() * 1e-9
        for p, q in zip(on, on[1:]):
            lm = math.hypot(q[0] - p[0], q[1] - p[1]) * 1e-9
            if lm == 0: continue
            edges.append((nid((L,) + p), nid((L,) + q), RHO * lm / (w * T[L]), lprime(w, HL[L]) * lm, lm * 1e3, "trk"))
    for v in vias:
        p = (Q(v.GetPosition().x), Q(v.GetPosition().y)); dr = v.GetDrillValue() * 1e-9
        area = math.pi * ((dr + VIA_PLATE) ** 2 - (dr - VIA_PLATE) ** 2) / 4
        for La, Lb, h in STACK:
            edges.append((nid((La,) + p), nid((Lb,) + p), RHO * h / area, 0.75 * h * 1e3, h * 1e3, "via"))
    zone_isl = []
    for z in b.Zones():
        if z.GetIsRuleArea() or z.GetNetname() != net: continue
        for L in z.GetLayerSet().Seq():
            ps = z.GetFilledPolysList(L)
            for i in range(ps.OutlineCount()):
                zone_isl.append((L, ps, i, nid(("zone", L, i, z.m_Uuid.AsString())), abs(ps.Outline(i).Area()) / 1e12))
    def in_zone(L, p):
        return [n for (zl, ps, i, n, _) in zone_isl if zl == L and ps.Contains(pcbnew.VECTOR2I(int(p[0]), int(p[1])), i)]
    for k, n in list(nodes.items()):
        if k[0] == "zone": continue
        for zn in in_zone(k[0], k[1:]): edges.append((n, zn, 1e-4, 0.0, 0.0, "zone"))
    padnode = {}
    for ref, p in pads:
        pn = nid(("pad", ref, p.GetNumber(), p.GetPosition().x, p.GetPosition().y))
        padnode.setdefault((ref, p.GetNumber()), []).append(pn)
        for L in LAYERS:
            if not p.IsOnLayer(L): continue
            for k, n in list(nodes.items()):
                if k[0] != L: continue
                q = k[1:]
                if p.HitTest(pcbnew.VECTOR2I(int(q[0]), int(q[1])), ENDW.get((L, q), 0) // 2): edges.append((pn, n, 1e-5, 0.0, 0.0, "pad"))
            hit = set(in_zone(L, (p.GetPosition().x, p.GetPosition().y)))
            sh = p.GetEffectiveShape(L)
            for (zl, ps, i, n, _) in zone_isl:
                if zl != L or n in hit: continue
                sub = pcbnew.SHAPE_POLY_SET(); sub.AddOutline(ps.Outline(i))
                for h in range(ps.HoleCount(i)): sub.AddHole(ps.Hole(i, h))
                if sub.Collide(sh, 0): hit.add(n)
            for zn in hit: edges.append((pn, zn, 1e-3, 0.3, 0.0, "spoke"))
    return nodes, edges, padnode, segs, vias, zone_isl


def reff(nn, edges, A, Bn):
    L = ["* reff"] + [f"R{i} n{a} n{c} {max(r,1e-7):.6g}" for i, (a, c, r, *_) in enumerate(edges)]
    L += [f"RA{i} nA n{x} 1e-9" for i, x in enumerate(A)] + [f"RB{i} 0 n{x} 1e-9" for i, x in enumerate(Bn)]
    L += [f"Rlk{i} n{i} 0 1e9" for i in range(nn)]
    L += ["I1 0 nA 1", ".control", "op", "print v(nA)", ".endc", ".end"]
    with tempfile.NamedTemporaryFile("w", suffix=".cir", delete=False) as f:
        f.write("\n".join(L) + "\n"); p = f.name
    out = subprocess.run(["ngspice", "-b", p], capture_output=True, text=True).stdout
    os.unlink(p)
    return float(re.search(r"v\(na\) = ([-0-9.e+]+)", out).group(1))


def shortest(edges, A, Bn):
    adj = defaultdict(list)
    for a, c, r, l, lm, k in edges:
        adj[a].append((c, r, l, lm)); adj[c].append((a, r, l, lm))
    dist = {a: (0.0, 0.0, 0.0) for a in A}; pq = [(0.0, a) for a in A]; done = set()
    while pq:
        d, u = heapq.heappop(pq)
        if u in done: continue
        done.add(u)
        if u in Bn: return dist[u]
        for v, r, l, lm in adj[u]:
            nd = (dist[u][0] + l, dist[u][1] + lm, dist[u][2] + r)
            if v not in dist or nd[0] < dist[v][0] - 1e-12:
                dist[v] = nd; heapq.heappush(pq, (nd[0], v))
    return None




def extract(board_path, outdir, nets, paths=(), ground="GND", inner_oz=0.5):
    b = pcbnew.LoadBoard(board_path)
    os.makedirs(outdir, exist_ok=True)
    T, HL, STACK, LAYERS = stackup(b, inner_oz)
    LNAME = {pcbnew.F_Cu: "F", pcbnew.In1_Cu: "I1", pcbnew.In2_Cu: "I2", pcbnew.B_Cu: "B"}
    DATA = {n: build(b, n, T, HL, STACK, LAYERS) for n in nets}
    rep = open(os.path.join(outdir, "extract.txt"), "w")

    def say(s=""):
        print(s)
        rep.write(s + "\n")
    name = os.path.basename(board_path)
    cu = [f"* {name} routed copper (edgecoil_pcb.copper); pad nodes P<net>_<ref>_<pad>; {ground}'s plane is node 0"]
    lump = [f"* {name}, no copper: each net's pad nodes tied by 1 uohm"]
    for net in nets:
        nodes, edges, padnode, segs, vias, zis = DATA[net]
        sn = safe(net)
        inv = {v: k for k, v in nodes.items()}
        def nn(i):
            k = inv[i]
            if k[0] == "pad":
                return f"P{sn}_{safe(k[1])}_{safe(k[2])}" + ("" if len(padnode[(k[1], k[2])]) == 1 else f"_{padnode[(k[1], k[2])].index(i)}")
            return f"c{sn}_{i}"
        if net == ground:
            names = sorted({nn(i) for k, i in nodes.items() if k[0] == "pad"})
            for x in names:
                if x != "0":
                    cu.append(f"Rg_{x} {x} 0 1e-6")
                    lump.append(f"Rl_{x} {x} 0 1e-6")
            continue
        keep = {i for k, i in nodes.items() if k[0] == "pad"}
        adj = defaultdict(dict)

        def add(a, c, r, l):
            if a == c:
                return
            if c in adj[a]:
                r0, l0 = adj[a][c]
                rn = r0 * r / (r0 + r) if r0 + r > 0 else 0.0
                ln = (l0 * l / (l0 + l)) if (l0 > 0 and l > 0) else 0.0
                adj[a][c] = adj[c][a] = [rn, ln]
            else:
                adj[a][c] = [r, l]
                adj[c][a] = adj[a][c]
        for a, c, r, l, lm, kind in edges:
            add(a, c, r, l)
        changed = True
        while changed:
            changed = False
            for n in list(adj):
                if n in keep or n not in adj:
                    continue
                nb = list(adj[n].items())
                if len(nb) == 0:
                    del adj[n]
                    changed = True
                elif len(nb) == 1:
                    (m_, _), = nb
                    del adj[m_][n]
                    del adj[n]
                    changed = True
                elif len(nb) == 2:
                    (a, (r1, l1)), (c, (r2, l2)) = nb
                    del adj[a][n]
                    del adj[c][n]
                    del adj[n]
                    add(a, c, r1 + r2, l1 + l2)
                    changed = True
        done = set()
        cnt = 0
        for a in adj:
            for c, (r, l) in adj[a].items():
                if (c, a) in done:
                    continue
                done.add((a, c))
                cnt += 1
                na, nc = nn(a), nn(c)
                if l > 0.02:
                    cu.append(f"R{sn}_{cnt} {na} m{sn}_{cnt} {max(r,1e-7):.5g}")
                    cu.append(f"L{sn}_{cnt} m{sn}_{cnt} {nc} {l:.4g}n")
                    cu.append(f"RL{sn}_{cnt} m{sn}_{cnt} {nc} {l*10:.4g}")
                else:
                    cu.append(f"R{sn}_{cnt} {na} {nc} {max(r,1e-7):.5g}")
        cu.append(f"* {net}: {len(nodes)} nodes, {len(edges)} edges, reduced to {len(adj)} nodes, {cnt} branches")
        names = sorted({nn(i) for k, i in nodes.items() if k[0] == "pad"})
        first = names[0]
        for x in names:
            if x != first:
                lump.append(f"Rl_{x} {x} {first} 1e-6")
    open(os.path.join(outdir, "cu.inc"), "w").write("\n".join(cu) + "\n")
    open(os.path.join(outdir, "lumped.inc"), "w").write("\n".join(lump) + "\n")

    say(f"== {board_path}")
    for net in nets:
        nodes, edges, padnode, segs, vias, zis = DATA[net]
        tl = defaultdict(float)
        for t in segs:
            tl[LNAME[t.GetLayer()]] += t.GetLength() / 1e6
        say(f"  {net:9s} track {dict((k, round(v, 1)) for k, v in tl.items())} mm, vias {len(vias)}, pour islands {len(zis)}, "
            f"nodes {len(nodes)}, edges {len(edges)}")
        lone = [k for k, ids in padnode.items() if not any(e[0] in ids or e[1] in ids for e in edges)]
        if lone:
            say(f"    UNCONNECTED pads: {lone}")
    if paths:
        say("-- series paths (R: effective, every parallel path; L: partial, along the lowest-L path, mutuals ignored)")
    for net, a, c, note in paths:
        if net not in DATA:
            raise SystemExit(f"copper: path on {net}, which is not among the nets extracted")
        nodes, edges, padnode, *_ = DATA[net]
        a = [tuple(x.rsplit(".", 1)) for x in a]
        c = [tuple(x.rsplit(".", 1)) for x in c]
        missing = [x for x in a + c if x not in padnode]
        if missing:
            raise SystemExit(f"copper: {net} has no pad {missing}")
        A = sum((padnode[x] for x in a), [])
        C = sum((padnode[x] for x in c), [])
        r = reff(len(nodes), edges, A, C)
        sp = shortest(edges, set(A), set(C))
        s = f"  {net:7s} {'+'.join(r_+'.'+p_ for r_,p_ in a)[:26]:26s} -> {'+'.join(r_+'.'+p_ for r_,p_ in c)[:22]:22s} R {r*1e3:7.2f} mohm"
        if sp:
            s += f" | shortest {sp[1]:5.1f} mm, L ~{sp[0]:5.2f} nH"
        say(s + (f"  {note}" if note else ""))
    rep.close()


def main(argv):
    if len(argv) < 3:
        sys.exit(__doc__)
    opt = lambda k, d: argv[argv.index(k) + 1] if k in argv else d  # noqa: E731
    paths = json.load(open(opt("--paths", ""))) if "--paths" in argv else []
    extract(argv[0], argv[1], argv[2].split(","), paths, opt("--ground", "GND"), float(opt("--inner-oz", "0.5")))


if __name__ == "__main__":
    main(sys.argv[1:])
