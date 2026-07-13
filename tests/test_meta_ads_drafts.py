import json

import pytest

from services.meta_ads.drafts import DraftNotFoundError, MetaAdsDraftStore


def test_drafts_persist_across_store_instances(tmp_path):
    path = tmp_path / "drafts.json"
    first = MetaAdsDraftStore(path)
    saved = first.save(
        "murat",
        "campaign",
        {"name": "Temmuz", "objective": "OUTCOME_SALES"},
    )

    second = MetaAdsDraftStore(path)
    rows = second.list("murat", "campaign")

    assert rows[0]["id"] == saved["id"]
    assert rows[0]["payload"]["name"] == "Temmuz"
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 1


def test_drafts_are_owner_scoped(tmp_path):
    store = MetaAdsDraftStore(tmp_path / "drafts.json")
    store.save("murat", "audience", {"name": "TR"})
    store.save("other", "audience", {"name": "DE"})

    assert [row["payload"]["name"] for row in store.list("murat")] == ["TR"]
    assert [row["payload"]["name"] for row in store.list("other")] == ["DE"]


def test_update_and_delete_require_matching_owner(tmp_path):
    store = MetaAdsDraftStore(tmp_path / "drafts.json")
    saved = store.save("murat", "campaign", {"name": "First"})
    updated = store.save("murat", "campaign", {"name": "Second"}, saved["id"])

    assert updated["payload"]["name"] == "Second"
    with pytest.raises(DraftNotFoundError):
        store.delete("other", saved["id"])

    store.delete("murat", saved["id"])
    assert store.list("murat") == []


def test_kind_cannot_change_on_update(tmp_path):
    store = MetaAdsDraftStore(tmp_path / "drafts.json")
    saved = store.save("murat", "campaign", {"name": "Campaign"})

    with pytest.raises(ValueError, match="kind"):
        store.save("murat", "audience", {"name": "Audience"}, saved["id"])


def test_mark_transferred_keeps_meta_result(tmp_path):
    store = MetaAdsDraftStore(tmp_path / "drafts.json")
    saved = store.save("murat", "campaign", {"name": "Campaign"})

    transferred = store.mark_transferred("murat", saved["id"], {"id": "123456"})

    assert transferred["state"] == "transferred"
    assert transferred["meta_result"] == {"id": "123456"}
    assert transferred["transferred_at"]
