"""Core admin API package (prompt 04-04, arch. 10 §4/§8/§9/§10bis).

The administration surface of the Core consumed by the Core UI (and the
CLI): ``/api/core/*`` routes backed by the ``PluginManager`` facade, the
common error format, the ``request_id`` correlation and the single
administration WebSocket ``/api/core/events`` (DEC-T05, UI-OQ-05 option a).

Scope guard (arch. 10 §4): this package never exposes plugin routes — the
``/api/plugins/…`` namespace and the plugin ApiGateway arrive in phase 07.
"""

from __future__ import annotations

from orbit.core.api.auth import LoopbackTokenStore
from orbit.core.api.service import CoreAdminApi

__all__ = ["CoreAdminApi", "LoopbackTokenStore"]
