# edgecoil-pcb

The shared pipeline behind EdgeCoil's generated KiCad boards, and (to come) a library of
pre-routed, pre-audited circuit blocks.

Each board keeps its own `gen.py` with only its netlist, placement and variants, and builds through
this package:

```python
from edgecoil_pcb import Config, Part, R, C, build

CFG = Config(project="my-board", here=HERE, ns=uuid.UUID("..."), variants={"my-board": variant})
build(CFG, sys.argv[1:])
```

`Config` options default to the newest behaviour. A board ordered before a fix landed sets the
option that keeps its committed output, so moving it onto the toolkit changes nothing; turning the
fix on is then a reviewed change in its next revision.

## Proving a port

Two builds of the same board differ in thousands of lines of `.kicad_pcb` and gerber text (fresh
UUIDs, item order), so a port is proven by a canonical dump instead:

    python3 -m edgecoil_pcb.canon committed.kicad_pcb rebuilt.kicad_pcb

It exits 0 and prints `identical` only if every footprint, pad, field, track, via, drawing, zone
outline, design rule and the stackup match as text, and every zone fill matches as geometry (the
area of the two fills' symmetric difference under 0.001 mm²: KiCad's fill can differ run to run by
a degenerate vertex with the same copper). Keep the `.kicad_pro` beside each board: the design
rules are read from it. Negative controls it fails, as it should: a via moved 1 µm, a resistor's
value, the mask colour, a 0.25 mm² notch in a pour.

Ported so far, each identical to its committed board: cec-bridge, tune-button xiao, c3, c3-jst
and the three-board panel; the date-label-printer with its power copper declared as data, and again
composed from the four blocks cut from it.

## Composing from blocks

`blocks/` holds circuit blocks: parts with their reviewed copper, a SPICE subcircuit and findings
(see its README). Most use only KiCad's stock libraries; a block whose parts KiCad lacks names the
board library they come from (block.json `local_libs`) and carries a copy of just those parts in
its `lib/`, which the block tests use; a board may use that copy or its own.

## Locked power copper

The router thins power paths into small pads and knows nothing of Kelvin sensing, so a board lays
those itself, locked. It declares them as data rather than in a hook:

```python
from edgecoil_pcb import power
CFG = Config(..., power_copper=power.PowerCopper(
    runs=[("VBUS", "B.Cu", [(13.45, 47.54), (20.6, 40.4), (35.4, 40.4)], 1.2)],   # net, layer, polyline (mm), width
    vias=[("VBUS", (35.4, 40.4), 0.8, 0.4)],                                         # net, at, diameter, drill
    sense=[("VPO", (59.8, 44.5), (60.6, 42.0))],                                     # Kelvin taps (sense_width 0.25)
    gnd_vias=[(51.8, 32.6)],                                                         # at the return (gnd_via 0.6/0.3)
    escapes=[("U4", "F.Cu", 0.2, [("VBUS", (-0.225, -0.80), (-0.225, -2.00))])],     # from a part's pad, offsets from its centre
    via_drills=[("VBUS", (13.45, 47.54), 0.4)]),                                     # re-drill a via the toolkit laid
    solid_pads=(("U9", "4"),))                                                       # pads joined solid to the pour
```

It is laid after `board_hooks` and before block copper, and checked like block copper for a net
renamed on save. `power.items(board, pc)` gives it in routing.json's form, which is how
`blocks.cut` takes a board's locked copper along with its routing.

**Widths.** A run can declare its continuous current as a fifth element, `("VBUS", "B.Cu", [...],
1.2, 3.0)`. Laying the copper then checks it against IPC-2221 for `rise_c` (20 °C by default) at
`copper_oz` (outer) or `inner_oz`, and stops the build if it's too narrow. A run under 2 mm is a neck
into a pad, so it's reported rather than failed. Runs with no current aren't checked, and it is per
run because one net carries different currents in different branches. DRC can't do this: it only
knows the board's minimum width, and it passed a 3 A run thinned to 0.3 mm.

## Routing and assembly files

A board's `route.py` is three lines: `from edgecoil_pcb.route import cli; from gen import CFG; cli(CFG, argv)`.
It replays `<variant>/routing.json` if there is one (refusing redundant segments, joints made only
by overlapping copper, and lost back pour), autoroutes with Freerouting if not, and `--patch`
reroutes only a ripped box. After a hand edit to routing.json:

- `route.py --clean <variant>` (or `python3 -m edgecoil_pcb.clean routing.json`) drops the segments
  replay would refuse as redundant: under 0.05 mm, or lying along another. A short one's neighbours
  are snapped onto one of its ends first (the one on a via, if either is), so no near-miss joint is
  left behind.
- `route.py --restitch <variant>` (or `python3 -m edgecoil_pcb.restitch board.kicad_pcb`) replays
  routing.json onto the freshly generated board, runs the stitcher and the pour checks, and saves it;
  `route.py --freeze` then keeps the new vias.

`python3 -m edgecoil_pcb.jlc` writes JLCPCB's BOM and CPL. Its rotation and offset table is
checked against JLC's own footprints by

    python3 -m edgecoil_pcb.jlc_verify board.kicad_pcb [...]

which places each LCSC part's EasyEDA footprint as the CPL would and checks every pad lands on
KiCad's: by number, or by anode/cathode where the libraries number them differently; centred to
0.05 mm (or 5 % of the pad along that axis); and with no other rotation passing as well. It caught
nine of nine planted errors. `jlc.PROVENANCE` records each check; the build warns about any part
without one.

