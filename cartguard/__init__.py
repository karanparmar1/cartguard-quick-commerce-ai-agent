"""CartGuard - a cart-only grocery agent (Google ADK + MCP) with layered guardrails.

``agent`` and ``root_agent`` are imported lazily so that tooling such as
``cartguard doctor`` can run (and report a broken config) without building the agent.
ADK finds ``root_agent`` through normal attribute access, so discovery still works.
"""

from __future__ import annotations

import importlib
from typing import Any

__version__ = "0.2.0"
__all__ = ["agent", "root_agent", "__version__"]


def __getattr__(name: str) -> Any:
    if name == "agent":
        return importlib.import_module(".agent", __name__)
    if name == "root_agent":
        return importlib.import_module(".agent", __name__).root_agent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
