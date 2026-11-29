"""FastAPI application of the Orbit Core HTTP server (DEC-P01, arch. 10).

Routes are limited to the internal Core namespace ``/api/core/`` (arch. 10
§4). The health endpoint reports the application state plus the state of
every registered component (prompt 01-02 §5.7); past shutdown it answers
with the common error format of architecture 10 §9.
"""

from __future__ import annotations

import uuid
from typing import Protocol

from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

#: Canonical error code reported when the core cannot serve a request.
HEALTH_ERROR_CODE = "CAPABILITY_UNAVAILABLE"

#: Application states in which the health endpoint reports unavailability.
_UNAVAILABLE_STATES = frozenset({"stopped", "failed"})


class CoreSnapshotProvider(Protocol):
    """Anything able to expose the application state and its component states."""

    def current_state(self) -> str:
        """Return the current application state (``starting``, ``running``, ...)."""
        ...

    def component_states(self) -> dict[str, str]:
        """Return the state of every registered component, keyed by name."""
        ...


class ComponentHealth(BaseModel):
    """Health of a single registered Core component."""

    name: str
    state: str


class HealthReport(BaseModel):
    """Payload of ``GET /api/core/health`` when the core is available."""

    status: str
    components: list[ComponentHealth]


def _error_payload(message: str) -> dict[str, object]:
    """Build a common error body (architecture 10 §9, API-ERR-002)."""
    return {
        "error": {
            "code": HEALTH_ERROR_CODE,
            "message": message,
            "request_id": f"req_{uuid.uuid4().hex}",
            "details": {},
        }
    }


def create_core_http_app(snapshot: CoreSnapshotProvider) -> FastAPI:
    """Create the FastAPI application served by the Core.

    Args:
        snapshot: Provider of the application state and component states
            (the :class:`orbit.core.app.OrbitApp` bootstrap).

    Returns:
        The FastAPI application, with only ``/api/core/`` routes mounted.
    """
    application = FastAPI(
        title="Orbit Core",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    router = APIRouter(prefix="/api/core")

    @router.get("/health")
    async def health() -> JSONResponse:
        """Report the application state and every registered component state."""
        state = snapshot.current_state()
        if state in _UNAVAILABLE_STATES:
            message = f"Orbit core is not running (state: {state})."
            return JSONResponse(status_code=503, content=_error_payload(message))
        report = HealthReport(
            status=state,
            components=[
                ComponentHealth(name=name, state=component_state)
                for name, component_state in sorted(snapshot.component_states().items())
            ],
        )
        return JSONResponse(status_code=200, content=report.model_dump())

    application.include_router(router)
    return application
