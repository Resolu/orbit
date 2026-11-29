"""Unit tests for the internal document/KV store (prompt 01-06 §8).

Scenarios: nominal get/set/delete, collection isolation, overwrite semantics,
query with simple filter / limit / cursor pagination, atomic transactions
(rollback on mid-transaction failure) and validation of collection names.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest

from orbit.core.storage.kv import DocumentStore, KvTransactionError


@pytest.fixture
def store(tmp_path: Any) -> DocumentStore:
    # isolation_level=None mirrors the CoreDatabase connection (explicit
    # transaction control, prompt 01-06).
    conn = sqlite3.connect(tmp_path / "kv-test.db", isolation_level=None)
    try:
        DocumentStore.create_schema(conn)
        yield DocumentStore(conn)
    finally:
        conn.close()


class TestNominalOperations:
    def test_set_then_get_round_trips_the_document(self, store: DocumentStore) -> None:
        store.set("tasks", "t1", {"title": "Write report", "done": False})
        doc = store.get("tasks", "t1")
        assert doc == {"title": "Write report", "done": False}

    def test_get_missing_key_returns_none(self, store: DocumentStore) -> None:
        assert store.get("tasks", "missing") is None

    def test_set_overwrites_the_previous_document(self, store: DocumentStore) -> None:
        store.set("tasks", "t1", {"version": 1})
        store.set("tasks", "t1", {"version": 2})
        assert store.get("tasks", "t1") == {"version": 2}

    def test_delete_existing_key_returns_true_and_removes(self, store: DocumentStore) -> None:
        store.set("tasks", "t1", {"a": 1})
        assert store.delete("tasks", "t1") is True
        assert store.get("tasks", "t1") is None

    def test_delete_missing_key_returns_false(self, store: DocumentStore) -> None:
        assert store.delete("tasks", "missing") is False

    def test_collections_are_isolated(self, store: DocumentStore) -> None:
        store.set("a", "k", {"ns": "a"})
        store.set("b", "k", {"ns": "b"})
        assert store.get("a", "k") == {"ns": "a"}
        assert store.get("b", "k") == {"ns": "b"}
        assert [entry.key for entry in store.query("a").items] == ["k"]

    def test_updated_at_is_iso8601_utc(self, store: DocumentStore) -> None:
        store.set("tasks", "t1", {"a": 1})
        entry = store.get_entry("tasks", "t1")
        assert entry is not None
        assert entry.updated_at.endswith("+00:00")
        assert "T" in entry.updated_at


class TestValidation:
    def test_empty_collection_name_is_refused(self, store: DocumentStore) -> None:
        with pytest.raises(ValueError, match="collection"):
            store.get("", "k")

    def test_empty_key_is_refused(self, store: DocumentStore) -> None:
        with pytest.raises(ValueError, match="key"):
            store.set("tasks", "", {"a": 1})

    def test_non_object_document_is_refused(self, store: DocumentStore) -> None:
        with pytest.raises(ValueError, match="object"):
            store.set("tasks", "k", [1, 2, 3])  # type: ignore[arg-type]


class TestQuery:
    def test_query_returns_all_documents_of_a_collection(self, store: DocumentStore) -> None:
        for index in range(5):
            store.set("tasks", f"k{index}", {"index": index})
        page = store.query("tasks")
        assert [entry.key for entry in page.items] == ["k0", "k1", "k2", "k3", "k4"]
        assert page.next_cursor is None

    def test_query_filter_matches_top_level_fields(self, store: DocumentStore) -> None:
        store.set("tasks", "a", {"done": False, "n": 1})
        store.set("tasks", "b", {"done": True, "n": 2})
        store.set("tasks", "c", {"done": True, "n": 3})
        page = store.query("tasks", filter={"done": True})
        assert [entry.key for entry in page.items] == ["b", "c"]

    def test_query_limit_and_cursor_pagination(self, store: DocumentStore) -> None:
        for index in range(7):
            store.set("tasks", f"k{index:02d}", {"index": index})
        first = store.query("tasks", limit=3)
        assert [entry.key for entry in first.items] == ["k00", "k01", "k02"]
        assert first.next_cursor is not None
        second = store.query("tasks", limit=3, cursor=first.next_cursor)
        assert [entry.key for entry in second.items] == ["k03", "k04", "k05"]
        third = store.query("tasks", limit=3, cursor=second.next_cursor)
        assert [entry.key for entry in third.items] == ["k06"]
        assert third.next_cursor is None

    def test_query_invalid_cursor_is_refused(self, store: DocumentStore) -> None:
        with pytest.raises(ValueError, match="cursor"):
            store.query("tasks", cursor="@@not-a-cursor@@")

    def test_query_unknown_collection_returns_empty_page(self, store: DocumentStore) -> None:
        page = store.query("nope")
        assert page.items == []
        assert page.next_cursor is None


class TestTransactions:
    def test_transaction_commits_on_success(self, store: DocumentStore) -> None:
        with store.transaction():
            store.set("tasks", "t1", {"ok": True})
        assert store.get("tasks", "t1") == {"ok": True}

    def test_transaction_rolls_back_on_mid_transaction_failure(self, store: DocumentStore) -> None:
        store.set("tasks", "t1", {"version": 1})
        with pytest.raises(RuntimeError, match="boom"), store.transaction():
            store.set("tasks", "t1", {"version": 2})
            store.set("tasks", "t2", {"new": True})
            msg = "boom"
            raise RuntimeError(msg)
        assert store.get("tasks", "t1") == {"version": 1}
        assert store.get("tasks", "t2") is None

    def test_transaction_rolls_back_on_error_inside_operations(self, store: DocumentStore) -> None:
        with pytest.raises(ValueError, match="object"), store.transaction():
            store.set("tasks", "t1", {"ok": True})
            store.set("tasks", "t2", ["not", "an", "object"])  # type: ignore[arg-type]
        # t1 was written before the failure: the whole transaction is rolled back.
        assert store.get("tasks", "t1") is None

    def test_nested_transaction_is_refused(self, store: DocumentStore) -> None:
        def open_nested_transaction() -> None:
            with store.transaction():
                pass  # pragma: no cover - never reached

        with store.transaction(), pytest.raises(KvTransactionError, match="ested"):
            open_nested_transaction()

    def test_transactionless_writes_are_immediately_visible(self, store: DocumentStore) -> None:
        store.set("tasks", "t1", {"a": 1})
        assert store.count("tasks") == 1
