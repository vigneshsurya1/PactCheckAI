from dataclasses import replace
from decimal import Decimal
import sqlite3

import pytest

from pactcheck import ui
from pactcheck.demo import load_demo
from pactcheck.storage import DemoStore, StorageError, demo_snapshot, validated_edits


def test_snapshot_roundtrip_updates_and_deletes_without_evidence_text(tmp_path):
    path = tmp_path / "demos.sqlite3"
    original = load_demo("case", "shopping")
    charge, = original.charges
    updated = replace(original, charges=(charge.model_copy(update={"amount": Decimal(0)}),))
    demo_store = DemoStore(path)
    demo_store.save(demo_snapshot("shopping", original, original))
    demo_store.save(demo_snapshot("shopping", original, updated))

    saved, = DemoStore(path).list_cases()
    assert saved.case_id == "case"
    assert validated_edits(saved, load_demo("case", saved.scenario)) == {charge.item_id: {"amount": "0"}}
    with sqlite3.connect(path) as connection:
        persisted, = connection.execute("SELECT snapshot FROM demo_cases").fetchone()
    assert "Free delivery" not in persisted
    assert "Delivery fee" not in persisted
    assert "evidence" not in persisted
    assert demo_store.delete("case")
    assert not demo_store.delete("case")
    assert not DemoStore(path).list_cases()


def test_storage_rejects_live_cases_and_free_text_edits():
    original = load_demo("case", "shopping")
    with pytest.raises(StorageError, match="synthetic"):
        demo_snapshot("shopping", replace(original, mode="ai"), original)
    promise, = original.commitments
    edited = replace(original, commitments=(promise.model_copy(update={"description": "private text"}),))
    with pytest.raises(StorageError, match="Free-text"):
        demo_snapshot("shopping", original, edited)


def test_storage_requires_explicit_loopback_and_opt_in(monkeypatch, tmp_path):
    path = tmp_path / "local.sqlite3"
    monkeypatch.setattr(ui, "LOCAL_DB", path)
    monkeypatch.delenv("PACTCHECK_LOCAL_STORAGE", raising=False)
    monkeypatch.setattr(ui.st, "get_option", lambda name: "127.0.0.1")
    assert ui._local_store() is None
    monkeypatch.setenv("PACTCHECK_LOCAL_STORAGE", "1")
    monkeypatch.setattr(ui.st, "get_option", lambda name: "0.0.0.0")
    assert ui._local_store() is None
    assert not path.exists()
    monkeypatch.setattr(ui.st, "get_option", lambda name: "::1")
    assert ui._local_store().path == path
