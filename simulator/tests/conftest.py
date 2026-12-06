"""Tests run without Hermes: the plugin package is imported straight from the repo."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin"))
