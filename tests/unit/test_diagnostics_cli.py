"""Tests for ``cartguard doctor`` / CLI logic. No network, no credentials."""

from pathlib import Path

import pytest

from cartguard import cli
from cartguard.config import Settings
from cartguard.diagnostics import (
    FAIL,
    OK,
    WARN,
    check_api_key,
    check_mcp_login,
    check_mcp_tools,
    check_model,
    check_node,
    check_provider,
    check_python,
    mask,
    mcp_login_file_prefix,
    run_doctor,
)
from cartguard.providers import get_provider

KEY = "AIzaSyFAKEKEYFORTESTS1234567890"
ZEPTO = get_provider("zepto")
INSTA = get_provider("swiggy_instamart")


def test_mask_never_reveals_full_secret():
    assert KEY not in mask(KEY)
    assert mask("short") == "***"


def test_python_and_node_checks():
    assert check_python((3, 12, 1)).status == OK
    assert check_python((3, 9, 0)).status == FAIL
    assert check_node(lambda _: "/usr/bin/npx").status == OK
    assert check_node(lambda _: None).status == FAIL


def test_api_key_check():
    assert check_api_key({})[0].status == FAIL
    assert check_api_key({"GOOGLE_API_KEY": "your-gemini-api-key"})[0].status == FAIL
    check, key = check_api_key({"GOOGLE_API_KEY": KEY})
    assert check.status == OK and key == KEY and KEY not in check.detail


def test_provider_check_statuses():
    assert check_provider(Settings(provider="zepto"))[0].status == OK
    insta, spec = check_provider(Settings(provider="swiggy_instamart"))
    assert insta.status == WARN and "EXPERIMENTAL" in insta.detail and spec is INSTA
    assert check_provider(Settings(provider="blinkit"))[0].status == FAIL
    assert check_provider(Settings(provider="nope"))[0].status == FAIL
    bad_url = Settings(mcp_url="https://evil.example.org/mcp")
    assert check_provider(bad_url)[0].status == FAIL


def test_model_check_reports_failure_message():
    def boom(*_):
        raise RuntimeError("404 NOT_FOUND model is retired")

    result = check_model(Settings(), KEY, boom)
    assert result.status == FAIL
    assert "NOT_FOUND" in result.detail and "cartguard models" in result.detail
    assert check_model(Settings(), KEY, lambda *_: None).status == OK


def test_litellm_models_are_not_probed_with_the_gemini_key():
    def must_not_run(*_):
        raise AssertionError("probed a non-Gemini model with the Gemini client")

    assert check_model(Settings(model="openai/gpt-4o"), KEY, must_not_run).status == WARN


def test_login_check_is_per_provider(tmp_path):
    (tmp_path / "v1").mkdir()
    (tmp_path / "v1" / f"{mcp_login_file_prefix(ZEPTO.mcp_url)}_tokens.json").write_text("{}")
    assert check_mcp_login(ZEPTO, ZEPTO.mcp_url, tmp_path).status == OK
    # a cached Zepto login says nothing about Instamart
    assert check_mcp_login(INSTA, INSTA.mcp_url, tmp_path).status == WARN
    assert check_mcp_login(ZEPTO, ZEPTO.mcp_url, tmp_path / "missing").status == WARN


def _lister(names):
    async def lister(_settings, _spec):
        return names

    return lister


@pytest.mark.parametrize("spec", [ZEPTO, INSTA], ids=lambda s: s.id)
def test_mcp_drift_flags_unreviewed_tools(spec):
    names = [*spec.safe_tools, *spec.forbidden_tools, "brand_new_tool"]
    checks = {c.name: c for c in check_mcp_tools(Settings(), spec, _lister(names))}
    assert checks["New tools"].status == WARN and "brand_new_tool" in checks["New tools"].detail


def test_mcp_drift_flags_allowlisted_tool_missing_on_server():
    names = [t for t in INSTA.safe_tools if t != "get_cart"]
    checks = {c.name: c for c in check_mcp_tools(Settings(), INSTA, _lister(names))}
    assert "get_cart" in checks["Allowlist drift"].detail


def test_mcp_clean_when_everything_classified():
    names = [*ZEPTO.safe_tools, *ZEPTO.forbidden_tools]
    assert all(c.status == OK for c in check_mcp_tools(Settings(), ZEPTO, _lister(names)))


