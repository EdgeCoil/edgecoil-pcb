# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""CI: the datasheet table is well formed, its lint finds a duplicated constant, and gndvia passes the
buck block and fails it with its hot-loop ground vias removed.

    python3 ci/gndvia_datasheet.py

The planted gndvia fault is the one a fault-planting audit used (2026-11-29): the buck's input-loop
ground vias removed. DRC, ERC, parity and two independent audits all passed it. The PDFs are not in
CI (vendor copyright), so `datasheet verify` runs only where $EDGECOIL_DATASHEETS has them.
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from edgecoil_pcb import datasheet as ds, gndvia  # noqa: E402

t = ds.load()
ROLES = {"buck", "boost", "buck-boost", "boost-inverter", "controller", "efuse", "pd-sink", "mcu", "ldo", "charger", "other"}
for k, e in t.items():
    assert set(e["doc"]) >= {"file", "sha256", "id", "url"} and len(e["doc"]["sha256"]) == 64, k
    assert e.get("role") in ROLES, (k, e.get("role"))
    if e["role"] in ("buck", "boost", "buck-boost"):
        assert "SW" in e["pins"] or "L1" in e["pins"], (k, "a switcher's pins name its switch node")
        assert {"buck": "VIN", "boost": "VOUT", "buck-boost": "VIN"}[e["role"]] in e["pins"] or e["role"] == "boost", k
    if e["role"] in gndvia.HOT:
        assert all(f in e["pins"] for f in gndvia.HOT[e["role"]]) or e["role"] == "boost", (k, "hot-loop pins in the pin table")
    for n, c in e.get("constants", {}).items():
        assert isinstance(c["page"], int) and c["row"] and len(c["printed"]) == 3, (k, n)
        w = ds.get(k, n, t)
        assert [v for v in (w.min, w.typ, w.max) if v is not None] == sorted(v for v in (w.min, w.typ, w.max) if v is not None), (k, n, w)
assert ds.get("AP63301WU-7", "VFB", t)[:3] == (0.792, 0.8, 0.808)

