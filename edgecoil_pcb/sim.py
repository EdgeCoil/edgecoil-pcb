# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Running ngspice decks for a board simulation, and Monte Carlo over them.

    from edgecoil_pcb import sim
    meas, log = sim.run("out/s1.cir", deck)                  # every `.meas` result, by name
    res = sim.monte_carlo(corners, 200, build, "out/mc")     # [(corner index, run, meas)]

`build(ci, i, rng)` returns the deck for corner `ci`, run `i`, drawing every tolerance from `rng`.
Each run's generator is seeded from (seed_base, ci, i), so a run on routed copper and its lumped
twin draw the same parts and differ only by the copper, as in the wiegand-bridge Lite's sim1 (6,400
runs): run the twins as two calls with the same corners, seed_base and n, the build swapping the
copper include, into different outdirs (decks are named by corner and run). Decks that measured nothing (a
failed run) are kept with their log; the rest are deleted. Three workers by default: a 4-core / 8 GB
container runs three ngspice at a time comfortably, and more starves the host (pcb-review).
"""
import os
import random
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor


def run(path, text, timeout=1800):
    """Write the deck to `path`, run ngspice in batch mode, keep its log beside it, return ({meas: value}, log)."""
    open(path, "w").write(text)
    try:
        r = subprocess.run(["ngspice", "-b", path], capture_output=True, text=True, timeout=timeout)
        out, log = r.stdout, r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:   # a stalled run is a failed run, not the end of a Monte Carlo
        out = ""
        log = f"TIMEOUT after {timeout} s\n" + "".join(x.decode(errors="replace") if isinstance(x, bytes) else (x or "")
                                                    for x in (e.stdout, e.stderr))
    open(os.path.splitext(path)[0] + ".log", "w").write(log)
    # only the names the deck (and the files it includes) declares: ngspice also prints "Stack = 0" and
    # the like in the same form
    texts, seen = [text], set()
    for inc in re.findall(r"^\s*\.inc\w*\s+\"?([^\s\"]+)", text, re.M | re.I):
        p = inc if os.path.isabs(inc) else os.path.join(os.path.dirname(os.path.abspath(path)), inc)
        if p not in seen and os.path.exists(p):
            seen.add(p)
            texts.append(open(p, errors="replace").read())
    names = set()
    for t in texts:
        names |= {n.lower() for n in re.findall(r"^\s*\.?meas\w*\s+\w+\s+(\w+)", t, re.M | re.I)}
    meas = {}
    for k, v in re.findall(r"^(\w+)\s+=\s+([-\d.e+]+|[-+]?inf|nan)\b", out, re.M | re.I):
        if k.lower() not in names:
            continue
        try:
            meas[k] = float(v)
        except ValueError:
            pass
    return meas, log


def monte_carlo(corners, n, build, outdir, workers=3, seed_base=1000, keep_failures=True):
    """Run `n` draws at each corner; return [(ci, i, meas)], meas {} for a run that measured nothing."""
    os.makedirs(outdir, exist_ok=True)

    def one(job):
        ci, i = job
        deck = build(ci, i, random.Random(f"{seed_base}:{ci}:{i}"))   # str seeds are deterministic
        path = os.path.join(outdir, f"c{ci}_{i:03d}.cir")
        m, _ = run(path, deck)
        if m or not keep_failures:
            for p in (path, os.path.splitext(path)[0] + ".log"):
                if os.path.exists(p):
                    os.remove(p)
        return ci, i, m
    jobs = [(ci, i) for ci in range(len(corners)) for i in range(n)]
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, jobs))


def worst(results, key, lowest=False):
    """The worst value of one measurement over every run that measured it, and the run it came from."""
    rows = [(m[key], ci, i) for ci, i, m in results if key in m]
    return (min if lowest else max)(rows) if rows else None
