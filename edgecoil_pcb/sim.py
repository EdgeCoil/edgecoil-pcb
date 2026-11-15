# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Running ngspice decks for a board simulation, and Monte Carlo over them.

    from edgecoil_pcb import sim
    meas, log = sim.run("out/s1.cir", deck)                  # every `.meas` result, by name
    res = sim.monte_carlo(corners, 200, build, "out/mc")     # [(corner index, run, meas)]

`build(ci, i, rng)` returns the deck for corner `ci`, run `i`, drawing every tolerance from `rng`.
Each run's generator is seeded with `seed_base * ci + i`, so a run on routed copper and its lumped
twin (the same build with the copper include swapped) draw the same parts and differ only by the
copper: what the wiegand-bridge Lite's sim1 did for its 6,400 runs. Decks that measured nothing (a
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
    r = subprocess.run(["ngspice", "-b", path], capture_output=True, text=True, timeout=timeout)
    log = r.stdout + r.stderr
    open(os.path.splitext(path)[0] + ".log", "w").write(log)
    # only the names the deck declares (ngspice also prints "Stack = 0" and the like in the same form)
    names = {n.lower() for n in re.findall(r"^\s*\.meas\w*\s+\w+\s+(\w+)", text, re.M | re.I)}
    if re.search(r"^\s*meas\s", text, re.M | re.I):   # .control-block meas statements
        names |= {n.lower() for n in re.findall(r"^\s*meas\s+\w+\s+(\w+)", text, re.M | re.I)}
    meas = {}
    for k, v in re.findall(r"^(\w+)\s+=\s+([-\d.e+]+)", r.stdout, re.M):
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
        deck = build(ci, i, random.Random(seed_base * ci + i))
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
