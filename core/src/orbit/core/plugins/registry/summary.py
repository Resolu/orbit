"""``PluginSummary`` — the administration view of a registered plugin
(prompt 02-02 §5.4).

A synthetic, immutable snapshot returned by the query API of the
:class:`~orbit.core.plugins.registry.registry.PluginRegistry` and, from
prompt 02-06, by ``IPluginManager.list_plugins`` (arch. 03 §3). It carries
what the Core UI needs to list and triage plugins (id, name, version, state,
optional cause, execution mode, timestamps) — never the full manifest, which
lives with the plugin folder (prompt 02-02 §12).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from orbit.core.plugins.registry.states import PluginState

__all__ = ["PluginSummary"]


class PluginSummary(BaseModel):
    """Synthetic view of one registered plugin (arch. 03 §1, 11 §1).

    Attributes:
        plugin_id: Immutable plugin identifier (MANIFEST-002: unique in the
            registry).
        name: Display name of the plugin (``None`` when the manifest could
            not be read at all, e.g. a syntax-level ``InstalledInvalid``).
        version: Plugin version (SemVer 2.0.0 string, DEC-P10).
        state: Current persistent/transient/failure state (arch. 06 §1).
        cause: Human-readable cause of the last error, when the state carries
            one (``InstalledInvalid``, ``Failed``, or a startup-resolved
            residual state); ``None`` otherwise.
        execution_mode: Plugin runtime mode (``in-process`` or ``subprocess``,
            arch. 09).
        installed_at: ISO 8601 UTC timestamp of the registration (TIME-001).
        state_changed_at: ISO 8601 UTC timestamp of the last state change
            (LC-004, persistence half; the EventBus publication is done by
            prompt 02-04).
        folder_path: Plugin folder the pipeline transmitted at registration
            (informational; the registry never reads its contents).
    """

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    name: str | None
    version: str | None
    state: PluginState
    cause: str | None
    execution_mode: str
    installed_at: str | None
    state_changed_at: str | None
    folder_path: str | None
