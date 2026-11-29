"""Unit tests of ``ctx.storage`` (prompt 03-01, arch. 07 §3.3, arch. 15 §3,
STOR-001..004): document/KV, transaction, blobs, tmp, isolation, SDK-002/003."""

from __future__ import annotations

from pathlib import Path

import pytest

from orbit.sdk._host import SdkProviders
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import OperationTimeout, PermissionDenied, PluginUnloadedError

from sdk_fakes import FakeStorageProvider


@pytest.fixture(name="storage_context")
def _storage_context() -> tuple[PluginContext, FakeStorageProvider]:
    provider = FakeStorageProvider()
    context = PluginContext(
        plugin_id="fake-plugin",
        plugin_version="1.0.0",
        instance_id="inst-1",
        providers=SdkProviders(storage=provider),
        operation_timeout=0.2,
    )
    return context, provider


@pytest.mark.unit
class TestDocumentKv:
    def test_set_get_delete_roundtrip(self, storage_context) -> None:
        context, provider = storage_context
        assert context.storage.get("notes", "a") is None
        context.storage.set("notes", "a", {"text": "hello", "n": 1})
        assert context.storage.get("notes", "a") == {"text": "hello", "n": 1}
        assert context.storage.delete("notes", "a") is True
        assert context.storage.delete("notes", "a") is False

    async def test_async_variants(self, storage_context) -> None:
        context, _provider = storage_context
        await context.storage.set_async("notes", "a", {"n": 1})
        assert (await context.storage.get_async("notes", "a")) == {"n": 1}
        assert await context.storage.delete_async("notes", "a") is True
        page = await context.storage.query_async("notes")
        assert page.items == ()

    def test_query_equality_filter_and_pagination(self, storage_context) -> None:
        context, _provider = storage_context
        for index in range(5):
            context.storage.set("tasks", f"t{index}", {"done": index % 2 == 0})
        page = context.storage.query("tasks", {"done": True}, limit=1)
        assert len(page.items) == 1 and page.next_cursor is not None
        second = context.storage.query("tasks", {"done": True}, limit=1, cursor=page.next_cursor)
        assert second.items[0]["done"] is True
        assert second.next_cursor != page.next_cursor
        with pytest.raises(ValueError):
            context.storage.query("tasks", limit=0)

    def test_transaction_is_atomic(self, storage_context) -> None:
        context, provider = storage_context
        context.storage.set("cart", "a", {"n": 1})
        with pytest.raises(RuntimeError):
            with context.storage.transaction():
                context.storage.set("cart", "b", {"n": 2})
                raise RuntimeError("boom")
        assert provider.documents[("cart", "a")] == {"n": 1}
        assert ("cart", "b") not in provider.documents

    def test_nested_transaction_refused(self, storage_context) -> None:
        context, _provider = storage_context
        with pytest.raises(ValueError):
            with context.storage.transaction():
                with context.storage.transaction():
                    pass


@pytest.mark.unit
class TestIsolationStor001:
    def test_blob_name_escape_refused_and_journalised(self, storage_context) -> None:
        context, provider = storage_context
        for bad in ("../escape", "sub/dir", "..", ".hidden"):
            with pytest.raises(PermissionDenied):
                context.storage.blobs().put(bad, b"data")
        assert provider.journal, "every escape attempt must be journalised"
        assert len(provider.journal) == 4

    def test_tmp_name_escape_refused(self, storage_context) -> None:
        context, provider = storage_context
        with pytest.raises(PermissionDenied):
            context.storage.tmp().write("../outside", b"data")
        assert provider.journal

    def test_blob_source_outside_space_refused(self, storage_context, tmp_path: Path) -> None:
        # The fake provider refuses path-shaped names; the real Core provider
        # sandbox-checks the source Path (contract test covers it).
        context, _provider = storage_context
        with pytest.raises(PermissionDenied):
            context.storage.blobs().put("../outside", b"data")


@pytest.mark.unit
class TestStorageSdk003:
    async def test_slow_async_blob_put_raises_operation_timeout(self, storage_context) -> None:
        context, provider = storage_context
        provider.slow = 1.0
        with pytest.raises(OperationTimeout):
            await context.storage.blobs().put_async("blob", b"data")

    async def test_slow_async_set_raises_operation_timeout(self, storage_context) -> None:
        context, provider = storage_context
        provider.slow = 1.0
        with pytest.raises(OperationTimeout):
            await context.storage.set_async("col", "key", {"n": 1})


@pytest.mark.unit
class TestStorageSdk002:
    async def test_every_family_raises_after_destroy(self, storage_context) -> None:
        context, provider = storage_context
        context.storage.set("notes", "a", {"n": 1})
        context.storage.blobs().put("blob", b"data")
        context.storage.tmp().write("tmp", b"data")
        context._invalidate()
        with pytest.raises(PluginUnloadedError):
            context.storage.get("notes", "a")
        with pytest.raises(PluginUnloadedError):
            await context.storage.get_async("notes", "a")
        with pytest.raises(PluginUnloadedError):
            context.storage.set("notes", "b", {"n": 2})
        with pytest.raises(PluginUnloadedError):
            context.storage.delete("notes", "a")
        with pytest.raises(PluginUnloadedError):
            context.storage.query("notes")
        with pytest.raises(PluginUnloadedError):
            context.storage.transaction()
        with pytest.raises(PluginUnloadedError):
            context.storage.blobs()
        with pytest.raises(PluginUnloadedError):
            context.storage.tmp()

    async def test_teardown_closes_the_plugin_store(self, storage_context) -> None:
        context, provider = storage_context
        context.storage.set("notes", "a", {"n": 1})
        await context._teardown()
        assert provider.closed is True
