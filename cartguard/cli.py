"""``cartguard`` command line: init, doctor, config, models, providers, use, search."""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import getpass
import os
import sys
from pathlib import Path

from . import __version__
from .config import (
    CONFIG_FILENAME,
    PROJECT_ROOT,
    ConfigError,
    find_config_file,
    read_dotenv,
    resolve,
)
from .diagnostics import FAIL, OK, check_model, list_models, mask, run_doctor
from .providers import (
    ProviderUnavailableError,
    UnknownProviderError,
    get_provider,
    list_providers,
)
from .tomledit import update_config_file

ENV_PATH = Path(".env")
ICONS = {OK: "✓", "warn": "!", FAIL: "✗"}


def _config_path() -> Path:
    return find_config_file() or PROJECT_ROOT / CONFIG_FILENAME


def cmd_config(_: argparse.Namespace) -> int:
    """Print effective settings and where each value comes from."""
    read_dotenv()
    try:
        settings, sources = resolve()
    except ConfigError as exc:
        print(f"✗ {exc}")
        return 1
    width = max(len(k) for k in sources)
    for attr, source in sources.items():
        value = getattr(settings, attr) or "(provider default)"
        print(f"{attr:<{width}}  {value!s:<40}  ({source})")
    key = os.environ.get("GOOGLE_API_KEY", "")
    print(f"{'GOOGLE_API_KEY':<{width}}  {mask(key) if key else 'NOT SET':<40}  (env / .env)")
    return 0


def cmd_providers(_: argparse.Namespace) -> int:
    """List supported quick-commerce platforms and their status."""
    read_dotenv()
    try:
        active = resolve()[0].provider
    except ConfigError:
        active = ""
    for p in list_providers():
        marker = "→" if p.id == active else " "
        tools = (
            f"{len(p.safe_tools)} allowed / {len(p.forbidden_tools)} forbidden"
            if p.is_runnable
            else "-"
        )
        print(f"{marker} {p.id:<18} {p.status:<13} {tools}")
        note = p.unsupported_reason if p.status == "planned" else p.verification
        if p.status != "supported":
            print(f"    {note}")
    print("\nSwitch with: cartguard use provider <id>")
    return 0


def cmd_models(_: argparse.Namespace) -> int:
    """List Gemini models available to your key."""
    read_dotenv()
    key = os.environ.get("GOOGLE_API_KEY", "")
    if not key:
        print("✗ GOOGLE_API_KEY is not set. Run `cartguard init`.")
        return 1
    try:
        settings, _ = resolve()
        names = list_models(key)
    except Exception as exc:
        print(f"✗ {type(exc).__name__}: {exc}")
        return 1
    for name in names:
        print(("→ " if name == settings.model else "  ") + name)
    print(f"\n{len(names)} listed. Listed does not guarantee usable; run `cartguard doctor`.")
    print("Switch with: cartguard use model <name>   (other vendors: openai/gpt-4o via LiteLLM)")
    return 0


def cmd_use(args: argparse.Namespace) -> int:
    """Switch provider or model in cartguard.toml (verified first, comments preserved)."""
    read_dotenv()
    path = _config_path()
    if args.what == "provider":
        try:
            spec = get_provider(args.value)
        except (UnknownProviderError, ProviderUnavailableError) as exc:
            print(f"✗ {exc}")
            return 1
        update_config_file(path, "agent", "provider", spec.id)
        print(f"✓ Provider set to {spec.display_name} ({spec.id}) in {path.name}")
        if spec.status == "experimental":
            print(f"! EXPERIMENTAL: {spec.verification}")
        print(
            "  Next: cartguard doctor --mcp   (signs you in on first run), then restart `adk web`."
        )
        env_name, current = "CARTGUARD_PROVIDER", spec.id
    else:
        if not args.no_verify:
            key = os.environ.get("GOOGLE_API_KEY", "")
            probe_settings = resolve({"CARTGUARD_MODEL": args.value})[0]
            result = check_model(probe_settings, key) if key else None
            if result is not None:
                print(f"{ICONS[result.status]} {result.name}: {result.detail}")
                if result.status == FAIL:
                    print("Not saved. Use --no-verify to save anyway.")
                    return 1
        try:
            update_config_file(path, "model", "name", args.value)
        except ConfigError as exc:
            print(f"✗ {exc}")
            return 1
        print(f"✓ Model set to {args.value} in {path.name}. Restart `adk web` to apply.")
        env_name, current = "CARTGUARD_MODEL", args.value
    if os.environ.get(env_name) not in (None, "", current):
        print(f"! {env_name} is set in your environment and overrides {path.name}.")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    """Check Python, Node, config, provider, API key, model and (optionally) the MCP server."""
    read_dotenv()
    env = dict(os.environ)
    if args.provider:
        env["CARTGUARD_PROVIDER"] = args.provider
    checks = run_doctor(env, offline=args.offline, mcp=args.mcp)
    for c in checks:
        print(f"{ICONS[c.status]} {c.name}: {c.detail}")
    failed = [c for c in checks if c.status == FAIL]
    print()
    if failed:
        print(f"{len(failed)} problem(s) found. Fix the ✗ lines and re-run `cartguard doctor`.")
        return 1
    print("All good. Start the agent with:  adk web .   (then pick 'cartguard')")
    return 0


