"""HTTP layer of the Orbit Core: the single Core-owned server (GLOB-001).

Only Core routes are mounted here, under the ``/api/core/`` namespace
(architecture 10 §4). The ``/api/plugins/`` namespace is reserved for the
plugin route dispatch table (arch. 10 §2.3/§4) and is intentionally not
mounted in this phase.
"""

from __future__ import annotations

from orbit.core.http.app import (
    CoreSnapshotProvider,
    HealthReport,
    create_core_http_app,
)
from orbit.core.http.server import CoreHttpServer, OrbitHttpError

__all__ = [
    "CoreHttpServer",
    "CoreSnapshotProvider",
    "HealthReport",
    "OrbitHttpError",
    "create_core_http_app",
]
