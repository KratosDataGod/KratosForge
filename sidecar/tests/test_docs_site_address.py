"""The docs site's address keeps its case (WR-679).

GitHub Pages serves the site at /KratosForge/, and the path is case-sensitive, so
the all-lowercase path is a 404. Every link the repository ships (README, docs,
the installer's About link and the assessment's control references) must use the served casing.
zensical.toml is website configuration, owned outside this repository's app work, so it is left out.
"""

from __future__ import annotations

import re
from pathlib import Path

from fabric_desktop.excellence.catalog import registry

ROOT = Path(__file__).resolve().parents[2]
SITE = "https://kratosdatagod.github.io/KratosForge/"
_ADDRESS = re.compile(r"kratosdatagod\.github\.io/([A-Za-z0-9_-]+)", re.IGNORECASE)
_SKIP_FILES = {"zensical.toml"}
_SKIP_DIRS = {".git", "node_modules", "site", "target", "dist", "build", "__pycache__", ".venv", ".claude"}
_SUFFIXES = {".md", ".py", ".toml", ".wxs", ".js", ".cjs", ".mjs", ".json", ".rs", ".ts", ".html", ".yml", ".yaml"}


def _files() -> list[Path]:
    out = []
    for p in ROOT.rglob("*"):
        if p.is_file() and p.suffix in _SUFFIXES and p.name not in _SKIP_FILES \
                and not _SKIP_DIRS.intersection(p.relative_to(ROOT).parts):
            out.append(p)
    return out


def test_every_link_to_the_docs_site_uses_its_served_casing():
    wrong = []
    for p in _files():
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # a binary or unreadable file holds no link we ship as text
        for n, line in enumerate(text.splitlines(), 1):
            wrong += [f"{p.relative_to(ROOT)}:{n}: {m.group(0)}" for m in _ADDRESS.finditer(line)
                      if m.group(1) != "KratosForge"]
    assert not wrong, "The docs site is served at /KratosForge/ (case-sensitive):\n" + "\n".join(wrong)


def test_the_installer_about_link_points_at_the_served_address():
    assert f'Value="{SITE}"' in (ROOT / "app/installer/kratosforge.wxs").read_text(encoding="utf-8")


def test_every_control_reference_to_the_docs_site_resolves_under_the_served_path():
    refs = [r["url"] for c in registry().controls() for r in c.references if "github.io" in r["url"]]
    assert refs, "the controls cite the docs site, so this test must see some references"
    assert all(u.startswith(SITE) for u in refs), [u for u in refs if not u.startswith(SITE)]
