from pathlib import Path

import pytest

from cartguard import config as cfg
from cartguard.config import (
    DEFAULT_MODEL,
    PROJECT_ROOT,
    ConfigError,
    Settings,
    find_config_file,
    resolve,
    resolve_mcp_url,
)
from cartguard.providers import get_provider


def _toml(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "cartguard.toml"
    p.write_text(text)
    return p


def test_defaults_with_empty_env_and_no_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cfg, "PROJECT_ROOT", tmp_path)
    settings, sources = resolve({})
    assert settings == Settings()
    assert set(sources.values()) == {"default"}


def test_toml_overrides_defaults(tmp_path):
    path = _toml(
        tmp_path, '[model]\nname = "my-model"\nretries = 7\n[agent]\nprovider = "swiggy"\n'
    )
    settings, sources = resolve({}, path)
    assert (settings.model, settings.model_retries, settings.provider) == ("my-model", 7, "swiggy")
    assert sources["model"].startswith("cartguard.toml")
    assert sources["mcp_remote_version"] == "default"


def test_env_overrides_toml(tmp_path):
    path = _toml(tmp_path, '[model]\nname = "from-file"\n')
    settings, sources = resolve({"CARTGUARD_MODEL": "from-env"}, path)
    assert settings.model == "from-env"
    assert sources["model"] == "env CARTGUARD_MODEL"


def test_provider_and_model_switch_by_env_only():
    s, _ = resolve({"CARTGUARD_PROVIDER": "instamart", "CARTGUARD_MODEL": "openai/gpt-4o"}, None)
    assert (s.provider, s.model) == ("instamart", "openai/gpt-4o")


def test_numeric_and_bool_coercion():
    s, _ = resolve(
        {
            "CARTGUARD_MODEL_TIMEOUT_S": "12.5",
            "CARTGUARD_MODEL_RETRIES": "3",
            "CARTGUARD_MODEL_TEMPERATURE": "0",
            "CARTGUARD_ALLOW_CUSTOM_MCP_HOST": "yes",
        },
        None,
    )
    assert (s.model_timeout_s, s.model_retries, s.model_temperature) == (12.5, 3, 0.0)
    assert s.allow_custom_mcp_host is True


def test_empty_env_value_is_ignored(tmp_path):
    path = _toml(tmp_path, '[model]\nname = "from-file"\n')
    settings, _ = resolve({"CARTGUARD_MODEL": ""}, path)
    assert settings.model == "from-file"


@pytest.mark.parametrize(
    "text",
    [
        '[model]\nnaem = "typo"\n',  # typo
        '[tools]\nallow = ["create_order"]\n',  # the allowlist is NOT configurable
        '[agent]\nsafe_tools = ["checkout"]\n',
        "[mcp]\nforbidden = []\n",
    ],
)
def test_unknown_keys_are_rejected_so_allowlists_cannot_be_set_from_config(tmp_path, text):
    with pytest.raises(ConfigError, match="unknown setting"):
        resolve({}, _toml(tmp_path, text))


def test_invalid_toml_and_bad_types(tmp_path):
    with pytest.raises(ConfigError, match="invalid TOML"):
        resolve({}, _toml(tmp_path, "[model\n"))
    with pytest.raises(ConfigError, match="expected int"):
        resolve({}, _toml(tmp_path, '[model]\nretries = "lots"\n'))
    with pytest.raises(ConfigError, match="expected float"):
        resolve({"CARTGUARD_MCP_TIMEOUT_S": "soon"}, None)
    with pytest.raises(ConfigError, match="expected bool"):
        resolve({"CARTGUARD_ALLOW_CUSTOM_MCP_HOST": "maybe"}, None)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"model_retries": 0},
        {"mcp_timeout_s": 0},
        {"model_timeout_s": -1},
        {"model": " "},
        {"provider": " "},
        {"mcp_remote_version": ""},
        {"max_tool_calls_per_turn": 0},
        {"model_temperature": 3},
        {"model_temperature": -0.1},
        {"mcp_url": "http://example.com/mcp"},
    ],
)
def test_rejects_invalid_values(kwargs):
    with pytest.raises(ConfigError):
        Settings(**kwargs)


def test_explicit_config_path_must_exist(tmp_path):
    with pytest.raises(ConfigError, match="missing file"):
        find_config_file({"CARTGUARD_CONFIG": str(tmp_path / "nope.toml")})


def test_config_file_found_in_cwd_before_project_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    expected = _toml(tmp_path, "")
    assert find_config_file({}).resolve() == expected.resolve()


def test_shipped_toml_matches_code_defaults():
    """cartguard.toml documents the defaults; they must not drift from the code."""
    settings, sources = resolve({}, PROJECT_ROOT / "cartguard.toml")
    assert settings == Settings()
    assert settings.model == DEFAULT_MODEL
    from_file = {k for k, v in sources.items() if v != "default"}
    # url / allow_custom_host are intentionally left commented out in the shipped file
    assert from_file == set(sources) - {"mcp_url", "allow_custom_mcp_host"}


@pytest.mark.parametrize("provider", ["zepto", "swiggy_instamart"])
def test_mcp_url_defaults_to_the_providers_official_url(provider):
    spec = get_provider(provider)
    assert resolve_mcp_url(Settings(provider=provider), spec) == spec.mcp_url


def test_mcp_url_override_must_stay_on_an_official_host():
    spec = get_provider("zepto")
    ok = Settings(mcp_url="https://mcp.zepto.co.in/other")
    assert resolve_mcp_url(ok, spec) == "https://mcp.zepto.co.in/other"
    with pytest.raises(ConfigError, match="not an official host"):
        resolve_mcp_url(Settings(mcp_url="https://evil.example.org/mcp"), spec)


def test_custom_host_needs_explicit_opt_in():
    spec = get_provider("zepto")
    s = Settings(mcp_url="https://staging.example.org/mcp", allow_custom_mcp_host=True)
    assert resolve_mcp_url(s, spec) == "https://staging.example.org/mcp"


def test_url_override_for_one_provider_is_rejected_for_another():
    """A Zepto URL must not be accepted when Instamart is the active provider."""
    spec = get_provider("swiggy_instamart")
    with pytest.raises(ConfigError, match="not an official host"):
        resolve_mcp_url(
            Settings(provider="swiggy_instamart", mcp_url="https://mcp.zepto.co.in/mcp"), spec
        )
