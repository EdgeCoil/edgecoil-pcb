# SPDX-FileCopyrightText: 2026 edgecoil
# SPDX-License-Identifier: MIT
"""CI: power.check_widths passes a wide enough run and fails a planted thin one.

    python3 ci/power_widths.py

The planted fault is the one a fault-planting audit used: a 3 A VBUS run thinned from 1.2 to
0.3 mm, which ERC and DRC both passed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from edgecoil_pcb import power  # noqa: E402

# IPC-2221 outer layer, 1 oz, 20 C rise: about 0.90 mm at 3 A (standard calculators agree to 0.01).
assert abs(power.min_width_mm(3.0, 20, 1.0) - 0.898) < 0.01, power.min_width_mm(3.0, 20, 1.0)
assert power.min_width_mm(3.0, 20, 0.5, inner=True) > power.min_width_mm(3.0, 20, 1.0)

trunk = [(0, 0), (7.15, -7.14), (21.95, -7.14)]
ok = power.PowerCopper(runs=[("VBUS", "B.Cu", trunk, 1.2, 3.0), ("SIG", "F.Cu", trunk, 0.2)])
assert power.check_widths(ok) == ([], []), power.check_widths(ok)

thin = power.PowerCopper(runs=[("VBUS", "B.Cu", trunk, 0.3, 3.0)])
fails, necks = power.check_widths(thin)
assert len(fails) == 1 and not necks, (fails, necks)

neck = power.PowerCopper(runs=[("VBUS", "F.Cu", [(0, 0), (0, 0.34)], 0.6, 3.0)])
assert power.check_widths(neck)[0] == [] and len(power.check_widths(neck)[1]) == 1
print("power_widths: OK (wide run passes, planted 0.3 mm at 3 A fails, a 0.34 mm neck is reported)")
