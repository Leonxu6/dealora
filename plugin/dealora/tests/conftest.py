"""Tests run without Hermes: the plugin package is imported straight from the repo."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # <repo>/plugin

from dealora import clock  # noqa: E402

# The suite was written on a Hong Kong clock ("a Friday morning in Hong Kong"); test_clock.py
# moves it to other zones and back.
clock.use("Asia/Hong_Kong")


@pytest.fixture
def store(tmp_path):
    from dealora.store import Store
    return Store(tmp_path / "dealora.db")


@pytest.fixture
def company(store):
    return store.add_company("Acme Ltd", website="https://acme.example", stage="researched",
                             contact_email="buyer@acme.example")
