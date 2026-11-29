# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""A board's order state is written in its repo, and the files it names are the ones committed.

Why: a board was called ready to order in one session, its fab files built outside the repo and handed
over, and it was ordered; ORDERING.md still said "Not ready to order yet", so the next session took it
for unordered and advised as if it could still be changed. Order state that lives only in a chat is
lost with the chat.

ORDERING.md (at the repo root or in hardware/) must carry exactly one status line, the first line that
starts with `**Status:**`, in one of these forms:

    **Status:** not ready
    **Status:** ready: <rev> (<commit>)
    **Status:** files sent <YYYY-MM-DD>: <rev> (<commit>)
    **Status:** ordered <YYYY-MM-DD>: <rev> (<commit>), <n> assembled

where <rev> names a committed release folder `**/release/<rev>/` holding the upload files and a
SHA256SUMS that matches them, and <commit> is the commit they were built from (checked to exist when
run inside a git clone). Free text may follow on the same line after ` -- `.

    python3 -m edgecoil_pcb.orderstate <repo dir>      exit 1 on a missing or malformed state
"""
import glob
import hashlib
import os
import re
import subprocess
import sys

STATES = re.compile(
    r"^\*\*Status:\*\*\s+(?:"
    r"(?P<notready>not ready)"
    r"|(?P<ready>ready): (?P<rev1>[\w.-]+) \((?P<c1>[0-9a-f]{7,40})\)"
    r"|(?P<sent>files sent) (?P<d2>\d{4}-\d{2}-\d{2}): (?P<rev2>[\w.-]+) \((?P<c2>[0-9a-f]{7,40})\)"
    r"|(?P<ordered>ordered) (?P<d3>\d{4}-\d{2}-\d{2}): (?P<rev3>[\w.-]+) \((?P<c3>[0-9a-f]{7,40})\), (?P<n>\d+|\?) assembled"
    r")(?:\s+--\s.*)?\s*$")


def find_ordering(repo):
    for p in (os.path.join(repo, "ORDERING.md"), os.path.join(repo, "hardware", "ORDERING.md")):
        if os.path.exists(p):
            return p
    return None


def check(repo):
    """(problems, state description)."""
    p = find_ordering(repo)
    if not p:
        return ["no ORDERING.md at the repo root or in hardware/"], None
    lines = [ln for ln in open(p) if ln.startswith("**Status:**")]
    if not lines:
        return [f"{os.path.relpath(p, repo)}: no '**Status:**' line (see edgecoil_pcb.orderstate for the forms)"], None
    m = STATES.match(lines[0].strip())
    if not m:
        return [f"{os.path.relpath(p, repo)}: status line not in a known form: {lines[0].strip()[:120]}"], None
    if m.group("notready"):
        return [], "not ready"
    rev = m.group("rev1") or m.group("rev2") or m.group("rev3")
    commit = m.group("c1") or m.group("c2") or m.group("c3")
    state = (m.group("ready") or m.group("sent") or m.group("ordered")) + f" {rev} ({commit})"
    probs = []
    dirs = [d for d in glob.glob(os.path.join(repo, "**", "release", rev), recursive=True) if os.path.isdir(d)]
    if len(dirs) != 1:
        probs.append(f"release folder release/{rev}/ found {len(dirs)} times (want exactly one, committed)")
    else:
        sums = os.path.join(dirs[0], "SHA256SUMS")
        if not os.path.exists(sums):
            probs.append(f"{os.path.relpath(sums, repo)} missing")
        else:
            listed = 0
            for ln in open(sums):
                if not ln.strip():
                    continue
                h, name = ln.split(None, 1)
                name = name.strip().lstrip("*")
                f = os.path.join(dirs[0], name)
                listed += 1
                if not os.path.exists(f):
                    probs.append(f"release/{rev}/{name} listed in SHA256SUMS but missing")
                elif hashlib.sha256(open(f, "rb").read()).hexdigest() != h:
                    probs.append(f"release/{rev}/{name} does not match SHA256SUMS")
            if not listed:
                probs.append(f"release/{rev}/SHA256SUMS lists no files")
    if os.path.isdir(os.path.join(repo, ".git")) or os.path.isfile(os.path.join(repo, ".git")):
        r = subprocess.run(["git", "-C", repo, "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True)
        if r.returncode:
            probs.append(f"commit {commit} named in the status line is not in this repo")
    return probs, state


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__.split("\n\n")[-1].strip())
        return 2
    probs, state = check(argv[0])
    for x in probs:
        print("FAIL:", x)
    if not probs:
        print(f"orderstate: {state}")
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
