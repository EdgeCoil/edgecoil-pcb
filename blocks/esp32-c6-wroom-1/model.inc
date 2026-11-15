* SPDX-FileCopyrightText: 2026 edgecoil
* SPDX-License-Identifier: CERN-OHL-S-2.0
* esp32-c6-wroom-1: the module's supply and reset side, as on the wiegand-bridge Lite rev 3: C11 22u 0603 6.3 V and
* C12 100n at its 3V3 pin, the EN RC (R4 10k, C13 1u; EN is a port, driven on the Lite by a TPS3808 through 1k),
* the IO9 (BOOT) and IO8 (download strap) pull-ups R5, R90 10k, and the module's supply current. C11's DC-bias curve
* (c0 22u v0 2.5 m 1.6) is ASSUMED (no maker curve to hand), as in the Lite's sim; c11k its tolerance x temperature.
* iload: a voltage source between iload and gnd whose value is the module's current in amps (the Lite's sim used a
* 45 mA base and a 350 mA burst in 1 us, or 382 mA in 0.2 us); all of it is held off below 1 V on 3V3 so the rail can
* start (the Lite's ld() gated only the base, not the burst: no difference once the rail is up). The GPIO ports are
* signals and carry nothing here; SW1 (IO9 to GND) is open, so R5 draws nothing. The Lite's sim instead drew R5 and
* R90 as 0.33 mA sinks each (the pin held low: pessimistic); with the button open they draw nothing, and the
* difference is under 1 % of the burst. c12k: C12's tolerance x temperature (the Lite's cbk).
* Ports as block.json (+3V3 -> 3v3, GND -> gnd, EN -> en, IO8 -> io8; the GPIO ports carry nothing); IO9 is internal.
.include ../models.inc
.subckt esp32_c6_wroom_1 3v3 gnd en io8 iload params: c11k=1 c12k=1
XC11 3v3 gnd MLCC c0=22u v0=2.5 m=1.6 k={c11k} esr=5m vop=3.3
C12 3v3 gnd {100n*c12k}
R4 3v3 en 10000
C13 en gnd 1u
R5 3v3 io9 10000
R90 3v3 io8 10000
Cio9 io9 gnd 2p
Bmod 3v3 gnd I = V(iload,gnd)*min(1, max(0, V(3v3,gnd) - 1))
.ends esp32_c6_wroom_1
