# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Vias of ANY net inside a pad's solder-mask opening.

    python3 -m edgecoil_pcb.viapad <board.kicad_pcb> [REF.PAD,...]    (the pads where vias are meant: a module's
                                                                    centre pads, an exposed pad's thermal vias)

From the wiegand-bridge Lite's audit round 3 (2026-11-14): a +3V3 via sat in the middle of a capacitor's
0603 pad. KiCad DRC passes it (same net), and the board's own check looked at GND vias only. An
untented hole in a paste pad wicks solder down the barrel and starves the joint (tombstoning a small
part), and JLC's DFM flags via-in-pad. So every net is checked, against the real shapes: the via's
copper ring (a via is tented, but the opening above a pad is not) against each pad's opening on F.Mask
and B.Mask (the pad's shape grown by its mask expansion). Exempt: the named pads, NPTH holes, and a
via inside a through-hole pad of its own net (harmless: the barrel is already a hole).

Exit 1 if any via lies in an opening. Fails, as it should, on a via moved into a pad (ci/negatives.py).
"""
import sys


def offenders(board, exempt=()):
    import pcbnew
    exempt = {tuple(e) for e in exempt}
    masks = [(lay, pcbnew.F_Cu if lay == pcbnew.F_Mask else pcbnew.B_Cu) for lay in (pcbnew.F_Mask, pcbnew.B_Mask)]
    openings = []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        for p in fp.Pads():
            if (ref, p.GetNumber()) in exempt or p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                continue
            for mask, cu in masks:
                if not p.IsOnLayer(mask):
                    continue
                poly = pcbnew.SHAPE_POLY_SET()
                p.TransformShapeToPolygon(poly, cu, p.GetSolderMaskExpansion(cu), 5000, pcbnew.ERROR_OUTSIDE)
                openings.append((ref, p, poly))
    out = []
    for v in board.GetTracks():
        if v.Type() != pcbnew.PCB_VIA_T:
            continue
        ring = pcbnew.SHAPE_POLY_SET()   # both outer rings (a padstack may size them differently)
        for cu in (pcbnew.F_Cu, pcbnew.B_Cu):
            v.TransformShapeToPolygon(ring, cu, 0, 5000, pcbnew.ERROR_OUTSIDE)
        for ref, p, poly in openings:
            if p.GetDrillSize().x > 0 and p.GetNetname() == v.GetNetname() and p.HitTest(v.GetPosition()):
                continue
            hit = pcbnew.SHAPE_POLY_SET(ring)
            hit.BooleanIntersection(poly)
            if hit.Area() > 0:
                out.append((v, ref, p, hit.Area() / 1e12))
                break
    return out


def main(argv):
    import pcbnew
    if not argv:
        sys.exit(__doc__)
    board = pcbnew.LoadBoard(argv[0])
    exempt = [tuple(e.rsplit(".", 1)) for e in argv[1].split(",")] if len(argv) > 1 and argv[1] else []
    bad = offenders(board, exempt)
    for v, ref, p, a in bad:
        pos = v.GetPosition()
        print(f"  via {pos.x / 1e6:.3f},{pos.y / 1e6:.3f} ({v.GetNetname()}) in {ref}.{p.GetNumber()}'s mask opening "
              f"({p.GetNetname()}): {a:.3f} mm2")
    print(f"{len(bad)} vias in pad openings")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
