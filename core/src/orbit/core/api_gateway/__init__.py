"""ApiGateway — the Core-owned HTTP exposition of the plugin routes
(prompt 07-01, arch. 03 §1 ``IApiGateway``, arch. 10).

The package keeps the framework isolation of DEC-P01: only
:mod:`orbit.core.api_gateway.routes` knows FastAPI — the gateway itself
(:mod:`orbit.core.api_gateway.gateway`) and its dispatch models
(:mod:`orbit.core.api_gateway.models`) speak the Orbit types of the SDK
contract, so a future framework change stays confined to the boundary.
"""

from __future__ import annotations

from orbit.core.api_gateway.gateway import RETRY_AFTER_SECONDS, ApiGateway, ApiOutcome
from orbit.core.api_gateway.models import ApiRoute, ApiSurface

__all__ = [
    "RETRY_AFTER_SECONDS",
    "ApiGateway",
    "ApiOutcome",
    "ApiRoute",
    "ApiSurface",
]
