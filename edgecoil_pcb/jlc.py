# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""JLCPCB assembly files from KiCad's BOM and position exports: only parts with an LCSC number
(the ones JLC fits), in the column names JLC's upload expects.

    python3 -m edgecoil_pcb.jlc <kicad-bom.csv> <kicad-pos.csv> <out-bom.csv> <out-cpl.csv>

A panel script imports jlc_place for the panel's placement file. Every ROTATE/OFFSET entry is
checked against JLC's own footprint by `python3 -m edgecoil_pcb.jlc_verify`; PROVENANCE says how
each was last checked, and the build warns about any part placed on an unchecked entry.
"""
import csv
import math
import sys

# Where JLC's own footprint for a part differs from KiCad's, checked against the EasyEDA footprint
# for each LCSC number: degrees to add to KiCad's rotation, and the offset (mm, part's own frame,
# y up) from KiCad's origin to JLC's.
ROTATE = {"C841192": 270, "C15127": 180, "C85364": 180, "C32574": 270,  # RT9080, AO3401A, SRV05-4, TP4054
          "C124691": 180,  # TPD4E1U06 (SOT-23-6 like the SRV05-4: verify pad by pad)
          "C265453": 180,  # JST S7B-PH-SM4-TB: JLC draws it pins-down
          "C82045": 180, "C20917": 180, "C37704": 180, "C109309": 180,  # BSS138, AO3400A, BAT54C, BAV170: pins 1-2 on +x in EasyEDA
          "C2932672": 270, "C492401": 270,  # 1x7 socket, 1x2 header: JLC draws them across, not down
          "C7836": 180, "C8545": 180,  # SN74LVC1G17 SOT-23-5, 2N7002 SOT-23
          "C2158003": 180,  # AP63301 TSOT-23-6: EasyEDA numbers it from the other end (at 0, pin 1 lands on its 4)
          "C780769": 270,  # AP63203 TSOT-23-6: EasyEDA draws it upright (180 lands 1.21 mm off, 90 mirrored)
          "C158012": 180, "C131334": 180, "C131342": 180,  # JST XH/PH THT: EasyEDA numbers the row the other way
          "C202311": 180,  # BQ21040 SOT-23-6: EasyEDA puts pins 1-3 on +x (ink-remote audit 1)
          "C2673506": 270,  # TMUX1101 SC-70-5: EasyEDA draws it upright
          "C32346": 180}  # Epson FC-135: EasyEDA numbers the pads the other way
# KiCad's pin headers and sockets have their origin on pin 1; JLC's are centred.
OFFSET = {"C165948": (0.0, 1.571),  # HRO TYPE-C-31-M-12: JLC's origin is towards the pads
          "C2932672": (0.0, -7.62), "C492401": (0.0, -1.27),
          # JST through-hole sockets, KiCad's origin on pin 1, pins along +x: JLC's is the row's middle.
          "C158012": (1.25, 0.0), "C131334": (3.0, 0.0), "C131342": (5.0, 0.0)}

# How each part's placement was last checked. jlc_verify places JLC's own EasyEDA footprint by the
# table above and checks every pad lands on KiCad's (by number, or by anode/cathode where the two
# libraries number them differently), centred, and that no other rotation would pass too. It caught
# all nine of a set of planted errors (a dropped +180, an LED turned round, a 0.27 mm offset...).
# A part not listed here gets a warning from main(); run jlc_verify on the board and add it.
V = "jlc_verify 2026-10-30"
PROVENANCE = {
    "C109309": V, "C124691": V, "C128401": V, "C138388": V, "C14663": V, "C15127": V, "C15849": V, "C15850": V,
    "C165948": V, "C17714": V, "C17928": V, "C191023": V, "C19666": V, "C19702": V, "C20917": V, "C21190": V,
    "C2128": V, "C22466173": V, "C22775": V, "C2286": V, "C22961": V, "C22967": V, "C22978": V, "C23137": V,
    "C23138": V, "C23162": V, "C23186": V, "C25803": V, "C25804": V, "C265453": V, "C2932672": V, "C2934560": V,
    "C295747": V, "C318884": V, "C32574": V, "C435835": V, "C45783": V, "C492401": V, "C82045": V, "C841192": V,
    "C84256": V, "C85364": V, "C91447": V,
    ("C435835", "SOT-223-3_TabPin2"): V,
    "C21189": V,  # UNI-ROYAL 0603WAF0000T5E, 0 ohm 0603 link
    "C2653855": V,  # TPS25200DRVT: the DRVR (C128401) on the small reel; same DRV package and EasyEDA footprint
    "C54582899": V,  # XYECONN XY-S2B-PH-SM4-TB, JST PH 2-pin SMD (C295747 ran out at JLC, 2026-10-30)
    # date-label-printer, jlc_verify 2026-11-02 (three caught: U5/U6/Q1 needed 270/180/180):
    **{c: "jlc_verify 2026-11-02" for c in (
        "C127692", "C137795", "C165608", "C1779", "C22797", "C22855", "C22857", "C23063", "C23107", "C2864845",
        "C344171", "C3445246", "C381098", "C408337", "C53987", "C57112", "C7471904", "C780769", "C7836",
        "C8545", "C97604")},
    # date-label-printer audit round 1: L1 for Isat 4 A, C21/C31 to a Basic 50 V part.
    "C354583": "jlc_verify 2026-11-02",  # CENKER CKCSA4020-4.7uH/M
    "C28323": "jlc_verify 2026-11-02",  # Samsung CL21B105KBFNNNE, 1 uF 50 V 0805
    "C507406": "jlc_verify 2026-11-02",  # Fenghua MFL12HR010FT, 10 mohm 2512 alloy shunt
    # date-label-printer rev B, jlc_verify 2026-11-02: Basic divider values, C20 and C40 (50 V)
    **{c: "jlc_verify 2026-11-02 (rev B)" for c in ("C4184", "C23242", "C22807", "C377773", "C29823")},
    # date-label-printer rev B.1 (U5 AP63203 out of stock): AP63301 (needs 180), its FB divider's 24k and
    # 68 pF C0G, L1 FTC404020 4.7 uH (Isat 5.5 A), C40 10 uF 50 V X7R 1206; jlc_verify 2026-11-28
    **{c: "jlc_verify 2026-11-28 (rev B.1)" for c in ("C2158003", "C23352", "C28262", "C39676072", "C5449000")},
    # JST through-hole sockets (date-label-printer's assembled-connector option): centred and turned
    # 180 by ROTATE/OFFSET above.
    "C158012": "jlc_verify 2026-11-02",  # JST B2B-XH-A(LF)(SN)
    "C131334": "jlc_verify 2026-11-02",  # JST B4B-PH-K-S(LF)(SN)
    "C131342": "jlc_verify 2026-11-02",  # JST B6B-PH-K-S(LF)(SN)
    # ink-remote (audit round 2). C5352634 (APTD1608LSYCK) has no EasyEDA footprint: checked against
    # C5879216's, the same LED as /J3-PF, which matches the Kingbright drawing; confirm in JLC's preview.
    **{c: "jlc_verify 2026-11-29 (ink-remote)" for c in (
        "C111942", "C160402", "C1653", "C173405", "C18203134", "C1972959", "C202311", "C209959",
        "C22843", "C22940", "C231329", "C23157", "C26083", "C26666", "C2673506", "C32346",
        "C5142805", "C5352634", "C6364666", "C728556", "C81598", "C852472", "C90540", "C98192",)},
    # ink-remote U5 as the in-stock ESP32-H2-MINI-1U-H4S, on the MINI-1's footprint (same pad field,
    # module datasheet Figs. 11/12): rot 0, centre 0.000; EasyEDA draws its rows 0.1 mm wider.
    "C49450282": "jlc_verify 2026-11-29 (ink-remote)",
    "C22966": "jlc_verify 2026-11-29 (ink-remote)",  # UNI-ROYAL 0603WAF2700T5E, 270 ohm 0603
    # line-tap, jlc_verify 2026-12-01: every LCSC part on the board (nine needed the ROTATE_FP / OFFSET_FP
    # entries below, each the only rotation that passes); the board's own footprints are LCSC's and pass at 0.
    **{c: "jlc_verify 2026-12-01 (line-tap)" for c in (
        "C1653", "C1674", "C7484", "C13585", "C14663", "C14858", "C15849", "C15850", "C16430", "C19726",
        "C20917", "C21120", "C21190", "C22775", "C22809", "C22859", "C22892", "C22930", "C22935", "C22952", "C22967",
        "C22980", "C23140", "C23178", "C23179", "C23186", "C23221", "C23265", "C23345", "C23630", "C25803",
        "C25804", "C25954", "C29823", "C31850", "C33835", "C39148", "C45783", "C53987", "C55266", "C55513",
        "C57112", "C57367", "C64885", "C72477", "C81598", "C84931", "C85364", "C87663", "C91185", "C94590",
        "C95204", "C107043", "C107671", "C132788", "C143790", "C144394", "C160405", "C160981", "C165948", "C354583",
        "C431540", "C705802", "C705803", "C861153", "C861274", "C865281", "C1509621", "C1870356", "C2071044", "C2153162",
        "C2651274", "C2652878", "C2862901", "C2890118", "C2905622", "C2913202", "C2922787", "C19193719", "C20182907", "C51928212",)},
    # line-tap DFM round 12: the TPS70950 (LCSC's footprint, passes at 0) and a 10 uF 25 V 0603 (KiCad's land).
    "C96028": "jlc_verify 2026-12-02 (line-tap)", "C96446": "jlc_verify 2026-12-02 (line-tap)",
    "C473338": "jlc_verify 2026-12-02 (line-tap)",   # SN74LV1T125DBVR on KiCad's SOT-23-5, ROTATE_FP 270
    "C43307": "jlc_verify 2026-12-02 (line-tap)",    # AO3416 (Q1, relay driver) on KiCad's SOT-23, ROTATE_FP 180
    "C54989": "jlc_verify 2026-12-03 (line-tap)",    # TPS65130RGER: the TPS65131's package
    "C311616": "jlc_verify 2026-12-03 (line-tap)",   # VZH680M1VTR-0607, 68 uF 35 V, KiCad's CP_Elec_6.3x7.7
    "C88980": "jlc_verify 2026-12-04 (line-tap)",   # BLM18KG221SN1D, 0603 bead
    "C62684": "jlc_verify 2026-12-03 (line-tap)",    # Sunlord SWPA4030S6R8MT, 6.8 uH
    "C702124": "jlc_verify 2026-12-04 (line-tap)",   # TLV803RDBZR on KiCad's SOT-23, ROTATE_FP 180
    "C132016": "jlc_verify 2026-12-04 (line-tap)",   # TLV803SDBZR on KiCad's SOT-23, ROTATE_FP 180
}


# The same part on another footprint can need another correction: (LCSC, KiCad footprint name) ->
# degrees, ahead of ROTATE. The LDL1117 is placed at 0 on EasyEDA's own SOT-223-4 (the cec-bridge's)
# and at 180 on KiCad's SOT-223-3_TabPin2 (the ldo-ldl1117 block's), which is EasyEDA's turned
# 180 degrees (not mirrored: a mirror would swap pins 1 and 3).
ROTATE_FP = {("C435835", "SOT-223-3_TabPin2"): 180,
             # line-tap on KiCad's lands (jlc_verify 2026-12-01; each the only rotation that passes):
             ("C107671", "TSSOP-20_4.4x6.5mm_P0.65mm"): 270,          # PCM5102APWR: EasyEDA draws it across
             ("C2651274", "SOIC-16W_7.5x10.3mm_P1.27mm"): 270,        # PGA2310UA
             ("C94590", "SOIC-8_3.9x4.9mm_P1.27mm"): 270,             # OPA1612AIDR
             ("C57367", "SOIC-8_3.9x4.9mm_P1.27mm"): 270,             # LM4562MAX
             ("C2071044", "TSOT-23-6"): 180,                          # AP63201WU (the AP63203 is 270: another drawing)
             ("C19726", "SOT-23"): 180,                               # BAT54SLT1G
             ("C2890118", "SOT-23"): 180,                             # NUP2105LT1G
             ("C7484", "SOT-23-5"): 180,                              # SN74AHCT1G125DBVR
             ("C473338", "SOT-23-5"): 270,                            # SN74LV1T125DBVR (line-tap DFM round 14)
             ("C43307", "SOT-23"): 180,                               # AO3416 (line-tap Q1)
             ("C702124", "SOT-23"): 180,                              # TLV803RDBZR
             ("C132016", "SOT-23"): 180}                              # TLV803SDBZR (line-tap U23)
# B3B-XH-A: KiCad's origin is pin 1, JLC's the middle of the row.
OFFSET_FP = {("C144394", "JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical"): (2.5, 0.0)}


def jlc_place(lcsc, x, y, rot, fp=None):
    """A part's KiCad position and rotation, moved to JLC's footprint origin and rotation. `fp` is the
    KiCad footprint's name (the pos file's Package), for corrections that depend on it."""
    ox, oy = OFFSET_FP.get((lcsc, fp), OFFSET.get(lcsc, (0.0, 0.0)))
    turn = ROTATE_FP.get((lcsc, fp), ROTATE.get(lcsc, 0))
    a = math.radians(rot)
    return x + ox * math.cos(a) - oy * math.sin(a), y + ox * math.sin(a) + oy * math.cos(a), (rot + turn) % 360


def main(bom_in, pos_in, bom_out, cpl_out):
    fitted = {}
    with open(bom_in, newline="") as f, open(bom_out, "w", newline="") as g:
        w = csv.writer(g)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for row in csv.DictReader(f):
            if row["LCSC"]:
                w.writerow([row["Value"], row["Reference"], row["Footprint"].split(":")[-1], row["LCSC"]])
                fitted.update({r.strip(): row["LCSC"] for r in row["Reference"].split(",")})

    with open(pos_in, newline="") as f, open(cpl_out, "w", newline="") as g:
        w = csv.writer(g)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for row in csv.DictReader(f):
            lcsc = fitted.get(row["Ref"])
            if lcsc:
                x, y, rot = jlc_place(lcsc, float(row["PosX"]), float(row["PosY"]), float(row["Rot"]), row.get("Package"))
                w.writerow([row["Ref"], f"{x:.6f}mm", f"{y:.6f}mm", row["Side"].capitalize(), f"{rot:.6f}"])

    unchecked = sorted(set(fitted.values()) - set(PROVENANCE))  # (a footprint-keyed entry counts too)
    unchecked = [c for c in unchecked if not any(isinstance(k, tuple) and k[0] == c for k in PROVENANCE)]
    if unchecked:
        print(f"jlc: placement not checked against JLC's footprint for {', '.join(unchecked)}: "
              "run python3 -m edgecoil_pcb.jlc_verify on the board", file=sys.stderr)
    # Every part JLC is asked to fit must have a placement, or it is silently left off.
    placed = {row["Ref"] for row in csv.DictReader(open(pos_in, newline=""))}
    missing = sorted(set(fitted) - placed)
    if missing:
        sys.exit(f"fab_jlc: no placement for {', '.join(missing)} (a designator range in the BOM?)")


if __name__ == "__main__":
    main(*sys.argv[1:5])
