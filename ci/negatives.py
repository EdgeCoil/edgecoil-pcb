# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Negative controls for CI: plant a fault in a copy of a block and require each block test to fail.

    python3 ci/negatives.py

A test that has never failed hasn't been tested. Each case writes a mutated copy to a temporary
directory, runs the test on it, and exits 1 if the test passes the fault. The committed blocks are
never touched.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLOCKS = os.path.join(ROOT, "blocks")
env = dict(os.environ, PYTHONPATH=ROOT + os.pathsep + os.environ.get("PYTHONPATH", ""))


def run(cmd):
    return subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)


def mutated_block(tmp, name, change):
    d = os.path.join(tmp, name)
    shutil.copytree(os.path.join(BLOCKS, name), d)
    p = os.path.join(d, "block.json")
    b = json.load(open(p))
    change(b)
    json.dump(b, open(p, "w"), indent=1)
    return d


def move_track(b):  # the first track 20 mm to the side, clear of every pad
    t = b["copper"][0]
    for k in ("start", "end"):
        t[k] = [t[k][0] + 20_000_000, t[k][1]]


def stack_parts(b):  # the second part placed on top of the first: courtyards overlap
    b["parts"][1]["at"] = list(b["parts"][0]["at"])


failures = []
with tempfile.TemporaryDirectory() as tmp:
    cases = [
        ("selftest: a track moved 20 mm",
         ["python3", "-m", "edgecoil_pcb.blocks", "selftest", mutated_block(tmp, "ldo-ldl1117", move_track)]),
    ]
    nolib = mutated_block(os.path.join(tmp, "nolib"), "rtc-pcf85063a", lambda b: None)
    shutil.rmtree(os.path.join(nolib, "lib"))
    cases.append(("selftest: a block's bundled library removed",
                  ["python3", "-m", "edgecoil_pcb.blocks", "selftest", nolib]))
    d = mutated_block(os.path.join(tmp, "drc"), "ldo-ldl1117", stack_parts)
    cases.append(("drc_block: two parts stacked",
                  ["python3", "blocks/tests/drc_block.py", os.path.join(BLOCKS, "ldo-ldl1117"),
                   os.path.join(d, "block.json")]))
    # The wiegand-bridge Lite blocks: what drc_block lets a block declare must not let anything else through.
    def drop_accepted(b):   # the buck's two accepted courtyard overlaps forgotten
        b.pop("accepted_drc")

    def stale_accepted(b):  # an accepted entry naming parts that do not overlap
        b["accepted_drc"].append({"type": "courtyards_overlap", "items": ["Footprint C4", "Footprint U2"], "reason": "x"})

    def unmark_escape(b):   # the port via that the board joins on another layer, no longer marked
        for i in b["copper"]:
            i.pop("escape", None)

    def board_clearance(b):  # the block's own 0.15 mm clearance dropped: the toolkit's 0.2 mm applies
        b.pop("min_clearance")
    for label, name, change in (("drc_block: accepted overlaps dropped", "buck-ap63200", drop_accepted),
                                ("drc_block: a stale accepted entry", "buck-ap63200", stale_accepted),
                                ("drc_block: an escape via unmarked", "input-protect-12v", unmark_escape),
                                ("drc_block: the block's clearance dropped", "rs485-thvd1420", board_clearance)):
        d = mutated_block(os.path.join(tmp, label.split(": ")[1].replace(" ", "_")), name, change)
        cases.append((label, ["python3", "blocks/tests/drc_block.py", os.path.join(BLOCKS, name),
                              os.path.join(d, "block.json")]))
    # jlc_parts with JLC's answer planted (no network): a Standard-only part must fail.
    bom = os.path.join(tmp, "bom.csv")
    open(bom, "w").write("Comment,Designator,Footprint,LCSC Part #\nS3,U1,X,C2913204\n")
    stub = ("import sys; from edgecoil_pcb import jlc_parts as J; "
            "r, f = J.check(sys.argv[1], 5, lambda c: {'componentCode': c, 'stockCount': 9999, "
            "'componentLibraryType': 'expand', 'componentProductType': 2}); print(chr(10).join(f)); sys.exit(1 if f else 0)")
    cases.append(("jlc_parts: a Standard-only module", ["python3", "-c", stub, bom]))
    # viapad: a via planted in a pad of a board the block test builds (the LDO block, DRC_DUMP keeps it).
    dump = os.path.join(tmp, "ldo-drc")
    plant = ("import sys, pcbnew; b = pcbnew.LoadBoard(sys.argv[1]); "
             "p = b.FindFootprintByReference('C1').Pads()[0]; v = pcbnew.PCB_VIA(b); v.SetPosition(p.GetPosition()); "
             "v.SetWidth(pcbnew.FromMM(0.6)); v.SetDrill(pcbnew.FromMM(0.3)); v.SetNet(p.GetNet()); b.Add(v); "
             "b.Save(sys.argv[1] + '.via.kicad_pcb')")
    cases.append(("viapad: a via in C1's pad",
                  ["bash", "-c", f"DRC_DUMP={dump} python3 blocks/tests/drc_block.py {os.path.join(BLOCKS, 'ldo-ldl1117')} >/dev/null 2>&1; "
                                 f"python3 -c \"{plant}\" {dump}.kicad_pcb && python3 -m edgecoil_pcb.viapad {dump}.kicad_pcb.via.kicad_pcb"]))
    # check_models reads the blocks next to it, so it runs from a copy of the whole blocks tree.
    copy = os.path.join(tmp, "models", "blocks")
    shutil.copytree(BLOCKS, copy)
    inc = os.path.join(copy, "esp32-c3-wroom-02", "model.inc")
    text = open(inc).read()
    assert "R6 3v3 en 10000" in text, "negatives: the R6 line moved; update this control"
    open(inc, "w").write(text.replace("R6 3v3 en 10000", "R6 3v3 en 11000"))
    cases.append(("check_models: R6 10k -> 11k", ["python3", os.path.join(copy, "tests", "check_models.py")]))

    # Each fault must be caught for its own reason, not by a crash: the expected words in the output.
    expect = {cases[0][0]: "reaches no pad", cases[1][0]: "needs library", cases[2][0]: "courtyard",
              cases[3][0]: "courtyard", cases[4][0]: "stale", cases[5][0]: "via_dangling",
              cases[6][0]: "clearance", cases[7][0]: "Standard-only", cases[8][0]: "mask opening",
              cases[9][0]: " BAD "}
    for label, cmd in cases:
        r = run(cmd)
        why = r.stdout + r.stderr
        if r.returncode != 0 and expect[label].lower() not in why.lower():
            failures.append(label)
            print(f"negatives: failed for the wrong reason: {label}\n{why[-800:]}")
            continue
        if r.returncode == 0:
            failures.append(label)
            print(f"negatives: PASSED A PLANTED FAULT: {label}\n{r.stdout[-800:]}")
        else:
            print(f"negatives: caught  {label}")

sys.exit(1 if failures else 0)
