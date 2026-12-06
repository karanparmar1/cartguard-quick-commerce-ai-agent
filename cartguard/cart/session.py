"""Snapshot, validated write, and restore with a journal entry before every mutation."""

from __future__ import annotations

from dataclasses import dataclass

from ..config import Settings
from ..providers import get_provider
from .diff import format_snapshot_summary
from .gateway import CartGateway
from .journal import Journal, SnapshotRecord
from .models import CartWriteError
from .parse import parse_cart_response
from .validate import validate_update_cart_args


@dataclass
class RestoreResult:
    journal_before_write: SnapshotRecord
    restored: SnapshotRecord
    verified: bool


class CartSession:
    """Use via ``async with CartSession(settings) as session:``."""

    def __init__(
        self,
        settings: Settings,
        *,
        journal: Journal | None = None,
        gateway: CartGateway | None = None,
    ) -> None:
        self.settings = settings
        self.spec = get_provider(settings.provider)
        self.journal = journal or Journal()
        self._gateway = gateway
        self._owned_gateway: CartGateway | None = None

    async def __aenter__(self) -> CartSession:
        if self._gateway is None:
            self._owned_gateway = CartGateway(self.settings, self.spec)
            await self._owned_gateway.__aenter__()
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._owned_gateway is not None:
            await self._owned_gateway.__aexit__(*exc)

    @property
    def gateway(self) -> CartGateway:
        g = self._gateway or self._owned_gateway
        if g is None:
            raise CartWriteError("cart session is not open")
        return g

    async def snapshot(self) -> SnapshotRecord:
        raw = await self.gateway.read_cart()
        tool = "get_cart" if self.spec.id == "swiggy_instamart" else "view_cart"
        snap = parse_cart_response(self.spec.id, raw)
        return self.journal.save(snap, source_tool=tool)

    async def restore(
        self,
        record: SnapshotRecord,
        *,
        verify: bool = True,
    ) -> RestoreResult:
        if record.provider != self.spec.id:
            raise CartWriteError("snapshot is for a different provider")
        before = await self.snapshot()
        clean = validate_update_cart_args(self.spec.id, record.snapshot.restore_args)
        await self.gateway.write_cart(clean)
        after_raw = await self.gateway.read_cart()
        after = parse_cart_response(self.spec.id, after_raw)
        verified = after.fingerprint() == record.snapshot.fingerprint()
        if verify and not verified:
            raise CartWriteError(
                "restore finished but the cart does not match the snapshot; "
                f"try again with journal id {before.id}"
            )
        restored = self.journal.save(after, source_tool="restore")
        return RestoreResult(before, restored, verified)

    @staticmethod
    def describe(record: SnapshotRecord) -> str:
        return format_snapshot_summary(record.snapshot)
