"""Model resolution: Gemini by default, any LiteLLM vendor with ``vendor/model``.

Examples: ``gemini-3.5-flash-lite`` (default), ``openai/gpt-4o``, ``anthropic/claude-sonnet-4``.
Non-Gemini models need ``pip install "cartguard[litellm]"`` and that vendor's API key.
"""

from __future__ import annotations

from typing import Any

# Vendors routed through LiteLLM. Anything else is passed to ADK as a model-name string.
LITELLM_VENDORS = frozenset(
    {
        "openai",
        "anthropic",
        "azure",
        "bedrock",
        "ollama",
        "groq",
        "mistral",
        "openrouter",
        "together_ai",
        "deepseek",
        "xai",
        "cohere",
    }
)


class ModelUnavailableError(RuntimeError):
    """The requested model cannot be used (missing optional dependency)."""


def litellm_vendor(name: str) -> str | None:
    """Return the vendor prefix if ``name`` should be served via LiteLLM."""
    prefix, sep, _ = name.strip().partition("/")
    return prefix.lower() if sep and prefix.lower() in LITELLM_VENDORS else None


def is_gemini_api_model(name: str) -> bool:
    """True when the model is served by the google-genai client (supports HttpOptions)."""
    return litellm_vendor(name) is None


def resolve_model(name: str) -> Any:
    """Return what ``LlmAgent(model=...)`` needs for ``name``."""
    vendor = litellm_vendor(name)
    if vendor is None:
        return name.strip()
    try:
        from google.adk.models.lite_llm import LiteLlm
    except ImportError as exc:
        raise ModelUnavailableError(
            f"Model '{name}' needs LiteLLM. Install it with: pip install 'cartguard[litellm]' "
            f"and set the API key for '{vendor}'."
        ) from exc
    return LiteLlm(model=name.strip())
