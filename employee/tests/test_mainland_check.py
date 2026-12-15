"""Tests for employee/scripts/mainland_check.py."""

from __future__ import annotations

import sys
import urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "scripts"))

import mainland_check  # noqa: E402


def test_check_sites_reports_all_reachable(monkeypatch):
    monkeypatch.setattr(mainland_check, "is_reachable", lambda url, timeout=3.0: True)
    reachable, unreachable = mainland_check.check_sites()
    assert reachable == ["qcc.com", "gsxt.gov.cn", "xiaohongshu.com"]
    assert unreachable == []
    assert mainland_check.format_report(reachable, unreachable) == (
        "mainland China lookup sites reachable: qcc.com, gsxt.gov.cn, xiaohongshu.com"
    )


def test_check_sites_reports_partial_or_unreachable(monkeypatch):
    monkeypatch.setattr(
        mainland_check,
        "is_reachable",
        lambda url, timeout=3.0: "qcc.com" in url,
    )
    reachable, unreachable = mainland_check.check_sites()
    assert reachable == ["qcc.com"]
    assert unreachable == ["gsxt.gov.cn", "xiaohongshu.com"]
    report = mainland_check.format_report(reachable, unreachable)
    assert "reachable: qcc.com" in report
    assert "unreachable: gsxt.gov.cn, xiaohongshu.com" in report
    assert "mainland exit" in report


def test_is_reachable_treats_http_4xx_as_reachable_and_urlerror_as_unreachable(monkeypatch):
    def raise_403(req, timeout=3.0):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)

    def raise_timeout(req, timeout=3.0):
        raise urllib.error.URLError("timed out")

    monkeypatch.setattr(mainland_check.urllib.request, "urlopen", raise_403)
    assert mainland_check.is_reachable("https://www.qcc.com/") is True

    monkeypatch.setattr(mainland_check.urllib.request, "urlopen", raise_timeout)
    assert mainland_check.is_reachable("https://www.gsxt.gov.cn/") is False
