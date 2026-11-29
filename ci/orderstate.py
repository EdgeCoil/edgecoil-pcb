# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""CI: orderstate passes a recorded order and fails each way the record can be wrong.

    python3 ci/orderstate.py

The fault it exists for: a board ordered from files built outside the repo, while ORDERING.md still
said "not ready" (2026-11).
"""
import hashlib
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from edgecoil_pcb import orderstate  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    g = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True, text=True).stdout.strip()
    g("init", "-q")
    rel = os.path.join(d, "hardware", "b", "release", "rev-A")
    os.makedirs(rel)
    open(os.path.join(rel, "b-gerbers.zip"), "wb").write(b"zip")
    open(os.path.join(rel, "SHA256SUMS"), "w").write(f"{hashlib.sha256(b'zip').hexdigest()}  b-gerbers.zip\n")
    o = os.path.join(d, "ORDERING.md")
    open(o, "w").write("# Ordering\n\n**Status:** not ready\n")
    g("add", "-A")
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    c = g("rev-parse", "--short", "HEAD")

    def st(line):
        open(o, "w").write(f"# Ordering\n\n{line}\n")
        return orderstate.check(d)[0]
    assert st("**Status:** not ready") == []
    assert st(f"**Status:** ready: rev-A ({c})") == []
    assert st(f"**Status:** ordered 2026-11-23: rev-A ({c}), 2 assembled -- quote 1234") == []
    assert st("Rev A is ready to order.")                       # no status line
    assert st(f"**Status:** ordered: rev-A ({c})")               # no date, no quantity
    assert st("**Status:** files sent 2026-11-22: rev-B (abcdef1)")  # no such release, no such commit
    assert st("**Status:** files sent 2026-11-22: rev-A (abcdef1)")  # no such commit
    open(os.path.join(rel, "b-gerbers.zip"), "wb").write(b"rebuilt")
    assert any("does not match" in p for p in st(f"**Status:** ordered 2026-11-23: rev-A ({c}), 2 assembled"))
print("orderstate: OK (recorded states pass; missing line, malformed line, unknown release, unknown commit, changed file fail)")
