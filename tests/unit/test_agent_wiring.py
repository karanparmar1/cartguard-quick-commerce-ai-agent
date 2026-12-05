"""Checks that the real agent objects are wired to the guardrails for each provider."""

from types import SimpleNamespace

import pytest
from google.adk.tools.mcp_tool import McpToolset

from cartguard import root_agent
from cartguard.agent import build_agent, build_generate_config
from cartguard.config import ConfigError, Settings
from cartguard.guardrails import STATE_CALLS
from cartguard.models import ModelUnavailableError
from cartguard.providers import ProviderUnavailableError, UnknownProviderError, get_provider

PROVIDERS = ["zepto", "swiggy_instamart"]


def _toolset(agent) -> McpToolset:
    toolsets = [t for t in agent.tools if isinstance(t, McpToolset)]
    assert len(toolsets) == 1
    return toolsets[0]


def test_root_agent_exists_and_has_one_toolset():
    assert root_agent.name == "cartguard"
    assert len(root_agent.tools) == 1


@pytest.mark.parametrize("pid", PROVIDERS)
def test_filter_exposes_exactly_the_providers_safe_tools(pid):
    spec = get_provider(pid)
    agent = build_agent(Settings(provider=pid))
    toolset = _toolset(agent)
    assert toolset.tool_filter == list(spec.safe_tools)
    for name in spec.safe_tools:
        assert toolset._is_tool_selected(SimpleNamespace(name=name), None)
    for name in [*spec.forbidden_tools, "brand_new_tool"]:
        assert not toolset._is_tool_selected(SimpleNamespace(name=name), None)


@pytest.mark.parametrize("pid", PROVIDERS)
def test_runtime_callback_is_registered_and_enforces_the_provider(pid):
    agent = build_agent(Settings(provider=pid))
    spec = get_provider(pid)
    blocked = agent.before_tool_callback(
        SimpleNamespace(name=sorted(spec.forbidden_tools)[0]), {}, SimpleNamespace(state={})
    )
    assert blocked is not None


@pytest.mark.parametrize("pid", PROVIDERS)
def test_mcp_remote_is_pinned_https_and_official(pid):
    spec = get_provider(pid)
    params = _toolset(build_agent(Settings(provider=pid)))._connection_params.server_params
    assert params.command == "npx"
    package = next(a for a in params.args if a.startswith("mcp-remote"))
    assert "@" in package, "mcp-remote must be version-pinned"
    assert params.args[-1] == spec.mcp_url


def test_url_override_is_applied_only_on_official_hosts():
    agent = build_agent(Settings(mcp_url="https://mcp.zepto.co.in/alt"))
    assert _toolset(agent)._connection_params.server_params.args[-1].endswith("/alt")
    with pytest.raises(ConfigError, match="official host"):
        build_agent(Settings(mcp_url="https://evil.example.org/mcp"))


def test_unknown_and_planned_providers_refuse_to_build():
    with pytest.raises(UnknownProviderError):
        build_agent(Settings(provider="nope"))
    with pytest.raises(ProviderUnavailableError):
        build_agent(Settings(provider="blinkit"))


def test_tool_budget_setting_reaches_the_runtime_policy():
    agent = build_agent(Settings(max_tool_calls_per_turn=2))
    ctx = SimpleNamespace(state={})
    tool = SimpleNamespace(name="view_cart")
    assert agent.before_tool_callback(tool, {}, ctx) is None
    assert agent.before_tool_callback(tool, {}, ctx) is None
    assert agent.before_tool_callback(tool, {}, ctx) is not None
    assert ctx.state[STATE_CALLS] == 3


def test_generation_config_for_gemini_has_timeout_retries_and_temperature():
    agent = build_agent(
        Settings(model="gemini-flash-latest", model_retries=2, model_temperature=0.0)
    )
    assert agent.model == "gemini-flash-latest"
    cfg = agent.generate_content_config
    assert cfg.temperature == 0.0
    assert cfg.http_options.retry_options.attempts == 2
    assert 503 in cfg.http_options.retry_options.http_status_codes
    assert cfg.http_options.timeout == 60_000


def test_generation_config_for_other_vendors_skips_genai_http_options():
    cfg = build_generate_config(Settings(model="openai/gpt-4o"))
    assert cfg.http_options is None and cfg.temperature == 0.2


def test_other_vendor_without_litellm_fails_with_actionable_error():
    try:
        import litellm  # noqa: F401

        pytest.skip("litellm installed")
    except ImportError:
        pass
    with pytest.raises(ModelUnavailableError, match="litellm"):
        build_agent(Settings(model="openai/gpt-4o"))


def test_package_import_is_lazy_so_doctor_can_run_with_a_broken_config():
    import importlib
    import subprocess
    import sys

    code = (
        "import os; os.environ['CARTGUARD_PROVIDER']='blinkit';"
        "import cartguard.cli, cartguard.diagnostics; print('ok')"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.stdout.strip() == "ok", out.stderr
    importlib.import_module("cartguard")
