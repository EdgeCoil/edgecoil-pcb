# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""Datasheet facts in one table, each checked against the PDF page it cites.

A board's arithmetic and simulation depend on datasheet constants (a regulator's feedback voltage, an
eFuse's UVLO thresholds, a pin's leakage). Written as literals across thresholds.py, the sim models and
the docs, a wrong constant can be made consistent everywhere, and no check or reviewer then sees it:
the documents agree with each other and nothing quotes the datasheet. Here each constant is stored as
it is PRINTED on a cited page of a pinned PDF (sha256), and `verify` finds that row on that page. A
wrong number has one place to be wrong, and that place is checked against the source.

The table also carries each part's role and pin numbers (from its pin table), which `gndvia` reads to
find a switching regulator's hot loop.

    python3 -m edgecoil_pcb.datasheet verify [MPN ...]          every entry (or those), against the PDFs
    python3 -m edgecoil_pcb.datasheet board BOARD.kicad_pcb     the board's parts: which have entries
    python3 -m edgecoil_pcb.datasheet spice OUT.inc MPN ...     .param lines for the sim models
    python3 -m edgecoil_pcb.datasheet lint FILE ... --mpn MPN ...  literals equal to a table constant
    python3 -m edgecoil_pcb.datasheet check BOARD.kicad_pcb [--spice OUT.inc] [--lint FILE ...]
                                                                the build gate: all of the above
    python3 -m edgecoil_pcb.datasheet stage DIR [MPN ...]       copy the cited PDFs (for an audit)

In code:  from edgecoil_pcb import datasheet as ds;  ds.get("AP63301WU-7", "VFB").min

The PDFs stay out of the repo (vendor copyright). They live in $EDGECOIL_DATASHEETS (default
~/.local/share/edgecoil-datasheets), named by the table's `file` and pinned by its `sha256`; `url` says
where each came from.
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tokenize
from collections import namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = os.path.join(HERE, "datasheets.json")
Window = namedtuple("Window", "min typ max unit")
# A constant:  {"page": 6, "row": "Feedback Voltage", "printed": ["792", "800", "808"], "printed_unit": "mV",
#               "unit": "V"}: min/typ/max exactly as printed (null where the sheet leaves one blank), the unit
# as printed on that row; values come out in `unit`. `row` is text on the same line as the numbers.
# "unit_in_header": true when the table prints the unit only in its column header (TE's coil tables).
# "glued": true when the sheet prints each number with its unit attached and trailing punctuation, as TE's
# "typ. 3ms, max. 5ms": the verifier then matches "3ms" (the token, less a trailing , or ;).
_DASH = str.maketrans({"–": "-", "−": "-", "—": "-", "µ": "u", "μ": "u"})


def store():
    return os.path.expanduser(os.environ.get("EDGECOIL_DATASHEETS", "~/.local/share/edgecoil-datasheets"))


def load(path=TABLE):
    with open(path) as fh:
        return json.load(fh)["parts"]


# A printed bound may be "±0.1" (a symmetric limit: the magnitude is stored), "<150" (an upper limit) or rail-relative, "(V+)-2" /
# "(V-)+2" (the headroom to that rail is stored); `cond` says which. The verifier matches the token as printed.
# A level printed as a fraction of the supply, "0.7*VDD", is stored as the fraction with unit "VDD".
_RAIL = re.compile(r"^\([^)]*\)[+-]")
_OF_SUPPLY = re.compile(r"\s*[*×x]\s*VDD$")   # a level printed as a fraction of the supply, "0.7*VDD": unit "VDD"


def _num(s):
    if s is None:
        return None
    s = s.translate(_DASH)
    return float(_OF_SUPPLY.sub("", _RAIL.sub("", s)).lstrip("±<"))


_PREFIX = {"": 1.0, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "k": 1e3, "M": 1e6}


def _scale(c):
    """SI factor from the unit as printed (mV, uA, ...) to the table's unit (V, A, ...)."""
    pu, u = c["printed_unit"].translate(_DASH), c["unit"]
    if not pu.endswith(u) or pu[:-len(u)] not in _PREFIX:
        raise ValueError(f"printed_unit {pu!r} is not a prefix of unit {u!r}")
    return _PREFIX[pu[:-len(u)]]


def get(mpn, name, table=None):
    """A constant as a Window(min, typ, max, unit) in SI units; an unprinted bound is None."""
    t = (table or load())[mpn]["constants"][name]
    k = _scale(t)
    v = [None if p is None else float(f"{_num(p) * k:.12g}") for p in t["printed"]]
    return Window(*v, t.get("unit", ""))


def pins(mpn, table=None):
    """{function: [pad numbers]} from the part's pin table."""
    p = (table or load())[mpn].get("pins", {})
    return {k: (v if isinstance(v, list) else [v]) for k, v in p.items() if k not in ("page", "drawn")}


