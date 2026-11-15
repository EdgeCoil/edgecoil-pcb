* SPDX-FileCopyrightText: 2026 edgecoil
* SPDX-License-Identifier: CERN-OHL-S-2.0
* input-protect-12v: a terminal-block 8-16 V input as on the wiegand-bridge Lite rev 3: F1 JK-mSMD050-24 (0.5 A hold,
* 24 V; R 0.15 (Rmin) .. 1.0 ohm (R1max)) from +VIN_RAW, then D2 SMAJ18CA (bidirectional, VBR 20.0-22.1 V) to GND on
* +VIN_F ahead of the series reverse-polarity diode D1 SS56 (60 V), then C1 10u 50 V X5R 1206 on +VIN. The fuse is a
* resistor (its trip, seconds at 1 A, is not modelled: the Lite's hot-plug is microseconds). C1's DC-bias curve
* (c0 10u v0 12 m 1.5) is ASSUMED, as in the Lite's sim; c1k its tolerance x temperature, vop_in its operating point.
* Ports as block.json (+VIN_RAW -> vin_raw, +VIN -> vin, GND -> gnd).
.include ../models.inc
.subckt input_protect_12v vin gnd vin_raw params: rf1=0.15 d2bv=21 c1k=1 vop_in=12
RF1 vin_raw vin_f {rf1}
XD2 vin_f gnd TVSBI bv={d2bv}
D1 vin_f vin DSS56
XC1 vin gnd MLCC c0=10u v0=12 m=1.5 k={c1k} esr=5m vop={vop_in}
.ends input_protect_12v
