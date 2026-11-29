"""SDK host layer (prompt 03-01): the Core-side wiring of ``orbit.sdk``.

The dependency direction is one-way by construction (ARCH-002): this package
imports ``orbit.sdk`` (contracts) and the Core components; the SDK never
imports anything from here.
"""

from orbit.core.sdkhost.factory import SdkContextFactory
from orbit.core.sdkhost.providers import (
    SdkConfigProvider,
    SdkEventProvider,
    SdkLifecycleProvider,
    SdkLoggerProvider,
    SdkResourceProvider,
    SdkStorageProvider,
    SdkUiProvider,
)

__all__ = [
    "SdkConfigProvider",
    "SdkContextFactory",
    "SdkEventProvider",
    "SdkLifecycleProvider",
    "SdkLoggerProvider",
    "SdkResourceProvider",
    "SdkStorageProvider",
    "SdkUiProvider",
]
