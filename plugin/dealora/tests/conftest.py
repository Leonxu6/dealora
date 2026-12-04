"""Tests run without Hermes: the plugin package is imported straight from the repo."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # <repo>/plugin


@pytest.fixture
def store(tmp_path):
    from dealora.store import Store
    return Store(tmp_path / "dealora.db")


@pytest.fixture
def company(store):
    return store.add_company("Acme Ltd", website="https://acme.example", stage="researched",
                             contact_email="buyer@acme.example")
