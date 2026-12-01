# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""route.lost_pour_limit: a board's pour-accept.json raises the lost-pour limit to its measured figure, never lowers
it, and is refused without a reason.

    python3 ci/pour_accept.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from edgecoil_pcb import route as R  # noqa: E402

fails = []
with tempfile.TemporaryDirectory() as d:
    pcb = os.path.join(d, "b.kicad_pcb")
    acc = os.path.join(d, "pour-accept.json")
    if R.lost_pour_limit(pcb) != R.LOST_POUR:
        fails.append("no file: not LOST_POUR")
    json.dump({"max_mm2": 21.0, "reason": "inner slivers"}, open(acc, "w"))
    if R.lost_pour_limit(pcb) != 21.0:
        fails.append("an accept of 21 mm2 did not raise the limit to 21")
    json.dump({"max_mm2": 1.0, "reason": "lower"}, open(acc, "w"))
    if R.lost_pour_limit(pcb) != R.LOST_POUR:
        fails.append("an accept below LOST_POUR lowered the limit")
    json.dump({"max_mm2": 21.0}, open(acc, "w"))
    try:
        R.lost_pour_limit(pcb)
        fails.append("an accept without a reason was taken")
    except SystemExit:
        pass
print("\n".join(fails) or "pour_accept: 4 cases ok")
sys.exit(1 if fails else 0)
