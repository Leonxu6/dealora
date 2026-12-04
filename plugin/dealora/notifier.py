"""Where a report to the boss goes.

Today there is one place: the workbench, which shows the stored report as a card in the
conversation. WhatsApp joins this list once the account is restored (through the official API
only); a channel is a name and a function that sends one report and says whether it went out.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)

Channel = Callable[[dict[str, Any]], bool]

CHANNELS: dict[str, Channel] = {
    "workbench": lambda report: True,      # the stored report is the delivery
}


def send(store: Any, report: dict[str, Any]) -> list[str]:
    """Send a stored report on every channel; returns the channels it went out on."""
    delivered = []
    for name, channel in CHANNELS.items():
        try:
            if channel(report):
                delivered.append(name)
        except Exception:
            logger.exception("dealora: report #%s did not go out on %s", report.get("id"), name)
    store.report_delivered(report["id"], delivered)
    return delivered
