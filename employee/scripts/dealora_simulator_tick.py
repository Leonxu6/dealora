"""Buyer simulator tick — phase 1 test infrastructure, not part of the employee.

A script-only cron job in the employee's profile runs this every minute inside the
gateway, so the simulated buyers live and die with the same service as the employee.
One pass: decide on new outbound mail, deliver replies that are due (signed webhook).
Delivered nowhere (--deliver local); its log is plugin-data/dealora/simulator.log.
"""

import os
import sys
from pathlib import Path

REPO = Path("@REPO@")  # filled in by employee/setup.sh
sys.path.insert(0, str(REPO / "plugin"))
sys.path.insert(0, str(REPO / "simulator"))

home = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes" / "profiles" / "dora"))
os.environ.setdefault("HERMES_PROFILE", home.name)
os.environ.setdefault("SIM_LOG", str(home / "plugin-data" / "dealora" / "simulator.log"))

import buyer_sim  # noqa: E402

store = buyer_sim.Store(home / "plugin-data" / "dealora" / "dealora.db")
store.use_recorded_zone()   # the employee's time zone, as the plugin recorded it
buyer_sim.schedule_new(store)
buyer_sim.deliver_due(store)
