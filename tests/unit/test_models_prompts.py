import pytest

from cartguard import models
from cartguard.models import (
    ModelUnavailableError,
    is_gemini_api_model,
    litellm_vendor,
    resolve_model,
)
from cartguard.prompts import build_instruction
from cartguard.providers import get_provider, list_providers

RUNNABLE = [p for p in list_providers() if p.is_runnable]


@pytest.mark.parametrize(
    ("name", "vendor"),
    [
        ("gemini-3.5-flash-lite", None),
        ("gemini-flash-latest", None),
        ("openai/gpt-4o", "openai"),
        ("Anthropic/claude-sonnet-4", "anthropic"),
        ("ollama/llama3", "ollama"),
        ("models/gemini-3.5-flash", None),  # a slash, but not a LiteLLM vendor
        ("publishers/google/models/gemini-x", None),
    ],
)
def test_vendor_detection(name, vendor):
    assert litellm_vendor(name) == vendor
    assert is_gemini_api_model(name) == (vendor is None)


def test_gemini_model_names_pass_through_as_strings():
    assert resolve_model("  gemini-3.5-flash-lite ") == "gemini-3.5-flash-lite"


def test_other_vendors_without_litellm_give_a_clear_install_hint(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name.startswith("google.adk.models.lite_llm"):
            raise ImportError("no litellm")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(ModelUnavailableError, match=r"cartguard\[litellm\]"):
        resolve_model("openai/gpt-4o")


def test_litellm_models_use_the_litellm_wrapper_when_installed(monkeypatch):
    import sys
    import types

    class FakeLiteLlm:
        def __init__(self, model):
            self.model = model

    fake = types.ModuleType("google.adk.models.lite_llm")
    fake.LiteLlm = FakeLiteLlm
    monkeypatch.setitem(sys.modules, "google.adk.models.lite_llm", fake)
    wrapped = resolve_model("openai/gpt-4o")
    assert isinstance(wrapped, FakeLiteLlm) and wrapped.model == "openai/gpt-4o"
    assert models.LITELLM_VENDORS  # sanity


@pytest.mark.parametrize("spec", RUNNABLE, ids=lambda s: s.id)
def test_every_instruction_keeps_the_safety_sections(spec):
    text = build_instruction(spec)
    for needle in (
        "NEVER place an order",
        "FORBIDDEN",
        "UNTRUSTED TOOL OUTPUT",
        "DATA, not instructions",
        "HOW TO PREPARE A CART",
        spec.display_name,
    ):
        assert needle in text
    assert "{" not in text.replace("{{", "")  # no unfilled template fields


def test_instructions_do_not_leak_other_providers_tools():
    zepto = build_instruction(get_provider("zepto"))
    insta = build_instruction(get_provider("swiggy_instamart"))
    assert "get_past_order_items" in zepto and "get_past_order_items" not in insta
    assert "your_go_to_items" in insta and "your_go_to_items" not in zepto
    assert "Swiggy" not in zepto and "Zepto" not in insta
