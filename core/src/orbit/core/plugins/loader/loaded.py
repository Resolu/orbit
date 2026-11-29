"""``LoadedPlugin`` and the shared load-failure models (prompt 02-03 §5.6).

:class:`LoadedPlugin` is the result of a successful ``PluginLoader.load``:
the plugin instance, the validated :class:`~orbit.core.manifest.model.
PluginManifest`, the identity, the load state and the reference to the
source folder. The instance lives **without any SDK context** until phase
03 (prompt 02-03 §12): the structure deliberately carries no PluginContext
and exposes no Core surface to the plugin (ARCH-002).

:class:`LoadFailureCause` is the structured cause carried by every loader
failure (never a raw exception crossing the loader boundary): validation,
controlled-import failure, absent factory, factory/constructor exception,
unsupported execution mode, double instantiation.
"""

from __future__ import annotations

import threading
import weakref
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from orbit.core.manifest.model import PluginManifest

__all__ = [
    "ImportSideEffect",
    "LoadFailureCause",
    "LoadFailureKind",
    "LoadedPlugin",
    "LoadedState",
    "ThreadInventory",
]


def utc_now_iso() -> str:
    """ISO 8601 UTC timestamp (TIME-001)."""
    return datetime.now(UTC).isoformat()


class LoadFailureKind(StrEnum):
    """Kinds of structured loader failure causes."""

    #: Manifest validation failed (prompt 02-01 controls) — no import ran.
    VALIDATION = "validation"
    #: Entry-module import failed (syntax error, missing module, ...).
    IMPORT = "import"
    #: The declared factory symbol is absent from the imported module.
    FACTORY_ABSENT = "factory-absent"
    #: The factory (or the plugin constructor) raised.
    FACTORY_ERROR = "factory-error"
    #: Execution mode not supported at this phase (subprocess → prompt 03-05).
    UNSUPPORTED_MODE = "unsupported-mode"
    #: The plugin is already loaded with a living instance (PLUGIN-CLS-001).
    ALREADY_LOADED = "already-loaded"
    #: The manifest requests an incompatible major of orbit.ui.
    UI_COMPATIBILITY = "ui-compatibility"


class LoadFailureCause(BaseModel):
    """Structured, persistable cause of a loader failure.

    Attributes:
        kind: Failure kind (see :class:`LoadFailureKind`).
        message: Human-readable, English message (I18N-001).
        exception_type: ``type(exc).__name__`` for import/factory failures.
        details: Schematised extra data (e.g. the full validation issues).
        detected_at: ISO 8601 UTC timestamp of the detection (TIME-001).
    """

    model_config = ConfigDict(frozen=True)

    kind: LoadFailureKind
    message: str
    exception_type: str | None = None
    details: dict[str, Any] = {}
    detected_at: str = ""

    @classmethod
    def create(
        cls,
        kind: LoadFailureKind | str,
        message: str,
        *,
        exception_type: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> LoadFailureCause:
        """Build a cause timestamped now (UTC)."""
        return cls(
            kind=LoadFailureKind(kind),
            message=message,
            exception_type=exception_type,
            details=details or {},
            detected_at=utc_now_iso(),
        )


class LoadedState(StrEnum):
    """Load state of a plugin instance tracked by the PluginLoader."""

    #: Imported and instantiated; the living instance forbids a second
    #: ``load()`` (PLUGIN-CLS-001).
    LOADED = "loaded"
    #: ``unload`` removed every module with no residual reference detected.
    UNLOADED = "unloaded"
    #: ``unload`` removed the ``sys.modules`` entries but residual references
    #: remain (threads, untracked plugin modules) — arch. 06 §3.2 marker.
    PARTIALLY_UNLOADED = "partially-unloaded"


class ImportSideEffect(BaseModel):
    """One side effect observed during the import of a plugin module
    (PLUGIN-CLS-005, rule SHOULD: diagnostic only — the import continues).

    Attributes:
        kind: ``"thread"`` for a thread started at import, ``"subprocess"``
            for a subprocess spawned at import.
        detail: Readable detail (thread name, subprocess command).
        detected_at: ISO 8601 UTC timestamp (TIME-001).
    """

    model_config = ConfigDict(frozen=True)

    kind: str
    detail: str
    detected_at: str = ""


@dataclass
class ThreadInventory:
    """Weak inventory of the threads started during a controlled import.

    Weak references are used deliberately: the loader must never keep a
    plugin thread alive by holding a strong reference (that would turn every
    detected thread into a residual one at unload). Shared with
    :mod:`orbit.core.plugins.loader.import` (the instrumentation fills it
    during the import window) and read by the loader at unload for the
    partial-unload detection of arch. 06 §3.2.
    """

    refs: list[weakref.ReferenceType[threading.Thread]] = field(default_factory=list)

    def record(self, thread: threading.Thread) -> None:
        """Record one thread weakly (no-op for non-weakref-able objects)."""
        try:
            self.refs.append(weakref.ref(thread))
        except TypeError:  # pragma: no cover - defensive: Thread is weakref-able
            return

    def alive(self) -> list[threading.Thread]:
        """Threads of the inventory still alive at call time."""
        alive: list[threading.Thread] = []
        for reference in list(self.refs):
            thread = reference()
            if thread is None:
                self.refs.remove(reference)
            elif thread.is_alive():
                alive.append(thread)
        return alive


@dataclass(frozen=True)
class LoadedPlugin:
    """Result of a successful load: instance + validated manifest + identity.

    The plugin instance has no SDK context yet (phase 03, prompt 03-01) —
    the structure only carries what the loader itself knows, so wiring a
    PluginContext later does not require any change here.

    Attributes:
        instance: The object returned by the plugin factory (exactly one
            call, PLUGIN-CLS-001).
        manifest: The validated manifest used for the load.
        folder: Source folder of the plugin (référence au dossier source).
        namespace_root: Synthetic root of the plugin's isolated import
            namespace in ``sys.modules``.
        side_effects: Side effects observed at import (PLUGIN-CLS-005
            diagnostics, SHOULD — never a refusal).
        namespace_modules: Modules imported under the isolated namespace
            (unload bookkeeping).
        foreign_modules: Modules imported under their real name whose origin
            is inside the plugin folder (unload bookkeeping).
        threads: Weak inventory of the threads started at import (partial-
            unload detection, arch. 06 §3.2).
        state: Load state (see :class:`LoadedState`).
        loaded_at: ISO 8601 UTC timestamp of the load (TIME-001).
    """

    instance: Any
    manifest: PluginManifest
    folder: Path
    namespace_root: str
    side_effects: tuple[ImportSideEffect, ...] = field(default=())
    namespace_modules: tuple[str, ...] = field(default=())
    foreign_modules: tuple[str, ...] = field(default=())
    threads: ThreadInventory = field(default_factory=ThreadInventory)
    state: LoadedState = LoadedState.LOADED
    loaded_at: str = field(default_factory=utc_now_iso)

    @property
    def plugin_id(self) -> str:
        """Immutable plugin identifier (manifest ``id``)."""
        return self.manifest.id

    @property
    def version(self) -> str:
        """Plugin version, SemVer 2.0.0 string (DEC-P10)."""
        return str(self.manifest.version)

    def with_state(self, state: LoadedState) -> LoadedPlugin:
        """Return a copy of this loaded plugin with the given load state."""
        return replace(self, state=state)
