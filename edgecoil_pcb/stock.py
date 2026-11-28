# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: CERN-OHL-S-2.0
"""Check JLC stock for every line of a board's JLC BOM, as the last step before an order.

    python3 -m edgecoil_pcb.stock <board>-jlc-bom.csv --boards 5
    python3 -m edgecoil_pcb.stock <board>-jlc-bom.csv --boards 5 --json

A board can pass every audit and still be unorderable. The date-label-printer rev B was audited
clean with its buck (C780769) at stock 0 and its buffer at 9. Stock moves daily, so this is not a
build step (a build must work offline and give the same answer tomorrow). Run it just before
uploading, and again if the order waits.

Need per line = parts per board x boards, plus attrition: JLC takes extra for setup, so the
check asks for the larger of 5 % and 5 parts. Each line is reported as one of:

  OK          stock covers the need
  SHORT       stock is below the need (exit 1)
  UNCHECKED   the catalogue call failed or the code wasn't found (exit 2). Never treated as a pass.

The JLC catalogue API is unofficial and can change. A missing field or an HTTP error makes the line
UNCHECKED, never OK.
"""
import argparse
import csv
import json
import sys
import time
import urllib.request

API = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"


def lookup(code, timeout=30):
    """(stock, library type, model) for one LCSC code, or None if the catalogue doesn't return it."""
    body = json.dumps({"currentPage": 1, "pageSize": 25, "keyword": code, "searchType": 2}).encode()
    req = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json",
                                                          "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    for c in ((d.get("data") or {}).get("componentPageInfo") or {}).get("list") or []:
        if c.get("componentCode") == code and isinstance(c.get("stockCount"), int):
            kind = "basic" if c.get("componentLibraryType") == "base" else (
                "preferred" if c.get("preferredComponentFlag") else "extended")
            return c["stockCount"], kind, c.get("componentModelEn")
    return None


def need(per_board, boards):
    n = per_board * boards
    return n + max(5, -(-n * 5 // 100))


def check(bom_path, boards, lookup=lookup, pause=0.3):
    rows = []
    with open(bom_path, newline="") as fh:
        for row in csv.DictReader(fh):
            code = (row.get("LCSC Part #") or "").strip()
            refs = [r for r in (row.get("Designator") or "").replace(" ", "").split(",") if r]
            if not code:
                continue
            want = need(len(refs), boards)
            try:
                got = lookup(code)
            except Exception as e:  # noqa: BLE001 -- any failure is UNCHECKED, never OK
                got, err = None, f"{type(e).__name__}: {e}"
            else:
                err = "not found in the catalogue"
            if got is None:
                rows.append({"lcsc": code, "refs": refs, "need": want, "stock": None, "status": "UNCHECKED",
                             "why": err})
            else:
                stock, kind, model = got
                rows.append({"lcsc": code, "refs": refs, "need": want, "stock": stock, "class": kind,
                             "model": model, "status": "OK" if stock >= want else "SHORT"})
            time.sleep(pause)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description="JLC stock check for a JLC BOM, before ordering.")
    ap.add_argument("bom", help="the board's <name>-jlc-bom.csv (from build.sh)")
    ap.add_argument("--boards", type=int, required=True, help="number of boards to be assembled")
    ap.add_argument("--json", action="store_true", help="print the rows as JSON")
    a = ap.parse_args(argv)
    rows = check(a.bom, a.boards)
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for r in sorted(rows, key=lambda r: ("SHORT", "UNCHECKED", "OK").index(r["status"])):
            extra = f"stock {r['stock']:>8}  {r.get('class', ''):9} {r.get('model') or ''}" if r["stock"] is not None \
                else r["why"]
            print(f"{r['status']:9} {r['lcsc']:>10} need {r['need']:>5}  {extra}  ({','.join(r['refs'])})")
    short = [r for r in rows if r["status"] == "SHORT"]
    unchecked = [r for r in rows if r["status"] == "UNCHECKED"]
    print(f"\n{len(rows)} lines for {a.boards} boards: {len(rows) - len(short) - len(unchecked)} OK, "
          f"{len(short)} SHORT, {len(unchecked)} UNCHECKED")
    return 1 if short else 2 if unchecked else 0


if __name__ == "__main__":
    sys.exit(main())
