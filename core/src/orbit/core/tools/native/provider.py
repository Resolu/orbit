"""Registration of the native tools of the virtual provider ``core``
(prompt 06-02, arch. 14 §6, arch. 01 §2.2, DEC-P12).

The ``core`` provider is a **virtual** provider: it is not a plugin — no
manifest, no loader, no lifecycle window — but its tools are registered
through **exactly the same path** as a plugin's:

- the same :meth:`~orbit.core.tools.manager.ToolManager.register_tool`
  (PERM-004 identity stamping, TOOL-001 schema refusal, atomic
  capability + metadata registration);
- the same :class:`~orbit.core.permissions.capabilities.CapabilityRegistry`
  (``kind: tool``) and :class:`~orbit.core.tools.registry.ToolRegistry`;
- and therefore the same CORE-006 invocation chain — the handler map of
  :class:`~orbit.core.sdkhost.capabilities.SdkCapabilitiesProvider` keys
  native handlers by their canonical reference, so the pipeline resolves
  them with the generic ``handler_for`` mechanism. **No
  ``if provider == "core"`` branch exists anywhere in the chain** (the
  neutrality guard of the test suite).

Timing (the bootstrap order the tests prove): the registration runs
**after** the registries started. ``ToolRegistry.start`` and
``CapabilityRegistry.start`` reconcile their tables to the empty active
set (arch. 06 §1.2 — nothing is active before the providers), so a
registration performed earlier would be wiped; the bootstrap of
:meth:`orbit.core.app.OrbitApp.start` therefore calls this function once
the service registry is up, before the ``running`` transition.

The MANIFEST-001 reconciliation never sees the ``core`` provider — it
compares the *manifests* of plugin activations and ``core`` has none,
without any branch in the chain: the ``core`` is simply never activated
by the LifecycleManager.

Not disableable: the ``core`` is not a plugin, so no plugin lifecycle
transition (deactivate, uninstall, purge) can address it — the plugin
administration answers "unknown plugin" (the tests pin this behaviour).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from orbit.core.tools.manager import ToolManager
from orbit.core.tools.native.catalog import (
    CORE_PROVIDER_ID,
    build_native_catalog,
    build_native_sandbox,
)
from orbit.core.version import ORBIT_CORE_VERSION

__all__ = ["CORE_PROVIDER_ID", "register_native_tools"]

logger = logging.getLogger("orbit.core.tools.native.provider")


def register_native_tools(
    tool_manager: ToolManager,
    *,
    data_root: Path,
    allowed_extra_dirs: Sequence[str] = (),
) -> list[str]:
    """Register every native tool of the virtual provider ``core``.

    Runs once at Core startup, **after** the tool/capability registries
    started (see the module docstring for the bootstrap order). The tools
    go through :meth:`ToolManager.register_tool` exactly like a plugin's —
    the provider identity ``core`` is stamped by the manager (PERM-004),
    the references take the canonical form ``tool:core:<name>@1`` and the
    handlers are resolved by the invocation pipeline's generic mechanism.

    Args:
        tool_manager: The started :class:`~orbit.core.tools.manager.ToolManager`.
        data_root: The Orbit ``data/`` directory — the file sandbox root
            (DEC-V17).
        allowed_extra_dirs: Explicitly allowed extra sandbox roots
            (``[tools] allowed_extra_dirs``, already validated absolute).

    Returns:
        The canonical references of the registered tools.

    Raises:
        CapabilityExposeError: A native definition is malformed or a
            registration collided (a Core bug — the startup treats it as
            a blocking failure).
    """
    sandbox = build_native_sandbox(
        data_root=data_root,
        allowed_extra_dirs=tuple(allowed_extra_dirs),
    )
    catalog = build_native_catalog(sandbox)
    refs: list[str] = []
    for tool in catalog:
        ref = tool_manager.register_tool(
            plugin_id=CORE_PROVIDER_ID,
            plugin_version=ORBIT_CORE_VERSION,
            definition=tool.definition,
            handler=tool.handler,
        )
        refs.append(ref)
    logger.info(
        "Native tools of the virtual provider %r registered: %d tool(s) [%s]",
        CORE_PROVIDER_ID,
        len(refs),
        ", ".join(refs),
    )
    return refs
