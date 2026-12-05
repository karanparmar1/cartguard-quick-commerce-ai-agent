"""Packaging regressions: what ships in the wheel must match what the tests exercise.

A clean-room install once crashed (`No module named cartguard.providers`) because the sub-package
was missing from pyproject.toml while every test ran from the source tree.
"""

from __future__ import annotations

import tomllib
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _on_disk_packages() -> set[str]:
    return {
        ".".join(p.parent.relative_to(ROOT).parts)
        for p in (ROOT / "cartguard").rglob("__init__.py")
    }


def test_every_subpackage_is_discovered_for_the_wheel():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    find = config["tool"]["setuptools"]["packages"]["find"]
    shipped = {
        pkg
        for pkg in _on_disk_packages()
        if any(fnmatch(pkg, pattern) for pattern in find["include"])
    }
    assert _on_disk_packages() <= shipped, _on_disk_packages() - shipped
    assert "cartguard.providers" in shipped


def test_console_script_target_exists():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    module, _, func = config["project"]["scripts"]["cartguard"].partition(":")
    imported = __import__(module, fromlist=[func])
    assert callable(getattr(imported, func))
