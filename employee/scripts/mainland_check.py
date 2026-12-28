#!/usr/bin/env python3
"""Check whether mainland China company-lookup websites are reachable."""

from __future__ import annotations

import urllib.error
import urllib.request

MAINLAND_SITES: tuple[tuple[str, str], ...] = (
    ("qcc.com", "https://www.qcc.com/"),
    ("gsxt.gov.cn", "https://www.gsxt.gov.cn/"),
    ("xiaohongshu.com", "https://www.xiaohongshu.com/"),
)


def is_reachable(url: str, timeout: float = 3.0) -> bool:
    req = urllib.request.Request(
        url,
        method="HEAD",
        headers={"User-Agent": "Mozilla/5.0 (compatible; dealora-doctor/1.0)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(getattr(resp, "status", 200)) < 500
    except urllib.error.HTTPError as exc:
        # A 403/405/418 response still proves the host is reachable from this exit.
        return exc.code < 500
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def check_sites(timeout: float = 3.0) -> tuple[list[str], list[str]]:
    reachable: list[str] = []
    unreachable: list[str] = []
    for label, url in MAINLAND_SITES:
        if is_reachable(url, timeout=timeout):
            reachable.append(label)
        else:
            unreachable.append(label)
    return reachable, unreachable


def format_report(reachable: list[str], unreachable: list[str]) -> str:
    if not unreachable:
        return f"mainland China lookup sites reachable: {', '.join(reachable)}"
    parts: list[str] = []
    if reachable:
        parts.append(f"reachable: {', '.join(reachable)}")
    parts.append(f"unreachable: {', '.join(unreachable)}")
    return (
        f"mainland China lookup sites ({'; '.join(parts)}) "
        "— researching mainland companies works best from a mainland exit"
    )


if __name__ == "__main__":
    print(format_report(*check_sites()))