def _search(settings, query: str, address: str | None = None, near=None):
    """One read-only search through the model-free gateway (replaced in tests)."""
    from .compare import ReadOnlyGateway

    async def go():
        async with ReadOnlyGateway(settings) as gateway:
            return await gateway.search(query, address=address, near=near)

    return asyncio.run(go())


def _parse_near(text: str | None) -> tuple[float, float] | None:
    if not text:
        return None
    try:
        lat_text, lon_text = text.split(",")
        lat, lon = float(lat_text), float(lon_text)
    except ValueError:
        raise ConfigError("--near must look like 12.9716,77.5946") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ConfigError("--near latitude must be -90..90 and longitude -180..180")
    return lat, lon


def cmd_search(args: argparse.Namespace) -> int:
    """Search the active platform and rank results by price per unit. Reads only."""
    from .compare import GatewayError, NeedsAddressChoice, ReadOnlyViolation
    from .compare.models import UnexpectedResponse
    from .compare.render import format_table

    try:
        settings, _ = resolve()
        if args.provider:
            settings = dataclasses.replace(settings, provider=args.provider)
        spec = get_provider(settings.provider)
        near = _parse_near(args.near)
        print(f"Searching {spec.display_name} for {args.query!r} (read-only)...\n")
        result = _search(settings, args.query, args.address, near)
    except NeedsAddressChoice as exc:
        print(f"✗ {exc}\n")
        for i, a in enumerate(exc.candidates, 1):
            label = a.tag or a.category or "Address"
            print(f"  {i}. {label}: {a.line}   (--address {a.id[:8]})")
        return 1
    except (ConfigError, UnknownProviderError, ProviderUnavailableError) as exc:
        print(f"✗ {exc}")
        return 1
    except (GatewayError, ReadOnlyViolation, UnexpectedResponse) as exc:
        print(f"✗ {exc}")
        return 1
    print(format_table(result, limit=args.limit, query=args.query))
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    """Search several apps and line up the same product side by side. Reads only."""
    from .compare import AdapterUnavailable, GatewayError, NeedsAddressChoice, ReadOnlyViolation
    from .compare.comparison import build_comparison, format_comparison
    from .compare.models import UnexpectedResponse

    try:
        settings, _ = resolve()
        near = _parse_near(args.near)
        specs = [get_provider(p) for p in dict.fromkeys(args.providers)]
    except (ConfigError, UnknownProviderError, ProviderUnavailableError) as exc:
        print(f"✗ {exc}")
        return 1
    print(
        f"Comparing {args.query!r} on {', '.join(s.display_name for s in specs)} (read-only)...\n"
    )
    results, failed = [], []
    for spec in specs:
        try:
            results.append(
                _search(
                    dataclasses.replace(settings, provider=spec.id), args.query, args.address, near
                )
            )
        except NeedsAddressChoice as exc:
            print(f"✗ {spec.display_name}: {exc}\n")
            for i, a in enumerate(exc.candidates, 1):
                print(
                    f"  {i}. {a.tag or a.category or 'Address'}: {a.line}   (--address {a.id[:8]})"
                )
            return 1
        except (
            ProviderUnavailableError,
            AdapterUnavailable,
            GatewayError,
            ReadOnlyViolation,
        ) as exc:
            failed.append(f"{spec.display_name}: {exc}")
        except UnexpectedResponse as exc:
            failed.append(f"{spec.display_name}: unreadable response ({exc})")
    for line in failed:
        print(f"! Not compared - {line}")
    if failed:
        print()
    if not results:
        return 1
    names = {s.id: s.display_name for s in specs}
    print(format_comparison(build_comparison(results, args.query), names, limit=args.limit))
    return 0