Just before uploading an order, check that JLC can supply every line:

    python3 -m edgecoil_pcb.stock <board>-jlc-bom.csv --boards 5

A line needs parts per board × boards, plus the larger of 5 % and 5 parts for JLC's setup loss.
Lines are reported OK, SHORT (exit 1) or UNCHECKED (exit 2). A catalogue error is never a pass.
It isn't part of the build: stock changes daily, and a build must work offline. One board was
audited clean while its buck regulator had zero stock.

## Order state

    python3 -m edgecoil_pcb.orderstate <repo>

Every board's ORDERING.md carries one `**Status:**` line: `not ready`, `ready: <rev> (<commit>)`,
`files sent <date>: <rev> (<commit>)` or `ordered <date>: <rev> (<commit>), <n> assembled`. Every state
but the first names a committed `release/<rev>/` folder whose SHA256SUMS must match its files. The
board's build runs it last. It exists because a board was ordered from files built outside its repo
while ORDERING.md still said it was not ready.

## Datasheet constants and hot-loop ground vias

Two checks for faults that pass ERC, DRC, parity and the sims, and that two independent audits missed
(fault planting, 2026-11-29):

    python3 -m edgecoil_pcb.datasheet check board.kicad_pcb [--spice sim/models/datasheet.inc] [--lint FILE ...]
    python3 -m edgecoil_pcb.gndvia board.kicad_pcb [--accept REF.PAD=reason ...]

`datasheets.json` holds each part's datasheet constants (feedback voltage, UVLO thresholds, pin
leakage) as printed on a cited page of a pinned PDF, plus its role and pin numbers. `datasheet
verify` finds every row on its page, so a wrong constant written consistently into the spec, the
threshold arithmetic and the sim models still fails here. A board's `thresholds.py` reads constants
with `datasheet.get(mpn, name)`; its SPICE models include the generated `.param` file; `--lint`
fails any distinctive table value still written as a literal. The PDFs are not in the repo: they
live in `$EDGECOIL_DATASHEETS` (default `~/.local/share/edgecoil-datasheets`), pinned by sha256,
and `datasheet stage DIR` copies them for an audit.

`gndvia` finds every IC that drives an inductor, takes its role (buck, boost, buck-boost) and pins
from the table, and requires a GND via within 1.0 mm of each of its ground pads and of each hot-loop
capacitor's ground pad (buck: VIN to GND; boost: VOUT to GND). An inductor-driving IC with no table
entry fails; a `controller` (external FETs) is reported as not checked. It does not cover an
eFuse's or an LDO's ground: only switching hot loops.

## Datasheet layout rules and automated fault planting

    python3 -m edgecoil_pcb.layoutrules board.kicad_pcb [-v]
    python3 -m edgecoil_pcb.mutate board.kicad_pcb [--sites N] [--out MUTATION.txt]

A part's `layout` rules in `datasheets.json` turn its sheet's layout section into checks: a capacitor
across two pins (`cap_at_pins`), vias at the caps' GND side (`cap_gnd_via`) or at a pin
(`gnd_via_at_pin`), support parts near a pin (`parts_near_pin`), vias in an exposed pad
(`thermal_vias`). Each quotes its sheet, which `datasheet verify` finds on the cited page, and carries
EdgeCoil's distance limit, because sheets only say "as close as possible". One rule comes from practice:
a current-sense resistor's Kelvin taps land on the inner half of each pad. A board accepts a measured
miss in `layout-accept.json`, only up to the value measured.

`mutate` plants layout faults that keep every net connected (hot-loop vias removed, a ground-pin via
removed, Kelvin taps moved outward, a power net thinned to 0.2 mm, exposed-pad vias removed) in copies of
the board, refills the pours, and reports which check catches each: DRC, `gndvia` or `layoutrules`. A
survivor names the next check to write. It runs one DRC per mutant, so run it once per audit round,
not in every build.

## Bring-up checklist

    python3 -m edgecoil_pcb.bringup board.kicad_pcb [--out BRINGUP.md | --check BRINGUP.md]

Generated from the board and `datasheets.json`: no-short readings per rail, current-limited first power,
each rail's expected window (an adjustable regulator's from the divider on the board and the table's
guaranteed VFB), switch-node and input-ripple scope points as pad positions, and the board's accepted
layout misses as places to watch. It fails (exit 1) when a rail's window falls outside the MCU's supply
range, which catches a wrong divider or a wrong VFB belief from the copper alone. The board commits
BRINGUP.md and its build checks it is current.

## Pours and vias as copper

    python3 -m edgecoil_pcb.pourmesh board.kicad_pcb [--pads U5.4 C40.2 ...] [--margin 10]

The board sims' extraction treats each pour island as one ideal node, so a via's position cannot
change any number it reports. `pourmesh` meshes the GND pours around the pads (sheet R and L per cell,
via barrels with R and 0.5 nH/mm) and solves, with ngspice's AC analysis, each pad's impedance to the
main GND plane: R at DC and the effective L at 10 MHz. With no `--pads` it takes every switcher's
hot-loop ground pads. Figures are upper bounds that compare only at the same window. Use them in the
routed-copper sims as a series R + L in each switcher's ground return.

## Licences

Code: MIT. Circuit blocks: CERN-OHL-S-2.0. The toolkit ships no third-party symbol or footprint
library. The one exception is a block's `lib/`: the LCSC/EasyEDA symbols and footprints of that
block's own parts only, each directory saying where they came from. Their terms of reuse have not yet been
reviewed, and must be before the toolkit is published. It ships no logo either; a
board passes its own mark (`Config.logo_svg`).