with tempfile.TemporaryDirectory() as d:
    py = os.path.join(d, "thr.py")
    open(py, "w").write('"""VFB 0.792"""\nv = (0.792 * 2, 0.808)  # 0.808 in a comment\nx = 0.8\nok = 0.792  # ds-ok: quoted\n')
    p = ds.lint([py], ["AP63301WU-7"], t)
    assert len(p) == 2 and all(":2:" in x for x in p), p
    inc = os.path.join(d, "m.inc")
    open(inc, "w").write("* vref 0.792\n.param a=792m b=0.5\n")
    assert len(ds.lint([inc], ["AP63301WU-7"], t)) == 1
    assert ".param AP63301WU_7_VFB_MIN=0.792" in ds.spice(["AP63301WU-7"], t)

    if os.path.isdir(ds.store()):
        assert ds.verify(table=t) == [], ds.verify(table=t)
        import copy
        bad = copy.deepcopy(t)
        bad["AP63301WU-7"]["layout"][0]["quote"] = "Place the input capacitors anywhere convenient."
        assert any("quote is not on" in x for x in ds.verify(["AP63301WU-7"], bad)), "a changed layout quote must fail"
    for k, e in t.items():
        for r in e.get("layout", []):
            assert r["rule"] in ("cap_at_pins", "cap_gnd_via", "gnd_via_at_pin", "parts_near_pin", "thermal_vias"), (k, r["rule"])
            assert r.get("basis") and r.get("quote") and isinstance(r.get("page"), int), (k, r)

    # gndvia on the buck block's own board, then with the vias at its hot-loop ground pads removed
    env = dict(os.environ, DRC_DUMP=os.path.join(d, "buck"), PYTHONPATH=ROOT)
    subprocess.run([sys.executable, os.path.join(ROOT, "blocks/tests/drc_block.py"), os.path.join(ROOT, "blocks/buck-ap63203")],
                   env=env, check=True, capture_output=True)
    pcb = os.path.join(d, "buck.kicad_pcb")
    fails, notes, rows = gndvia.check(pcb, table=t)
    assert not fails and len(rows) == 3, (fails, rows)

    import pcbnew
    b = pcbnew.LoadBoard(pcb)
    pads = [p for fp in b.GetFootprints() if fp.GetReference()[0] in "UC" for p in fp.Pads() if p.GetNetname() == "GND"]
    gone = 0
    for v in [t_ for t_ in b.GetTracks() if t_.GetClass() == "PCB_VIA" and t_.GetNetname() == "GND"]:
        if any((v.GetPosition() - p.GetPosition()).EuclideanNorm() < pcbnew.FromMM(1.6) for p in pads):
            b.Remove(v)
            gone += 1
    planted = os.path.join(d, "planted.kicad_pcb")
    b.Save(planted)
    # a second LoadBoard in one process can come back as a bare SwigPyObject: check it in a fresh one
    def run(*extra):
        r = subprocess.run([sys.executable, "-m", "edgecoil_pcb.gndvia", planted, *extra], cwd=ROOT,
                           capture_output=True, text=True)
        return r.returncode, [ln for ln in r.stdout.splitlines() if ln.startswith("FAIL:")]
    rc, fails = run()
    assert gone and rc == 1 and len(fails) >= 2 and any("U5.4 " in f for f in fails), (gone, rc, fails)
    nfail = len(fails)
    rc, _ = run(*[f"--accept={f.split()[1]}=test" for f in fails])
    assert rc == 0
    # layoutrules: the block board passes; the planted copy fails its GND-pin rule
    lr = lambda pcb_: subprocess.run([sys.executable, "-m", "edgecoil_pcb.layoutrules", pcb_], cwd=ROOT,
                                     capture_output=True, text=True)
    r0, r1 = lr(pcb), lr(planted)
    assert r0.returncode == 0, r0.stdout
    assert r1.returncode == 1 and "cap_gnd_via" in r1.stdout, r1.stdout
    # mutate: planting the hot-loop via fault in the block board is caught
    m = subprocess.run([sys.executable, "-m", "edgecoil_pcb.mutate", pcb, "--sites", "1"], cwd=ROOT,
                       capture_output=True, text=True)
    hot = [ln for ln in m.stdout.splitlines() if ln.startswith("drop_hot_vias")]
    assert hot and "caught by" in hot[0], m.stdout[-1500:]
    # pourmesh: removing the hot-loop vias raises the ground-path inductance it measures
    def pm(pcb_):
        r = subprocess.run([sys.executable, "-m", "edgecoil_pcb.pourmesh", pcb_, "--pads", "U5.4", "--margin", "6"],
                           cwd=ROOT, capture_output=True, text=True)
        ln = [x for x in r.stdout.splitlines() if x.strip().startswith("U5.4")]
        assert ln, r.stdout[-600:] + r.stderr[-600:]
        return float(ln[0].split("L")[1].split()[0])
    l0, l1 = pm(pcb), pm(planted)
    assert l1 > 1.3 * l0, (l0, l1)
    # bringup: the block board's checklist names its rail and switch node
    br = subprocess.run([sys.executable, "-m", "edgecoil_pcb.bringup", pcb], cwd=ROOT, capture_output=True, text=True)
    assert br.returncode == 0 and "## 4. Switching regulators" in br.stdout and "AP63203WU-7" in br.stdout, br.stdout[-800:]

print(f"pourmesh U5.4: {l0:.2f} nH -> {l1:.2f} nH with the vias removed")
print(f"gndvia_datasheet: OK ({len(t)} table entries well formed; lint finds the duplicate; gndvia passes the buck block, "
      f"fails {nfail} of its 3 pads with {gone} hot-loop vias removed)")
sys.stdout.flush()
os._exit(0)   # pcbnew can segfault freeing a board whose vias were removed (CI's KiCad image)
