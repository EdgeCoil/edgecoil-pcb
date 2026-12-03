# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""A bring-up checklist generated from the board: what to measure on the first assembled board, where,
and what each reading must be.

Some faults no check on the design files can see: an inductive return path, a part fitted wrong,
a datasheet figure everyone believed. The first powered board is the last chance to find them before
more boards are built, so the checklist is generated from the same sources as the checks: the netlist
and copper (probe points, as pad positions), and `datasheets.json` (each regulator's role and pins,
guaranteed constants such as VFB, the MCU's supply window). An adjustable regulator's expected output
is computed from the divider actually on the board and the table's VFB min/max, so a wrong divider or
a wrong belief about VFB shows up as a reading outside the window, on the bench.

    python3 -m edgecoil_pcb.bringup BOARD.kicad_pcb [--out BRINGUP.md]

The board commits BRINGUP.md; its build regenerates it and fails if the committed copy differs, so the
checklist always matches the board being ordered.
"""
import argparse
import math
import os
import re
import sys

from . import datasheet as ds

TOL = 0.01  # resistor tolerance assumed for divider windows where the value names none (the boards use 1 %)


def _tol(*fps):
    """The worst tolerance among these resistors: "113k 0.1%" names its own."""
    t = [re.search(r"([\d.]+)\s*%", f.GetValue() or "") for f in fps]
    return max(float(m.group(1)) / 100 if m else TOL for m in t)


def _mm(v):
    import pcbnew
    return pcbnew.ToMM(v)


def _ohms(v):
    m = re.match(r"^\s*([\d.]+)\s*([kKmMR]?)", v or "")
    if not m:
        return None
    return float(m.group(1)) * {"k": 1e3, "K": 1e3, "M": 1e6, "m": 1e-3}.get(m.group(2), 1.0)


def _at(p):
    return f"{p.GetParentFootprint().GetReference()}.{p.GetNumber()} ({_mm(p.GetPosition().x):.1f}, {_mm(p.GetPosition().y):.1f})"


def _ibias(key, const, r, table):
    """Volts the feedback pin's bias current (either sign) puts on the output through the top resistor r."""
    return abs(ds.get(key, const, table).max) * r if const in table[key].get("constants", {}) else 0.0


def _divider(key, e, fb, netpads, table, const="VFB"):
    """(window, how, output net) from the resistor divider on an FB net and the part's VFB."""
    vfb = ds.get(key, const, table)
    top = bot = out = None
    for f, p in netpads.get(fb, []):
        if not f.GetReference().startswith("R"):
            continue
        other = next((q.GetNetname() for q in f.Pads() if q.GetNetname() != fb), None)
        if other == "GND":
            bot = f
        elif other:
            top, out = f, other
    if not (top and bot and _ohms(top.GetValue()) and _ohms(bot.GetValue())):
        return None, f"no two-resistor divider found on {fb}: check the output by hand", out
    rt, rb = _ohms(top.GetValue()), _ohms(bot.GetValue())
    t = _tol(top, bot)
    lo = vfb.min * (1 + rt * (1 - t) / (rb * (1 + t)))
    hi = vfb.max * (1 + rt * (1 + t) / (rb * (1 - t)))
    b = _ibias(key, const.replace("V", "I", 1), rt, table)
    lo, hi = lo - b, hi + b
    how = (f"{top.GetReference()} {top.GetValue()} / {bot.GetReference()} {bot.GetValue()} on {fb}, "
           f"{const} {vfb.min:g}-{vfb.max:g} V ({key}, datasheets.json), {t * 100:g} % resistors"
           + (f", {b * 1e3:.0f} mV for the pin's bias current" if b else ""))
    return (lo, hi), how, out


def _ref_divider(key, fb, netpads, table):
    """An adjustable LDO, either polarity: |VOUT| = |VREF| (1 + top/bottom), within its overall output accuracy."""
    top = bot = out = None
    for f, p in netpads.get(fb, []):
        if f.GetReference().startswith("R"):
            other = next((q.GetNetname() for q in f.Pads() if q.GetNetname() != fb), None)
            if other == "GND":
                bot = f
            elif other:
                top, out = f, other
    if not (top and bot and _ohms(top.GetValue()) and _ohms(bot.GetValue())):
        return None, f"no two-resistor divider found on {fb}: check the output by hand", out
    rt, rb = _ohms(top.GetValue()), _ohms(bot.GetValue())
    ref, acc = ds.get(key, "VREF", table).typ, ds.get(key, "VOUT_ACC", table)
    t = _tol(top, bot)
    ends = [ref * (1 + rt * (1 + s * t) / (rb * (1 - s * t))) * (1 + a / 100) for s, a in ((-1, acc.min), (1, acc.max))]
    b = _ibias(key, "IFB", rt, table)
    return (min(ends) - b, max(ends) + b), (f"{top.GetReference()} {top.GetValue()} / {bot.GetReference()} {bot.GetValue()} on {fb}, "
            f"VREF {ref:g} V, accuracy {acc.min:g}..{acc.max:g} % ({key}, datasheets.json), {t * 100:g} % resistors"
            + (f", {b * 1e3:.0f} mV for the pin's bias current" if b else "")), out


def _walk(f, net, netpads):
    """(resistance, far net, worst tolerance) from resistor f away from `net`, through nets that only join two resistors."""
    total, t = 0.0, 0.0
    while True:
        total, t = total + (_ohms(f.GetValue()) or 0.0), max(t, _tol(f))
        net = next(q.GetNetname() for q in f.Pads() if q.GetNetname() != net)
        pads = netpads.get(net, [])
        nxt = [g for g, _ in pads if g is not f and g.GetReference().startswith("R")]
        if len(pads) != 2 or len(nxt) != 1:
            return total, net, t
        f = nxt[0]


def _inverter(key, net, netpads, table):
    """A boost-inverter's negative output: VNEG = VFBN - (VREF - VFBN) x (FBN to output) / (FBN to VREF)."""
    fbn, vref = net("FBN"), net("VREF")
    top = bot = out = None
    tol = 0.0
    for f, _ in netpads.get(fbn, []):
        if f.GetReference().startswith("R"):
            r, far, t = _walk(f, fbn, netpads)
            tol = max(tol, t)
            if far == vref:
                bot = r
            else:
                top, out = r, far
    if not (top and bot):
        return None, f"no divider found on {fbn}: check the output by hand", out
    r, f = ds.get(key, "VREF", table), ds.get(key, "VFBN", table)
    k = top / bot
    hi = f.max - (r.min - f.max) * k * (1 - tol) / (1 + tol)
    lo = f.min - (r.max - f.min) * k * (1 + tol) / (1 - tol)
    b = _ibias(key, "IFBN", top, table)
    return (lo - b, hi + b), (f"{top / 1e3:g}k / {bot / 1e3:g}k on {fbn}, VREF {r.min:g}-{r.max:g} V, VFBN {f.min * 1e3:g} to "
            f"{f.max * 1e3:g} mV ({key}, datasheets.json), {tol * 100:g} % resistors"
            + (f", {b * 1e3:.0f} mV for the pin's bias current" if b else "")), out


def build(pcb, table=None, ilimit=100):
    import pcbnew
    from .gndvia import resolve
    from .layoutrules import load_accept
    table = table or ds.load()
    b = pcbnew.LoadBoard(pcb)
    fps = sorted(b.GetFootprints(), key=lambda f: f.GetReference())
    netpads = {}
    for fp in fps:
        for p in fp.Pads():
            netpads.setdefault(p.GetNetname(), []).append((fp, p))

    def probe(net):
        """A good probe point on a net: a capacitor pad on it (largest pad first), else any pad."""
        caps = [(f, p) for f, p in netpads.get(net, []) if f.GetReference().startswith("C")]
        cand = caps or netpads.get(net, [])
        if not cand:
            return "(no pad)"
        f, p = max(cand, key=lambda fp_: _mm(fp_[1].GetSize().x) * _mm(fp_[1].GetSize().y))
        return _at(p)

    rails, sw, uncovered, mcu = [], [], [], []
    for fp in fps:
        ref = fp.GetReference()
        if not ref.startswith("U"):
            continue
        key = resolve(fp, table)
        if not key:
            uncovered.append(f"{ref} {fp.GetValue()}")
            continue
        e = table[key]
        role = e.get("role", "")
        pins = ds.pins(key, table)
        bypad = {p.GetNumber(): p for p in fp.Pads()}
        net = lambda fn: next((bypad[n].GetNetname() for n in pins.get(fn, []) if n in bypad), None)
        if role == "controller" and "VFB" in e.get("constants", {}):
            fb = net("FB")
            window, how, out = _divider(key, e, fb, netpads, table)
            rails.append((out or "?", f"{ref} {key} output", window, how, probe(out) if out else "?"))
            continue
        if role == "boost-inverter":
            fbp = net("FBP")
            window, how, out = _divider(key, e, fbp, netpads, table, "VFBP")
            rails.append((out or "?", f"{ref} {key} positive output", window, how, probe(out) if out else "?"))
            window, how, out = _inverter(key, net, netpads, table)
            rails.append((out or "?", f"{ref} {key} negative output", window, how, probe(out) if out else "?"))
            sw += [(ref, key, net("INP"), None), (ref, key, net("OUTN"), net("INN"))]
            continue
        if role in ("buck", "boost", "buck-boost"):
            swn = net("SW") or net("L1")
            vin = net("VIN")
            out = None
            if swn:
                for f, p in netpads.get(swn, []):
                    if f.GetReference().startswith("L"):
                        out = next((q.GetNetname() for q in f.Pads() if q.GetNetname() != swn), None)
            window, how = None, ""
            fb = net("FB")
            if e.get("fixed_output"):
                how = "fixed-output part: see its datasheet's output accuracy"
            elif fb and "VFB" in e.get("constants", {}):
                window, how, o2 = _divider(key, e, fb, netpads, table)
                out = out or o2
            rails.append((out or "?", f"{ref} {key} output", window, how, probe(out) if out else "?"))
            sw.append((ref, key, swn, vin))
        elif role in ("ldo", "charger"):
            cname = "VOUT" if role == "ldo" else "VFLOAT"
            out = next((net(f) for f in (("VOUT", "OUT") if role == "ldo" else ("BAT", "OUT")) if net(f)), None)
            window, how = None, ""
            c = e.get("constants", {})
            if cname in c and c[cname].get("unit") == "V":
                w = ds.get(key, cname, table)
                if w.min is not None and w.max is not None:
                    window, how = (w.min, w.max), f"{cname} {w.min:g}-{w.max:g} V ({key}, datasheets.json)"
            elif role == "ldo" and "VOUT_ACC" in c and e.get("nominal_v"):
                w = ds.get(key, "VOUT_ACC", table)
                nom = e["nominal_v"]
                window = (nom * (1 + (w.min or -abs(w.max)) / 100), nom * (1 + (w.max or abs(w.min)) / 100))
                how = f"{nom:g} V nominal, accuracy {w.min:g}..{w.max:g} % ({key}, datasheets.json)"
                reg = sum(ds.get(key, n, table).max for n in ("LOAD_REG", "LINE_REG") if c.get(n, {}).get("unit") == "V")
                if reg:   # the accuracy is at a light load: a good part under load may sit this much off it
                    window = (window[0] - reg, window[1] + reg)
                    how += f", widened {reg * 1e3:g} mV for load and line regulation"
            elif role == "ldo" and "VREF" in c and "VOUT_ACC" in c and net("FB"):
                window, how, o2 = _ref_divider(key, net("FB"), netpads, table)
                out = out or o2
            what = f"{ref} {key} {'output' if role == 'ldo' else 'battery regulation (with a battery fitted, at end of charge)'}"
            rails.append((out or "?", what, window, how or "no guaranteed output row in datasheets.json: record it",
                          probe(out) if out else "?"))
        elif role == "efuse":
            rails.append((net("OUT") or "?", f"{ref} {key} output (follows its input once enabled)", None,
                          "should equal the input minus I x RON", probe(net("OUT")) if net("OUT") else "?"))
        elif role == "mcu":
            v = e.get("constants", {}).get("VDD") and ds.get(key, "VDD", table)
            supply = next((n for n in {p.GetNetname() for p in fp.Pads()} if n and n != "GND"
                           and len(netpads.get(n, [])) > 3 and re.search(r"3V3|VDD|3\.3", n)), None)
            mcu.append((ref, key, supply, v))

    errors = []
    for ref, key, supply, v in mcu:
        for net, what, window, how, at in rails:
            if v and window and net == supply and (window[0] < v.min or window[1] > v.max):
                errors.append(f"{net} ({what}) is {window[0]:.3f}-{window[1]:.3f} V on guaranteed figures, outside "
                              f"{ref} {key}'s {v.min:.1f}-{v.max:.1f} V ({how})")
    L = [f"# Bring-up checklist: {os.path.basename(pcb)[:-10]}",
         "",
         "Generated by `python3 -m edgecoil_pcb.bringup` from the board and `datasheets.json`; do not edit by hand.",
         "Positions are board coordinates in mm (as in KiCad). Record every reading; a reading outside its",
         "window stops the bring-up there.",
         "",
         "## 1. Unpowered: no shorts",
         "",
         "Meter on resistance, black lead on GND. A rail reading under about 10 ohm is a short: find it before",
         "powering. Note each value (capacitors charge, so read after it settles).",
         ""]
    seen = []
    for r in rails:
        if r[0] not in seen and r[0] != "?":
            seen.append(r[0])
    for ref, key, swn, vin in sw:
        for n in (vin,):
            if n and n not in seen:
                seen.append(n)
    for ref, key, supply, v in mcu:
        if supply and supply not in seen:
            seen.append(supply)
    neg = {net for net, _, window, _, _ in rails if window and window[1] < 0}
    for n in seen:
        L.append(f"- [ ] {n} to GND at {probe(n)}: ____ ohm" + (" (a negative rail: red lead on GND, black on the rail, "
                 "or the meter turns its diodes on)" if n in neg else ""))
    L += ["", "## 2. First power, current limited", "",
          "Bench supply at the board's lowest input (5 V for a USB-C board, no PD contract yet), current limit",
          f"{ilimit} mA. Record the current. A board that hits the limit or warms anywhere: power off, find why.",
          "", "- [ ] input current at 5 V: ____ mA", ""]
    L += ["## 3. Rails", ""]
    for net, what, window, how, at in rails:
        sep = " to " if window and window[0] < 0 else "-"
        w = f"expect **{window[0]:.3f}{sep}{window[1]:.3f} V**" if window else "record the reading"
        L.append(f"- [ ] {net} ({what}) at {at}: {w}. ____ V")
        if how:
            L.append(f"  - {'window from ' if window else ''}{how}")
    for ref, key, supply, v in mcu:
        if supply and v:
            L.append(f"- [ ] {supply} at {ref} ({key}): must be inside the MCU's {v.min:.1f}-{v.max:.1f} V (datasheets.json). ____ V")
    if sw:
        L += ["", "## 4. Switching regulators (oscilloscope, short ground spring, not the long lead)", "",
              f"Full load can draw more than section 2's {ilimit} mA: raise the supply's current limit first, once section 3 has passed.", ""]
        for ref, key, swn, vin in sw:
            sp = next((p for f, p in netpads.get(swn, []) if f.GetReference().startswith("L")), None)
            L.append(f"- [ ] {ref} {key}: switch node {swn} at {_at(sp) if sp else '?'}: clean edges, ringing "
                     f"settles within a few cycles, steady frequency at light and full load. Peak ____ V, ring ____ V")
            if vin:
                L.append(f"- [ ] {ref}: input ripple on {vin} at {probe(vin)}, at full load: ____ mV p-p")
    acc = load_accept(pcb)
    if acc:
        L += ["", "## 5. Accepted layout misses: watch these", ""]
        for (at, rule), a in sorted(acc.items()):
            L.append(f"- {at} ({rule}, accepted up to {a['max_mm']} mm): {a['reason']}")
    if uncovered:
        L += ["", "## Not covered (no datasheets.json entry): check these parts by hand", "",
              ", ".join(uncovered)]
    if errors:
        L[1:1] = ["", "**DESIGN ERRORS (fix before ordering):**", ""] + [f"- {x}" for x in errors]
    return "\n".join(L) + "\n", errors


def main(argv=None):
    ap = argparse.ArgumentParser(prog="edgecoil_pcb.bringup", description=__doc__.split("\n\n")[0])
    ap.add_argument("pcb")
    ap.add_argument("--out")
    ap.add_argument("--check", help="fail if this committed file differs from what the board generates")
    ap.add_argument("--ilimit", type=int, default=100, metavar="MA",
                    help="first-power current limit, above what the board draws at rest (default 100)")
    a = ap.parse_args(argv)
    text, errors = build(a.pcb, ilimit=a.ilimit)
    for x in errors:
        print("FAIL:", x, file=sys.stderr)
    if a.check:
        if not os.path.exists(a.check) or open(a.check).read() != text:
            print(f"{a.check} is stale: regenerate with python3 -m edgecoil_pcb.bringup {a.pcb} --out {a.check}")
            return 1
        print(f"bringup: {a.check} matches the board")
        return 1 if errors else 0
    if a.out:
        open(a.out, "w").write(text)
    else:
        sys.stdout.write(text)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