def cmd_cart_snapshot(args: argparse.Namespace) -> int:
    from .cart import CartWriteError
    from .cart.session import CartSession
    from .config import resolve

    try:
        settings, _ = resolve()
        if args.provider:
            settings = dataclasses.replace(settings, provider=args.provider)
        get_provider(settings.provider)
    except (ConfigError, UnknownProviderError, ProviderUnavailableError) as exc:
        print(f"✗ {exc}")
        return 1

    async def go():
        async with CartSession(settings) as session:
            return await session.snapshot()

    try:
        record = asyncio.run(go())
    except CartWriteError as exc:
        print(f"✗ {exc}")
        return 1
    print(f"✓ Snapshot {record.id}\n{CartSession.describe(record)}")
    return 0


def cmd_cart_list(args: argparse.Namespace) -> int:
    from .cart import Journal
    from .config import resolve

    try:
        settings, _ = resolve()
        provider = args.provider or settings.provider
        if args.provider:
            get_provider(provider)
    except (ConfigError, UnknownProviderError, ProviderUnavailableError) as exc:
        print(f"✗ {exc}")
        return 1
    rows = Journal().list_ids(provider if args.provider else None)
    if not rows:
        print("No snapshots yet. Run: cartguard cart snapshot")
        return 0
    for prov, sid, when in rows[: args.limit]:
        print(f"{prov:<18} {sid}  ({when})")
    return 0


def cmd_cart_show(args: argparse.Namespace) -> int:
    from .cart import CartWriteError, Journal
    from .cart.session import CartSession
    from .config import resolve

    try:
        settings, _ = resolve()
        provider = args.provider or settings.provider
        get_provider(provider)
        record = Journal().load(provider, args.snapshot_id)
    except (ConfigError, UnknownProviderError, ProviderUnavailableError, CartWriteError) as exc:
        print(f"✗ {exc}")
        return 1
    print(f"Snapshot {record.id} ({record.created_at})\n{CartSession.describe(record)}")
    return 0