def _page_text(pdf, page, mode="layout"):
    """The page's lines, whitespace-normalised. `mode` is the doc's "text" (default "layout"; "raw" for a sheet
    whose tables only come out in content order, such as TE's relay sheets)."""
    out = subprocess.run(["pdftotext", f"-{mode}", "-f", str(page), "-l", str(page), pdf, "-"],
                         capture_output=True, text=True, check=True).stdout
    return [" ".join(line.translate(_DASH).split()) for line in out.splitlines()]


def _subseq(tokens, want):
    i = 0
    for t in tokens:
        if i < len(want) and t == want[i]:
            i += 1
    return i == len(want)


def verify(mpns=None, table=None, where=None):
    """Problems found checking each entry against its PDF: [] when every row is on its page."""
    table = table or load()
    where = where or store()
    probs = []
    for mpn in (mpns or sorted(table)):
        if mpn not in table:
            probs.append(f"{mpn}: no entry in datasheets.json")
            continue
        e = table[mpn]
        pdf = os.path.join(where, e["doc"]["file"])
        if not os.path.exists(pdf):
            probs.append(f"{mpn}: {e['doc']['file']} not in {where} (fetch it from {e['doc'].get('url', '?')})")
            continue
        with open(pdf, "rb") as fh:
            h = hashlib.sha256(fh.read()).hexdigest()
        if h != e["doc"]["sha256"]:
            probs.append(f"{mpn}: {e['doc']['file']} sha256 {h[:12]} is not the pinned {e['doc']['sha256'][:12]}")
            continue
        cache = {}

        def page(n):
            if n not in cache:
                cache[n] = _page_text(pdf, n, e["doc"].get("text", "layout"))
            return cache[n]
        for name, c in e.get("constants", {}).items():
            want = [p.translate(_DASH) for p in c["printed"] if p is not None]
            glued = c.get("glued")
            if glued:  # "3ms," on the page: number and unit in one token
                want = [w + c["printed_unit"] for w in want]
            elif not c.get("unit_in_header"):  # a table that prints its units once, in the column header
                want.append(c["printed_unit"])
            row = c["row"].lower()

            def toks(ln):
                return [t.rstrip(",;") for t in ln.split()] if glued else ln.split()
            if not any(row in ln.lower() and _subseq(toks(ln), want) for ln in page(c["page"])):
                probs.append(f"{mpn} {name}: no line on p{c['page']} of {e['doc']['file']} has '{c['row']}' "
                             f"with {' '.join(want)} in that order")
        for i, r in enumerate(e.get("layout", [])):
            text = " ".join(" ".join(page(r["page"])).split()).lower()
            if " ".join(r["quote"].translate(_DASH).split()).lower() not in text:
                probs.append(f"{mpn} layout rule {i + 1} ({r['rule']}): its quote is not on p{r['page']} of {e['doc']['file']}")
            for fn in (r.get("pins") or [r.get("pin")]):
                if fn and fn not in pins(mpn, table):
                    probs.append(f"{mpn} layout rule {i + 1} ({r['rule']}): pin {fn} is not in the part's pin table")
            if not r.get("basis"):
                probs.append(f"{mpn} layout rule {i + 1} ({r['rule']}): no basis for its limit")
        pt = e.get("pins")
        if pt and not pt.get("drawn"):   # "drawn": the pin map is a picture, read by a person; no text to match
            lines = page(pt["page"])
            for fn, nums in pins(mpn, table).items():
                for n in nums:
                    if not any(fn in ln.split() and n in ln.split() for ln in lines):
                        probs.append(f"{mpn} pin {n} {fn}: no line on p{pt['page']} has both")
    return probs


def board_parts(pcb):
    """{MPN: [refs]} for the board's footprints that carry an MPN field, keyed by the table entry the MPN resolves to
    (gndvia.resolve: aliases and reel suffixes) where there is one, so "INA137UA/2K5" is checked as INA137UA
    (line-tap DFM round 2: two parts were skipped because their MPNs carried TI's reel suffix)."""
    import pcbnew

    from .gndvia import resolve
    table = load()
    b = pcbnew.LoadBoard(pcb)
    out = {}
    for fp in b.GetFootprints():
        m = fp.GetFieldText("MPN") if fp.HasFieldByName("MPN") else ""
        if m:
            out.setdefault(resolve(fp, table) or m, []).append(fp.GetReference())
    return out


def spice(mpns, table=None):
    """`.param <MPN>_<NAME>_MIN/TYP/MAX=...` for every constant of these parts (SI units)."""
    table = table or load()
    lines = ["* Generated by edgecoil_pcb.datasheet spice from datasheets.json: do not edit."]
    for mpn in mpns:
        for name in sorted(table[mpn].get("constants", {})):
            w = get(mpn, name, table)
            base = re.sub(r"\W", "_", f"{mpn}_{name}").upper()
            for tag, v in (("MIN", w.min), ("TYP", w.typ), ("MAX", w.max)):
                if v is not None:
                    lines.append(f".param {base}_{tag}={v:.6g}")
    return "\n".join(lines) + "\n"


