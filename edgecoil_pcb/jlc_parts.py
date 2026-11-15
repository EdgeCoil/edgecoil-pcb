# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""JLCPCB's library, live, for every part on a JLC BOM: class, stock, and whether Economic PCBA takes it.

    python3 -m edgecoil_pcb.jlc_parts <jlc-bom.csv> [--boards N]      (default 5)

Fails on a part JLC does not list, on stock under N boards' worth, and on componentProductType 2.

**componentProductType 2 is what JLC's BOM page shows as "Standard Only"**: Economic PCBA refuses the
part, and the whole order has to go Standard. JLC does not document the field; it was inferred on
2026-11-13 from four quoted modules: ESP32-S3-WROOM-1 and S3-MINI-1 were 2 and refused, C3-WROOM-02
and C6-WROOM-1 were 0 and accepted. The S3-MINI-1 passed every stock and class check and still
blocked the wiegand-bridge Lite's order, which is why this looks at it. Re-check the inference if JLC's
page and this field ever disagree.

Needs network access to jlcpcb.com (the same endpoint JLC's own parts search uses).
"""
import csv
import json
import sys
import urllib.request

URL = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList/v2"


def lookup(code, timeout=25):
    body = json.dumps({"keyword": code, "currentPage": 1, "pageSize": 3, "searchSource": "search",
                       "componentLibraryType": ""}).encode()
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json",
                                                          "User-Agent": "edgecoil-pcb"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        rows = json.load(r)["data"]["componentPageInfo"]["list"] or []
    hit = [y for y in rows if y.get("componentCode") == code]
    return hit[0] if hit else None


def classify(x):
    if x.get("componentLibraryType") == "base":
        return "Basic"
    return "Preferred" if x.get("preferredComponentFlag") else "Extended"


def check(bom_path, boards=5, look=lookup):
    rows = list(csv.reader(open(bom_path, newline="")))
    head = rows[0]
    ci = next(i for i, c in enumerate(head) if "LCSC" in c or "JLC" in c)
    di = next(i for i, c in enumerate(head) if c.lower().startswith("designator"))
    fails, report = [], []
    for r in rows[1:]:
        code, refs = r[ci].strip(), [s.strip() for s in r[di].split(",") if s.strip()]
        if not code:
            continue
        try:
            x = look(code)
        except Exception as e:  # noqa: BLE001 -- any network or format failure is a failed lookup
            fails.append(f"{code} ({','.join(refs)}): lookup failed ({type(e).__name__})")
            continue
        if not x:
            fails.append(f"{code} ({','.join(refs)}): not in JLC's library")
            continue
        stock, cls = x.get("stockCount") or 0, classify(x)
        report.append(f"  {code:11} {','.join(refs)[:24]:24} {cls:9} stock {stock:<9} {x.get('componentModelEn', '')[:30]}")
        if x.get("componentProductType") == 2:
            fails.append(f"{code} ({','.join(refs)}): Standard-only at JLC (componentProductType 2): Economic PCBA refuses it")
        if stock < boards * len(refs):
            fails.append(f"{code} ({','.join(refs)}): stock {stock}, under {boards} boards' worth ({boards * len(refs)})")
    return report, fails


def main(argv):
    if not argv:
        sys.exit(__doc__)
    boards = 5
    if "--boards" in argv:
        boards = int(argv[argv.index("--boards") + 1])
    report, fails = check(argv[0], boards)
    print("\n".join(report))
    for f in fails:
        print("FAIL", f)
    print(f"{len(report)} parts checked; {len(fails)} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