def test_mcp_server_failure_is_reported_not_raised():
    async def broken(_s, _p):
        raise ConnectionError("no route")

    assert check_mcp_tools(Settings(), ZEPTO, broken)[0].status == FAIL


def test_run_doctor_offline_skips_network():
    def must_not_run(*_):
        raise AssertionError("network used in offline mode")

    checks = run_doctor({"GOOGLE_API_KEY": KEY}, offline=True, probe=must_not_run)
    assert not any(c.name.startswith("Model") for c in checks)


def test_run_doctor_reports_broken_config_without_crashing():
    checks = run_doctor({"CARTGUARD_MODEL_RETRIES": "zero"}, offline=True)
    assert any(c.name == "Config" and c.status == FAIL for c in checks)


def test_run_doctor_for_each_provider_uses_its_own_allowlist():
    zepto = run_doctor({"CARTGUARD_PROVIDER": "zepto", "GOOGLE_API_KEY": KEY}, offline=True)
    insta = run_doctor({"CARTGUARD_PROVIDER": "instamart", "GOOGLE_API_KEY": KEY}, offline=True)
    z = next(c for c in zepto if c.name == "Tool allowlist")
    i = next(c for c in insta if c.name == "Tool allowlist")
    assert "11 allowed" in z.detail and "5 allowed" in i.detail


def test_run_doctor_flags_unavailable_provider():
    checks = run_doctor({"CARTGUARD_PROVIDER": "blinkit", "GOOGLE_API_KEY": KEY}, offline=True)
    provider = next(c for c in checks if c.name == "Provider")
    assert provider.status == FAIL and "llms.txt" in provider.detail


