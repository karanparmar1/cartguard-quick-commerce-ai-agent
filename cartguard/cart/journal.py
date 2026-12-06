"""Persist cart snapshots locally before any write (crash-safe restore)."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..config import PROJECT_ROOT
from .models import CartLine, CartSnapshot, CartWriteError

JOURNAL_DIRNAME = ".cartguard/journal"


def default_journal_dir() -> Path:
    return PROJECT_ROOT / JOURNAL_DIRNAME


@dataclass(frozen=True)
class SnapshotRecord:
    id: str
    provider: str
    created_at: str  # ISO-8601 UTC
    source_tool: str
    snapshot: CartSnapshot

    def to_json(self) -> dict[str, Any]:
        snap = self.snapshot
        return {
            "id": self.id,
            "provider": self.provider,
            "created_at": self.created_at,
            "source_tool": self.source_tool,
            "address_id": snap.address_id,
            "lines": [asdict(ln) for ln in snap.lines],
            "restore_args": snap.restore_args,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> SnapshotRecord:
        lines = tuple(
            CartLine(
                product_id=str(ln["product_id"]),
                secondary_id=str(ln["secondary_id"]),
                quantity=int(ln["quantity"]),
                label=str(ln.get("label") or ""),
            )
            for ln in data.get("lines") or []
        )
        snap = CartSnapshot(
            provider=str(data["provider"]),
            lines=lines,
            restore_args=dict(data.get("restore_args") or {}),
            address_id=str(data.get("address_id") or ""),
        )
        return cls(
            id=str(data["id"]),
            provider=str(data["provider"]),
            created_at=str(data["created_at"]),
            source_tool=str(data.get("source_tool") or "get_cart"),
            snapshot=snap,
        )


class Journal:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or default_journal_dir()

    def save(
        self,
        snapshot: CartSnapshot,
        *,
        source_tool: str,
        snapshot_id: str | None = None,
    ) -> SnapshotRecord:
        self.root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        sid = snapshot_id or f"{stamp}-{uuid.uuid4().hex[:8]}"
        record = SnapshotRecord(
            id=sid,
            provider=snapshot.provider,
            created_at=datetime.now(UTC).isoformat(),
            source_tool=source_tool,
            snapshot=snapshot,
        )
        path = self._path(record.provider, record.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record.to_json(), indent=2), encoding="utf-8")
        return record

    def load(self, provider: str, snapshot_id: str) -> SnapshotRecord:
        path = self._path(provider, snapshot_id)
        if not path.is_file():
            raise CartWriteError(f"snapshot not found: {snapshot_id}")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CartWriteError(f"snapshot file is corrupted: {snapshot_id}") from exc
        record = SnapshotRecord.from_json(data)
        if record.provider != provider:
            raise CartWriteError("snapshot provider does not match")
        return record

    def list_ids(self, provider: str | None = None) -> list[tuple[str, str, str]]:
        """Return (provider, id, created_at) newest first."""
        if not self.root.is_dir():
            return []
        rows: list[tuple[str, str, str]] = []
        for prov_dir in sorted(self.root.iterdir()):
            if not prov_dir.is_dir():
                continue
            prov = prov_dir.name
            if provider and prov != provider:
                continue
            for file in prov_dir.glob("*.json"):
                try:
                    data = json.loads(file.read_text(encoding="utf-8"))
                    rows.append((prov, data["id"], data.get("created_at", "")))
                except (json.JSONDecodeError, KeyError):
                    continue
        rows.sort(key=lambda r: r[2], reverse=True)
        return rows

    def _path(self, provider: str, snapshot_id: str) -> Path:
        safe = snapshot_id.replace("/", "_").replace("..", "_")
        return self.root / provider / f"{safe}.json"