def cmd_cart_restore(args: argparse.Namespace) -> int:
    from .cart import CartWriteError
    from .cart.session import CartSession
    from .config import resolve

    if not args.yes:
        print("✗ This writes your real cart on the platform. Pass --yes to confirm.")
        return 1
    try:
        settings, _ = resolve()
        provider = args.provider or settings.provider
        settings = dataclasses.replace(settings, provider=provider)
        get_provider(provider)
        from .cart.journal import Journal

        record = Journal().load(provider, args.snapshot_id)
    except (ConfigError, UnknownProviderError, ProviderUnavailableError, CartWriteError) as exc:
        print(f"✗ {exc}")
        return 1

    async def go():
        async with CartSession(settings) as session:
            return await session.restore(record, verify=not args.no_verify)

    try:
        result = asyncio.run(go())
    except CartWriteError as exc:
        print(f"✗ {exc}")
        return 1
    print(
        f"✓ Restored snapshot {args.snapshot_id}\n"
        f"  Journal before write: {result.journal_before_write.id}\n"
        f"  Verified: {result.verified}"
    )
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    """Create .env with your Gemini API key (hidden input), verified before saving."""
    if ENV_PATH.exists() and not args.force:
        print(f"✓ {ENV_PATH} already exists (use --force to overwrite).")
        return 0
    key = args.key or os.environ.get("GOOGLE_API_KEY", "")
    if not key:
        if not sys.stdin.isatty():
            print("✗ No key given. Pass --key or set GOOGLE_API_KEY, or run in a terminal.")
            return 1
        print("Get a free key at https://aistudio.google.com/app/apikey")
        key = getpass.getpass("Paste your Gemini API key (hidden): ").strip()
    if not key:
        print("✗ Empty key; nothing written.")
        return 1
    if not args.no_verify:
        settings, _ = resolve()
        result = check_model(settings, key)
        print(f"{ICONS[result.status]} {result.name}: {result.detail}")
        if result.status == FAIL:
            print("Key not saved. Fix the problem above, or use --no-verify to save anyway.")
            return 1
    ENV_PATH.write_text(f"GOOGLE_API_KEY={key}\n", encoding="utf-8")
    ENV_PATH.chmod(0o600)
    print(f"✓ Wrote {ENV_PATH} (permissions 600). It is git-ignored.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cartguard", description="CartGuard setup helper")
    p.add_argument("--version", action="version", version=f"cartguard {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init", help="create .env with your API key")
    s.add_argument("--key", help="API key (otherwise prompted, hidden)")
    s.add_argument("--force", action="store_true", help="overwrite an existing .env")
    s.add_argument("--no-verify", action="store_true", help="skip the live key check")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("config", help="show effective settings and their sources")
    s.set_defaults(func=cmd_config)

    s = sub.add_parser("providers", help="list quick-commerce platforms and their status")
    s.set_defaults(func=cmd_providers)

    s = sub.add_parser("models", help="list Gemini models your key can use")
    s.set_defaults(func=cmd_models)

    s = sub.add_parser("use", help="switch provider or model in cartguard.toml")
    s.add_argument("what", choices=["provider", "model"])
    s.add_argument("value", help="provider id (see `cartguard providers`) or model name")
    s.add_argument("--no-verify", action="store_true", help="(model) skip the live check")
    s.set_defaults(func=cmd_use)

    s = sub.add_parser("search", help="find a product and rank it by price per unit (read-only)")
    s.add_argument("query", help='e.g. "amul taaza milk 500 ml"')
    s.add_argument("--provider", help="search this provider instead of the configured one")
    s.add_argument("--limit", type=int, default=10, help="rows to show (default 10)")
    s.add_argument("--address", help="saved address to search near: id prefix or tag (Instamart)")
    s.add_argument("--near", help="LAT,LON hint to rank nearby saved addresses (Instamart)")
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("compare", help="line up the same product across apps (read-only)")
    s.add_argument("query", help='e.g. "amul taaza milk"')
    s.add_argument(
        "--providers", nargs="+", required=True, help="apps to compare, e.g. zepto swiggy_instamart"
    )
    s.add_argument("--limit", type=int, default=10, help="rows to show (default 10)")
    s.add_argument("--address", help="saved address to search near: id prefix or tag (Instamart)")
    s.add_argument("--near", help="LAT,LON hint to rank nearby saved addresses (Instamart)")
    s.set_defaults(func=cmd_compare)

    cart = sub.add_parser("cart", help="crash-safe cart snapshots and restore")
    cart_sub = cart.add_subparsers(dest="cart_command", required=True)
    s = cart_sub.add_parser("snapshot", help="read the live cart and save a local journal entry")
    s.add_argument("--provider", help="platform (default: configured provider)")
    s.set_defaults(func=cmd_cart_snapshot)
    s = cart_sub.add_parser("list", help="list local snapshot ids")
    s.add_argument("--provider", help="filter by platform")
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(func=cmd_cart_list)
    s = cart_sub.add_parser("show", help="show one snapshot (no ids from platform)")
    s.add_argument("snapshot_id", help="id from cart list")
    s.add_argument("--provider", help="platform (default: configured provider)")
    s.set_defaults(func=cmd_cart_show)
    s = cart_sub.add_parser(
        "restore",
        help="restore a snapshot to the platform (snapshot first, then write)",
    )
    s.add_argument("snapshot_id")
    s.add_argument("--provider", help="platform (default: configured provider)")
    s.add_argument("--yes", action="store_true", help="confirm you want to write the real cart")
    s.add_argument(
        "--no-verify",
        action="store_true",
        help="skip post-restore fingerprint check",
    )
    s.set_defaults(func=cmd_cart_restore)

    s = sub.add_parser("doctor", help="verify the setup end to end")
    s.add_argument("--offline", action="store_true", help="skip network checks")
    s.add_argument("--mcp", action="store_true", help="also check the live MCP tool list for drift")
    s.add_argument("--provider", help="check this provider instead of the configured one")
    s.set_defaults(func=cmd_doctor)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