_SPICE_NUM = re.compile(r"(?<![\w.])(-?\d+\.?\d*(?:e-?\d+)?)(meg|[fpnumk])?(?![\w.])", re.I)
_SUF = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "meg": 1e6}


def _literals(path):
    """(line number, value) for every numeric literal in code (not comments or docstrings)."""
    src = open(path).read()
    if path.endswith(".py"):
        out, prev = [], None
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.NUMBER:
                try:
                    v = float(tok.string.replace("_", ""))
                except ValueError:
                    continue
                out.append((tok.start[0], -v if prev == "-" else v, src.splitlines()[tok.start[0] - 1]))
            prev = tok.string if tok.type == tokenize.OP else None
        return out
    out = []
    for i, line in enumerate(src.splitlines(), 1):
        code = line.split(";")[0].split("$")[0]
        if code.lstrip().startswith("*"):
            continue
        for m in _SPICE_NUM.finditer(code):
            out.append((i, float(m.group(1)) * _SUF.get((m.group(2) or "").lower(), 1.0), line))
    return out


def lint(files, mpns, table=None):
    """Code literals equal to a distinctive table constant of these parts: each should read the table
    instead, so a changed constant has one place to change (which `verify` checks against the PDF).
    A line may opt out with a trailing `ds-ok` comment that says why."""
    table = table or load()
    vals = []
    for mpn in mpns:
        for name in table[mpn].get("constants", {}):
            w = get(mpn, name, table)
            for v in (w.min, w.typ, w.max):
                # only distinctive values (3+ significant digits: 1.183, 0.792): 3.0 or 1.2 is everywhere
                if v not in (None, 0.0) and len(f"{abs(v):.6e}".split("e")[0].replace(".", "").rstrip("0")) >= 3:
                    vals.append((v, f"{mpn} {name}"))
    probs = []
    for f in files:
        for ln, v, text in _literals(f):
            if "ds-ok" in text:
                continue
            for want, what in vals:
                if abs(v - want) <= 1e-9 * max(1.0, abs(want)):
                    probs.append(f"{f}:{ln}: literal {v:g} is {what}; read it from the table "
                                 f"(edgecoil_pcb.datasheet.get / the generated .param), or mark the line ds-ok")
                    break
    return probs


def stage(dest, mpns=None, table=None):
    table = table or load()
    os.makedirs(dest, exist_ok=True)
    done = set()
    for mpn in (mpns or table):
        f = table[mpn]["doc"]["file"]
        if f not in done and os.path.exists(os.path.join(store(), f)):
            shutil.copy2(os.path.join(store(), f), os.path.join(dest, f))
            done.add(f)
    return sorted(done)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="edgecoil_pcb.datasheet", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("verify"); s.add_argument("mpn", nargs="*")
    s = sub.add_parser("board"); s.add_argument("pcb")
    s = sub.add_parser("spice"); s.add_argument("out"); s.add_argument("mpn", nargs="+")
    s = sub.add_parser("lint"); s.add_argument("files", nargs="+"); s.add_argument("--mpn", nargs="+", required=True)
    s = sub.add_parser("stage"); s.add_argument("dest"); s.add_argument("mpn", nargs="*")
    s = sub.add_parser("check"); s.add_argument("pcb"); s.add_argument("--spice"); s.add_argument("--lint", nargs="*", default=[])
    a = ap.parse_args(argv)
    table = load()
    if a.cmd == "verify":
        probs = verify(a.mpn or None, table)
        print("\n".join(probs) if probs else f"datasheet: {len(a.mpn or table)} entries verified against their PDFs")
        return 1 if probs else 0
    if a.cmd == "spice":
        open(a.out, "w").write(spice(a.mpn, table))
        return 0
    if a.cmd == "lint":
        probs = lint(a.files, a.mpn, table)
        print("\n".join(probs) if probs else "datasheet lint: no table constant written as a literal")
        return 1 if probs else 0
    if a.cmd == "stage":
        print("\n".join(stage(a.dest, a.mpn or None, table)))
        return 0
    parts = board_parts(a.pcb)
    have = sorted(m for m in parts if m in table)
    if a.cmd == "board":
        for m in sorted(parts):
            print(f"{'entry  ' if m in table else 'none   '} {m}  ({', '.join(sorted(parts[m]))})")
        return 0
    probs = verify(have, table)
    if a.spice:
        want = spice(have, table)
        if not os.path.exists(a.spice) or open(a.spice).read() != want:
            probs.append(f"{a.spice} is not what the table generates: python3 -m edgecoil_pcb.datasheet spice "
                         f"{a.spice} {' '.join(have)}")
    probs += lint(a.lint, have, table)
    print("\n".join(probs) if probs else
          f"datasheet: {len(have)} of the board's parts have entries, all verified against their PDFs"
          + (f"; {len(a.lint)} files lint clean" if a.lint else ""))
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
