"""Minimal, comment-preserving edit of ``cartguard.toml`` for ``cartguard use ...``.

Only touches one ``key = value`` line (or adds it), keeps every comment, and refuses to leave a
file that no longer parses or validates.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from .config import ConfigError, resolve


def _fmt(value: str | int | float | bool) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def set_value(text: str, section: str, key: str, value: str | int | float | bool) -> str:
    """Return ``text`` with ``[section] key = value`` set, preserving comments."""
    lines = text.splitlines()
    header = re.compile(rf"^\s*\[{re.escape(section)}\]\s*(#.*)?$")
    any_header = re.compile(r"^\s*\[[^\]]+\]\s*(#.*)?$")
    key_re = re.compile(rf"^(\s*{re.escape(key)}\s*=\s*)(.*?)(\s+#.*)?$")

    start = next((i for i, ln in enumerate(lines) if header.match(ln)), None)
    if start is None:
        suffix = ["", f"[{section}]", f"{key} = {_fmt(value)}"]
        return "\n".join([*lines, *suffix]) + "\n"

    end = next(
        (i for i in range(start + 1, len(lines)) if any_header.match(lines[i])),
        len(lines),
    )
    for i in range(start + 1, end):
        m = key_re.match(lines[i])
        if m:
            lines[i] = f"{m.group(1)}{_fmt(value)}{m.group(3) or ''}"
            return "\n".join(lines) + "\n"
    lines.insert(start + 1, f"{key} = {_fmt(value)}")
    return "\n".join(lines) + "\n"


def update_config_file(path: Path, section: str, key: str, value: str | int | float | bool) -> None:
    """Edit ``path`` in place; restore the original if the result is invalid."""
    existed = path.exists()
    original = path.read_text(encoding="utf-8") if existed else ""
    updated = set_value(original, section, key, value)
    try:
        tomllib.loads(updated)
        path.write_text(updated, encoding="utf-8")
        resolve({}, path)  # full validation with the new value
    except (tomllib.TOMLDecodeError, ConfigError) as exc:
        if existed:
            path.write_text(original, encoding="utf-8")
        else:
            path.unlink(missing_ok=True)
        raise ConfigError(f"refusing to write invalid config: {exc}") from exc
