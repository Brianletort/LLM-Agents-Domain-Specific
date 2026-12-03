"""Repo locations. Clip folders stay thin; the implementation lives here."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "shared" / "src"
FIXTURES = ROOT / "shared" / "fixtures"
DOMAINS = ROOT / "shared" / "domains"
MODULE_GLOBS = (
    "module-01-design-and-specialize/clip-*/checkpoint.yaml",
    "module-02-integrate-and-operate/clip-*/checkpoint.yaml",
)
