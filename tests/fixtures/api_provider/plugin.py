"""Test fixture plugin of the 07-03 E2E suite.

Registers one API surface ``report@1`` with two routes through the standard
SDK door (``ctx.api.register`` during Initialize): a plain read route and a
route whose handler raises on purpose, so the API-domain error aggregation
(CUI-903) can be exercised against the real Core.
"""

from __future__ import annotations

from orbit.sdk import ApiRequest, OrbitPlugin, PluginContext


class ApiProviderPlugin(OrbitPlugin):
    async def on_initialize(self, ctx: PluginContext) -> None:
        ctx.api.register(
            "GET",
            "/items",
            self.list_items,
            name="report",
            version="1.0.0",
            summary="List the report items.",
            response_schema={"type": "object"},
        )
        ctx.api.register(
            "POST",
            "/boom",
            self.boom,
            name="report",
            version="1.0.0",
            summary="Fails on purpose (contained handler error).",
            request_schema={"type": "object"},
        )

    def list_items(self, request: ApiRequest) -> dict[str, object]:
        return {"items": ["a", "b"], "request_id": request.request_id}

    def boom(self, request: ApiRequest) -> dict[str, object]:
        raise RuntimeError(f"fixture boom for {request.path}")


def create_plugin() -> OrbitPlugin:
    return ApiProviderPlugin()
