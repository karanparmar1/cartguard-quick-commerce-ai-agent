import tomllib
from pathlib import Path

import pytest

from cartguard.config import PROJECT_ROOT, ConfigError, resolve
from cartguard.tomledit import set_value, update_config_file

SAMPLE = """\
# top comment
[agent]
provider = "zepto"   # keep this comment
max_tool_calls_per_turn = 20

[model]
name = "gemini-3.5-flash-lite"   # model comment
retries = 4
"""


def test_replaces_value_and_keeps_comments():
    out = set_value(SAMPLE, "agent", "provider", "swiggy_instamart")
    assert 'provider = "swiggy_instamart"   # keep this comment' in out
    assert "# top comment" in out and "# model comment" in out
    assert tomllib.loads(out)["agent"]["provider"] == "swiggy_instamart"
    assert tomllib.loads(out)["model"]["name"] == "gemini-3.5-flash-lite"  # untouched


def test_only_touches_the_requested_section():
    text = '[agent]\nname = "a"\n[model]\nname = "b"\n'
    data = tomllib.loads(set_value(text, "model", "name", "c"))
    assert data == {"agent": {"name": "a"}, "model": {"name": "c"}}


def test_adds_missing_key_and_missing_section():
    out = set_value("[model]\nretries = 4\n", "model", "name", "m")
    assert tomllib.loads(out)["model"] == {"retries": 4, "name": "m"}
    out = set_value("", "agent", "provider", "zepto")
    assert tomllib.loads(out) == {"agent": {"provider": "zepto"}}


def test_values_with_quotes_and_backslashes_are_escaped():
    out = set_value("[model]\n", "model", "name", 'a"b\\c')
    assert tomllib.loads(out)["model"]["name"] == 'a"b\\c'


def test_update_writes_valid_files_and_validates(tmp_path):
    path = tmp_path / "cartguard.toml"
    path.write_text(SAMPLE)
    update_config_file(path, "agent", "provider", "swiggy_instamart")
    assert resolve({}, path)[0].provider == "swiggy_instamart"


def test_update_rolls_back_when_result_would_be_invalid(tmp_path):
    path = tmp_path / "cartguard.toml"
    path.write_text(SAMPLE)
    with pytest.raises(ConfigError, match="refusing"):
        update_config_file(path, "model", "retries", 0)  # fails validation
    assert path.read_text() == SAMPLE


def test_update_creates_file_when_missing_and_cleans_up_on_failure(tmp_path):
    path = tmp_path / "new.toml"
    update_config_file(path, "agent", "provider", "zepto")
    assert resolve({}, path)[0].provider == "zepto"
    bad = tmp_path / "bad.toml"
    with pytest.raises(ConfigError):
        update_config_file(bad, "model", "retries", 0)
    assert not bad.exists()


def test_the_shipped_file_survives_a_switch_with_comments_intact(tmp_path):
    copy = tmp_path / "cartguard.toml"
    copy.write_text((PROJECT_ROOT / "cartguard.toml").read_text())
    update_config_file(copy, "agent", "provider", "swiggy_instamart")
    update_config_file(copy, "model", "name", "gemini-flash-latest")
    text = copy.read_text()
    assert "# CartGuard settings" in text and "# Precedence" in text
    s = resolve({}, Path(copy))[0]
    assert (s.provider, s.model) == ("swiggy_instamart", "gemini-flash-latest")