# ---- CLI ----------------------------------------------------------------------------------


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "ENV_PATH", Path(".env"))
    monkeypatch.setattr(cli, "read_dotenv", lambda: None)
    monkeypatch.delenv("CARTGUARD_PROVIDER", raising=False)
    monkeypatch.delenv("CARTGUARD_MODEL", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    return tmp_path


def test_cli_init_writes_private_env_file(workdir, capsys):
    assert cli.main(["init", "--key", KEY, "--no-verify"]) == 0
    env = workdir / ".env"
    assert env.read_text() == f"GOOGLE_API_KEY={KEY}\n"
    assert env.stat().st_mode & 0o777 == 0o600
    assert KEY not in capsys.readouterr().out


def test_cli_init_does_not_overwrite_without_force(workdir):
    (workdir / ".env").write_text("GOOGLE_API_KEY=keep-me\n")
    assert cli.main(["init", "--key", KEY, "--no-verify"]) == 0
    assert (workdir / ".env").read_text() == "GOOGLE_API_KEY=keep-me\n"


def test_cli_init_requires_key_when_not_interactive(workdir, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert cli.main(["init", "--no-verify"]) == 1
    assert not (workdir / ".env").exists()


def test_cli_config_masks_key_and_shows_provider(workdir, monkeypatch, capsys):
    monkeypatch.setenv("GOOGLE_API_KEY", KEY)
    assert cli.main(["config"]) == 0
    out = capsys.readouterr().out
    assert KEY not in out and "provider" in out and "model" in out


def test_cli_providers_lists_status_and_reasons(workdir, capsys):
    assert cli.main(["providers"]) == 0
    out = capsys.readouterr().out
    assert "zepto" in out and "swiggy_instamart" in out and "blinkit" in out
    assert "experimental" in out and "planned" in out and "llms.txt" in out


def test_cli_use_provider_switches_and_warns_for_experimental(workdir, capsys):
    cfg = workdir / "cartguard.toml"
    cfg.write_text('[agent]\nprovider = "zepto"  # c\n')
    assert cli.main(["use", "provider", "instamart"]) == 0
    assert 'provider = "swiggy_instamart"' in cfg.read_text()
    assert "EXPERIMENTAL" in capsys.readouterr().out


@pytest.mark.parametrize("bad", ["blinkit", "nope"])
def test_cli_use_provider_refuses_planned_and_unknown(workdir, capsys, bad):
    cfg = workdir / "cartguard.toml"
    cfg.write_text('[agent]\nprovider = "zepto"\n')
    assert cli.main(["use", "provider", bad]) == 1
    assert 'provider = "zepto"' in cfg.read_text()  # unchanged
    assert "✗" in capsys.readouterr().out


def test_cli_use_model_verifies_then_saves(workdir, monkeypatch, capsys):
    cfg = workdir / "cartguard.toml"
    cfg.write_text('[model]\nname = "old"\n')
    monkeypatch.setenv("GOOGLE_API_KEY", KEY)
    monkeypatch.setattr("cartguard.diagnostics.probe_model", lambda *a, **k: None)
    monkeypatch.setattr(cli, "check_model", lambda s, k: check_model(s, k, lambda *_: None))
    assert cli.main(["use", "model", "gemini-flash-latest"]) == 0
    assert 'name = "gemini-flash-latest"' in cfg.read_text()


def test_cli_use_model_does_not_save_a_broken_model(workdir, monkeypatch):
    cfg = workdir / "cartguard.toml"
    cfg.write_text('[model]\nname = "old"\n')
    monkeypatch.setenv("GOOGLE_API_KEY", KEY)

    def broken(*_):
        raise RuntimeError("404 NOT_FOUND")

    monkeypatch.setattr(cli, "check_model", lambda s, k: check_model(s, k, broken))
    assert cli.main(["use", "model", "gemini-2.5-flash"]) == 1
    assert 'name = "old"' in cfg.read_text()


def test_cli_use_warns_when_env_overrides_the_file(workdir, monkeypatch, capsys):
    (workdir / "cartguard.toml").write_text('[agent]\nprovider = "zepto"\n')
    monkeypatch.setenv("CARTGUARD_PROVIDER", "zepto")
    assert cli.main(["use", "provider", "instamart"]) == 0
    assert "overrides" in capsys.readouterr().out


def test_cli_requires_a_command():
    with pytest.raises(SystemExit):
        cli.main([])


def test_probe_uses_the_same_gemini_api_version_as_adk(monkeypatch):
    """Regression: probing on v1 wrongly rejected v1beta-only models such as *-latest aliases."""
    from google.adk.models.google_llm import Gemini

    monkeypatch.setenv("GOOGLE_API_KEY", "fake-key-for-tests")  # building a client needs one

    from cartguard.diagnostics import GEMINI_API_VERSION

    adk_version = Gemini(model="gemini-3.5-flash-lite").api_client._api_client._http_options
    assert adk_version.api_version == GEMINI_API_VERSION


def test_probe_and_list_models_build_their_client_with_that_version(monkeypatch):
    from google import genai

    from cartguard import diagnostics

    seen = []

    class FakeClient:
        def __init__(self, **kw):
            seen.append(kw["http_options"].api_version)
            self.models = self

        def generate_content(self, **_):
            return None

        def list(self):
            return []

    monkeypatch.setattr(genai, "Client", FakeClient)
    diagnostics.probe_model(KEY, "m")
    diagnostics.list_models(KEY)
    assert seen == [diagnostics.GEMINI_API_VERSION] * 2


# --- cartguard search (read-only, model-free) -------------------------------------------------


def _fake_result():
    from cartguard.compare import Offer, SearchResult

    def o(name, price, pack, stock=5, ad=False):
        return Offer(
            provider="zepto",
            product_id=f"id-{name}",
            name=name,
            price_paise=price,
            mrp_paise=price + 200,
            pack_text=pack,
            in_stock=stock > 0,
            sponsored=ad,
        )

    return SearchResult(
        "zepto",
        (
            o("Big", 8000, "1 L"),
            o("Small", 1800, "200 ml", ad=True),
            o("Gone", 100, "1 L", stock=0),
        ),
        skipped=1,
    )


def test_cli_search_prints_ranked_table_without_ids_and_with_honest_footer(monkeypatch, capsys):
    from cartguard import cli

    monkeypatch.setattr(cli, "_search", lambda settings, q, address=None, near=None: _fake_result())
    assert cli.main(["search", "milk", "--provider", "zepto"]) == 0
    out = capsys.readouterr().out
    assert out.index("Big") < out.index("Small") < out.index("Gone")  # per-unit order, OOS last
    assert "OUT OF STOCK" in out and "sponsored" in out and "id-" not in out
    assert "Item prices only" in out and "1 result(s) could not be read" in out


@pytest.mark.parametrize("provider", ["blinkit", "bigbasket", "nope"])
def test_cli_search_refuses_planned_and_unknown_providers(capsys, provider):
    from cartguard import cli

    assert cli.main(["search", "milk", "--provider", provider]) == 1
    assert "✗" in capsys.readouterr().out


def test_cli_search_reports_platform_problems_instead_of_crashing(monkeypatch, capsys):
    from cartguard import cli
    from cartguard.compare import AdapterUnavailable

    def boom(settings, q, address=None, near=None):
        raise AdapterUnavailable("not verified yet")

    monkeypatch.setattr(cli, "_search", boom)
    assert cli.main(["search", "milk", "--provider", "swiggy_instamart"]) == 1
    assert "not verified yet" in capsys.readouterr().out


def test_cli_search_asks_which_address_without_showing_phone_numbers(monkeypatch, capsys):
    from cartguard import cli
    from cartguard.compare import NeedsAddressChoice
    from cartguard.compare.instamart import SavedAddress

    def ask(settings, q, address=None, near=None):
        raise NeedsAddressChoice(
            (SavedAddress("abcdef12-0000", "Home", "HOME", "1 Test St"),), "choose an address"
        )

    monkeypatch.setattr(cli, "_search", ask)
    assert cli.main(["search", "milk", "--provider", "swiggy_instamart"]) == 1
    out = capsys.readouterr().out
    assert "Home: 1 Test St" in out and "--address abcdef12" in out


@pytest.mark.parametrize("bad", ["12", "a,b", "95,10", "10,200", "1,2,3"])
def test_cli_search_rejects_a_bad_near_value(capsys, bad):
    from cartguard import cli

    assert cli.main(["search", "milk", "--provider", "zepto", "--near", bad]) == 1
    assert "--near" in capsys.readouterr().out


def test_cli_search_passes_address_and_near_through(monkeypatch):
    from cartguard import cli

    seen = {}

    def spy(settings, q, address=None, near=None):
        seen.update(address=address, near=near)
        return _fake_result()

    monkeypatch.setattr(cli, "_search", spy)
    cli.main(
        [
            "search",
            "milk",
            "--provider",
            "swiggy_instamart",
            "--address",
            "Home",
            "--near",
            "12.9,77.5",
        ]
    )
    assert seen == {"address": "Home", "near": (12.9, 77.5)}


def _provider_result(provider, price):
    from cartguard.compare.models import Offer, SearchResult

    return SearchResult(
        provider,
        (Offer(provider, f"id-{provider}", "Amul Taaza Milk", price, 3000, "500 ml", True),),
    )


def test_cli_compare_lines_up_the_same_product_and_hides_ids(monkeypatch, capsys):
    from cartguard import cli

    prices = {"zepto": 2800, "swiggy_instamart": 2500}
    monkeypatch.setattr(
        cli,
        "_search",
        lambda settings, q, address=None, near=None: _provider_result(
            settings.provider, prices[settings.provider]
        ),
    )
    args = ["compare", "amul taaza milk", "--providers", "zepto", "swiggy_instamart"]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "Swiggy Instamart, ₹3 less" in out and "same product" in out
    assert "id-" not in out and "Item prices only" in out


def test_cli_compare_names_the_app_it_could_not_read_and_still_shows_the_rest(monkeypatch, capsys):
    from cartguard import cli
    from cartguard.compare import AdapterUnavailable

    def search(settings, q, address=None, near=None):
        if settings.provider == "swiggy_instamart":
            raise AdapterUnavailable("login expired")
        return _provider_result("zepto", 2800)

    monkeypatch.setattr(cli, "_search", search)
    args = ["compare", "amul taaza milk", "--providers", "zepto", "swiggy_instamart"]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "Not compared - Swiggy Instamart: login expired" in out
    assert "only on Zepto" in out


def test_cli_compare_fails_when_no_app_answers(monkeypatch, capsys):
    from cartguard import cli
    from cartguard.compare import GatewayError

    def boom(settings, q, address=None, near=None):
        raise GatewayError("down")

    monkeypatch.setattr(cli, "_search", boom)
    assert cli.main(["compare", "milk", "--providers", "zepto"]) == 1
    assert "Not compared" in capsys.readouterr().out


def test_cli_compare_refuses_planned_providers_up_front(monkeypatch, capsys):
    from cartguard import cli

    monkeypatch.setattr(cli, "_search", lambda *a, **k: pytest.fail("must not search"))
    assert cli.main(["compare", "milk", "--providers", "zepto", "blinkit"]) == 1
    assert "✗" in capsys.readouterr().out
