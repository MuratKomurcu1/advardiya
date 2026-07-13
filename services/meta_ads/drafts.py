"""Persistent local drafts for advertising plans."""

from __future__ import annotations

import json
import os
import threading
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.constants import DATA_DIR


class DraftNotFoundError(KeyError):
    pass


class MetaAdsDraftStore:
    """Small atomic JSON store scoped by the authenticated owner."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or Path(DATA_DIR) / "meta-ads-drafts.json")
        self._lock = threading.RLock()

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "drafts": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"version": 1, "drafts": []}
        if not isinstance(data, dict) or not isinstance(data.get("drafts"), list):
            return {"version": 1, "drafts": []}
        return data

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(f"{self.path.suffix}.{uuid.uuid4().hex}.tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    def list(self, owner: str, kind: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            rows = [
                deepcopy(item)
                for item in self._read()["drafts"]
                if item.get("owner") == owner and (kind is None or item.get("kind") == kind)
            ]
        return sorted(rows, key=lambda item: item.get("updated_at", ""), reverse=True)

    def save(
        self,
        owner: str,
        kind: str,
        payload: dict[str, Any],
        draft_id: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            data = self._read()
            current = None
            if draft_id:
                current = next(
                    (
                        item
                        for item in data["drafts"]
                        if item.get("id") == draft_id and item.get("owner") == owner
                    ),
                    None,
                )
                if current is None:
                    raise DraftNotFoundError(draft_id)
                if current.get("kind") != kind:
                    raise ValueError("draft kind cannot be changed")
            if current is None:
                current = {
                    "id": uuid.uuid4().hex,
                    "owner": owner,
                    "kind": kind,
                    "created_at": now,
                }
                data["drafts"].append(current)
            current.update({"payload": deepcopy(payload), "updated_at": now, "state": "draft"})
            self._write(data)
            return deepcopy(current)

    def delete(self, owner: str, draft_id: str) -> None:
        with self._lock:
            data = self._read()
            before = len(data["drafts"])
            data["drafts"] = [
                item
                for item in data["drafts"]
                if not (item.get("id") == draft_id and item.get("owner") == owner)
            ]
            if len(data["drafts"]) == before:
                raise DraftNotFoundError(draft_id)
            self._write(data)

    def mark_transferred(self, owner: str, draft_id: str, result: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            data = self._read()
            current = next(
                (
                    item
                    for item in data["drafts"]
                    if item.get("id") == draft_id and item.get("owner") == owner
                ),
                None,
            )
            if current is None:
                raise DraftNotFoundError(draft_id)
            now = datetime.now(timezone.utc).isoformat()
            current.update({"state": "transferred", "transferred_at": now, "meta_result": deepcopy(result)})
            self._write(data)
            return deepcopy(current)


_store: MetaAdsDraftStore | None = None


def get_meta_ads_draft_store() -> MetaAdsDraftStore:
    global _store
    if _store is None:
        _store = MetaAdsDraftStore()
    return _store
