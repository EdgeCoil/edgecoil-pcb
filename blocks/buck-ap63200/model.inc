* SPDX-FileCopyrightText: 2026 edgecoil
* SPDX-License-Identifier: CERN-OHL-S-2.0
* buck-ap63200: AP63200WU adjustable 500 kHz buck (U2) from an 8-16 V input to 3.3 V, as on the wiegand-bridge Lite
* rev 3: C2 10u 50 V X5R 1206 at VIN, the divider R91 47k / R92 15k (0.8 V x (1 + 47/15) = 3.307 V) with C47 470p
* feed-forward across R91, the output capacitors C4, C5 22u 0805; L1 (SWPA5040S6R8MT 6.8u, DCR 56 mohm) and the
* bootstrap C3 are inside the averaged model (lind, rsw = high-side switch + L1's DCR). Lumped: the block's copper
* is left out (on the Lite, L1 -> U1 pin 2 was 35 mohm / 10.7 nH, the whole path is in its sim1 REPORT).
* The loop (gp, wi) is FITTED to the datasheet's Figure 17 load step, not assumed: nom gp 18 / wi 1.5e5; the Lite's
* Monte Carlo spans gp 14-22, wi 1.5-3e5. vref (VFB) 0.792-0.808 V guaranteed. c2k: C2's tolerance x temperature
* (its DC-bias curve c0 10u v0 12 m 1.5 is ASSUMED: no maker curve to hand), vop_in its operating point (the input
* voltage); cok: C4, C5 (0.72-1.20); ilim: IPEAK, 2.5-3.1 A guaranteed (the Lite never reached it; L1 saturates at
* 2.9 A, which the model does not show). Not modelled: the 500 kHz ripple, PFM at light load, spread spectrum.
* Ports as block.json (+3V3 -> 3v3, +VIN -> vin, GND -> gnd).
.include ../models.inc
.subckt buck_ap63200 3v3 gnd vin params: vref=0.8 gp=18 wi=1.5e5 rsw=0.2 lind=6.8u tss=4m vuv=3.5 r91=47k r92=15k
+ c47=470p c2k=1 cok=1 vop_in=12 ilim=2.5
XC2 vin gnd MLCC c0=10u v0=12 m=1.5 k={c2k} esr=5m vop={vop_in}
XU2 vin 3v3 fb gnd AP63200 vref={vref} gp={gp} wi={wi} rsw={rsw} lind={lind} tss={tss} vuv={vuv} ilim={ilim}
R91 3v3 fb {r91}
R92 fb gnd {r92}
C47 3v3 fb {c47}
XC4 3v3 gnd MLCC c0=20.2u v0=5 m=1.75 k={cok} esr=4.7m vop=3.3
XC5 3v3 gnd MLCC c0=20.2u v0=5 m=1.75 k={cok} esr=4.7m vop=3.3
.ends buck_ap63200
