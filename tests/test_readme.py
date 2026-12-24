"""The README quotes defaults and download links; these tests stop it drifting from the code."""

from dataclasses import fields
from pathlib import Path

from sitwell import models
from sitwell.config import SECTIONS

README = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")


def test_settings_table_matches_the_defaults_in_the_code():
    rows = {}
    for line in README.splitlines():
        cells = [cell.strip() for cell in line.split("|")]
        if len(cells) >= 4 and cells[1].startswith("`"):
            rows[cells[1].strip("`")] = cells[2]
    for cls in SECTIONS.values():
        for item in fields(cls):
            assert float(rows[item.name]) == getattr(cls(), item.name), item.name


def test_download_links_match_the_pinned_models():
    for spec in models.ALL_MODELS:
        assert spec.url in README
        assert spec.filename in README
