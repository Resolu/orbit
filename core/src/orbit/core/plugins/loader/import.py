"""Controlled import of a plugin entry module (prompt 02-03 §5.3/§5.4).

This module is deliberately named ``import.py`` (prompt 02-03 §7 file
layout); because ``import`` is a Python keyword, it cannot be reached with
an ``import``/``from`` statement — the loader loads it through
``importlib.import_module`` (see ``loader.py``).

Isolated namespace (prompt 02-03 §5.3, arch. 03 §1): the entry module is
**never** imported under its declared name — a generic name such as
``plugin`` would collide between plugins. Instead, a synthetic root
``_orbit_plugin_<id>_<version>[_<n>]`` is created in ``sys.modules`` as a
namespace-style package whose ``__path__`` is the plugin folder; the entry
module is then imported as ``<root>.<entry.module>``. Every submodule the
plugin imports through that namespace (relative imports, sibling imports)
lands under the same unique root, so two plugins declaring the same
``entry.module`` never collide. The plugin folder is added to ``sys.path``
for the duration of the import (so the plugin's own absolute imports of
sibling modules resolve) and removed in a ``finally`` block — even on
failure.

Side-effect detection (PLUGIN-CLS-005, rule SHOULD): the import is
instrumented to record threads started and subprocesses spawned during the
import window. Detection is diagnostic only: it is logged as a warning and
carried in the load result; the import is never refused for it. The
inventory of threads (weak references, so the loader never keeps a thread
alive) also feeds the partial-unload detection of arch. 06 §3.2.

Error policy: an import failure never propagates a raw exception — it is
converted into a :class:`ControlledImportError` carrying a structured
:class:`~orbit.core.plugins.loader.loaded.LoadFailureCause`.
"""

from __future__ import annotations

import importlib
import logging
import re
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Final

from orbit.core.plugins.loader.loaded import (
    ImportSideEffect,
    LoadFailureCause,
    ThreadInventory,
    utc_now_iso,
)

__all__ = [
    "NAMESPACE_PREFIX",
    "ControlledImportError",
    "ImportedModule",
    "RemovalOutcome",
    "generate_namespace_root",
    "import_entry_module",
    "remove_plugin_modules",
]

logger = logging.getLogger("orbit.core.plugins.loader.import")

#: Prefix of every synthetic plugin namespace root (never a generic module
#: name: collisions between plugins are structurally impossible — prompt
#: 02-03 §12).
NAMESPACE_PREFIX: Final[str] = "_orbit_plugin"

_SANITIZE_RE: Final[re.Pattern[str]] = re.compile(r"[^A-Za-z0-9_]")

#: Guard serialising namespace-root generation (imports may run on the
#: Core asyncio loop as well as on executor threads).
_NAMESPACE_LOCK = threading.Lock()
_NAMESPACE_SEEN: set[str] = set()


def _sanitize(text: str) -> str:
    """Make a plugin id/version safe as a Python identifier part."""
    sanitized = _SANITIZE_RE.sub("_", text)
    return sanitized if sanitized and not sanitized[0].isdigit() else f"_{sanitized}"


def generate_namespace_root(plugin_id: str, version: str) -> str:
    """Generate a unique, valid synthetic namespace root for one plugin load.

    The root is unique per plugin **and per version** (prompt 02-03 §5.3)
    and against anything already present in ``sys.modules``; a counter
    suffix guarantees uniqueness for repeated loads of the same identity.

    Args:
        plugin_id: Immutable plugin identifier (manifest ``id``).
        version: Plugin version (SemVer 2.0.0 string).

    Returns:
        A synthetic module name such as ``_orbit_plugin_github_connector_1_0_0``.
    """
    base = f"{NAMESPACE_PREFIX}_{_sanitize(plugin_id)}_v{_sanitize(version)}"
    with _NAMESPACE_LOCK:
        candidate = base
        counter = 0
        while candidate in sys.modules or candidate in _NAMESPACE_SEEN:
            counter += 1
            candidate = f"{base}_{counter}"
        _NAMESPACE_SEEN.add(candidate)
        return candidate


# --- Structured import failure -------------------------------------------------


class ControlledImportError(RuntimeError):
    """A controlled import failed; carries a structured cause only.

    The original exception (``SyntaxError``, ``ModuleNotFoundError``, ...)
    is preserved as ``__cause__`` for the traceback/log, never propagated
    raw to loader callers (prompt 02-03 §5.3: *jamais d'exception brute
    propagée*).
    """

    def __init__(self, cause: LoadFailureCause) -> None:
        super().__init__(cause.message)
        self.cause = cause


# --- Import instrumentation (PLUGIN-CLS-005) ------------------------------------


@dataclass
class _SideEffectRecorder:
    """Collects PLUGIN-CLS-005 signals raised during one import window."""

    inventory: ThreadInventory = field(default_factory=ThreadInventory)
    effects: list[ImportSideEffect] = field(default_factory=list)

    def record_thread(self, thread: threading.Thread) -> None:
        detail = (
            f"thread {thread.name!r} started during import "
            f"(daemon={thread.daemon}, target={type(thread).__name__})"
        )
        self.effects.append(
            ImportSideEffect(kind="thread", detail=detail, detected_at=utc_now_iso())
        )
        self.inventory.record(thread)
        logger.warning(
            "PLUGIN-CLS-005: %s (rule SHOULD — import continues, signal kept "
            "in the load diagnostics)",
            detail,
        )

    def record_subprocess(self, command: object) -> None:
        detail = f"subprocess spawned during import: {command!r}"
        self.effects.append(
            ImportSideEffect(kind="subprocess", detail=detail, detected_at=utc_now_iso())
        )
        logger.warning(
            "PLUGIN-CLS-005: %s (rule SHOULD — import continues, signal kept "
            "in the load diagnostics)",
            detail,
        )


@contextmanager
def _instrumented_import(
    recorder: _SideEffectRecorder,
) -> Iterator[_SideEffectRecorder]:
    """Install the PLUGIN-CLS-005 instrumentation for one import window.

    Patches ``threading.Thread.start`` and ``subprocess.Popen.__init__`` for
    the duration of the import and restores the originals in a ``finally``
    block — the instrumentation is scoped to the controlled import, never
    left installed (a failure inside the plugin import must not leave the
    whole interpreter instrumented).

    Subprocesses spawned through ``subprocess.run``/``call``/``check_*`` all
    construct a ``Popen``, so one patch covers the standard API.
    """
    original_start = threading.Thread.start
    original_popen_init = subprocess.Popen.__init__

    def traced_start(thread: threading.Thread, *args: object, **kwargs: object) -> object:
        recorder.record_thread(thread)
        return original_start(thread, *args, **kwargs)

    def traced_popen_init(popen: subprocess.Popen[bytes], *args: object, **kwargs: object) -> None:
        recorder.record_subprocess(args[0] if args else kwargs.get("args"))
        original_popen_init(popen, *args, **kwargs)  # type: ignore[call-overload]

    threading.Thread.start = traced_start  # type: ignore[assignment, method-assign]
    subprocess.Popen.__init__ = traced_popen_init  # type: ignore[assignment, method-assign]
    try:
        yield recorder
    finally:
        threading.Thread.start = original_start  # type: ignore[method-assign]
        subprocess.Popen.__init__ = original_popen_init  # type: ignore[method-assign]


# --- Controlled import ----------------------------------------------------------


@dataclass(frozen=True)
class RemovalOutcome:
    """Outcome of the ``sys.modules`` removal at unload.

    Attributes:
        removed: Names actually removed from ``sys.modules``.
        residual: Untracked module names still present after the removal
            whose origin is inside the plugin folder (partial unload,
            arch. 06 §3.2).
    """

    removed: tuple[str, ...]
    residual: tuple[str, ...]


@dataclass(frozen=True)
class ImportedModule:
    """Bookkeeping result of one controlled import.

    Attributes:
        module: The imported entry module (``<root>.<entry.module>``).
        namespace_root: The synthetic root of this plugin's namespace.
        namespace_modules: Every module imported under the namespace root
            (removed at unload).
        foreign_modules: Modules imported under their **real** name during
            the window whose ``__file__`` is inside the plugin folder (e.g.
            an absolute ``import orbit_plugin.helpers``): tracked so unload
            can remove them too, and reported as residual if they survive.
        threads: Weak inventory of the threads started during the import
            (PLUGIN-CLS-005 + partial-unload detection, arch. 06 §3.2).
        side_effects: Side effects observed during the import window.
    """

    module: ModuleType
    namespace_root: str
    namespace_modules: tuple[str, ...]
    foreign_modules: tuple[str, ...]
    threads: ThreadInventory
    side_effects: tuple[ImportSideEffect, ...]


def _is_inside_plugin_dir(path: str | None, plugin_dir: Path) -> bool:
    if not path:
        return False
    try:
        return Path(path).resolve().is_relative_to(plugin_dir.resolve())
    except OSError:  # pragma: no cover - defensive: unreadable path
        return False


def _create_namespace_root(root: str, plugin_dir: Path) -> ModuleType:
    """Create the synthetic namespace package ``root`` in ``sys.modules``."""
    namespace = ModuleType(root)
    namespace.__path__ = [str(plugin_dir)]
    namespace.__doc__ = (
        f"Orbit isolated plugin namespace root ({root}): maps onto the "
        "plugin folder so that the plugin entry module and its submodules "
        "never collide with another plugin's modules."
    )
    namespace.__package__ = root
    sys.modules[root] = namespace
    return namespace


def _cleanup_namespaces(names: list[str]) -> None:
    """Best-effort removal of modules left by a failed import."""
    for name in names:
        sys.modules.pop(name, None)


def import_entry_module(plugin_dir: Path, entry_module: str, namespace_root: str) -> ImportedModule:
    """Import the entry module under the plugin's isolated namespace.

    The plugin folder is temporarily added to the front of ``sys.path`` and
    removed in a ``finally`` block (prompt 02-03 §5.3: *le chemin du plugin
    est ajouté puis retiré proprement*). The import is instrumented
    (PLUGIN-CLS-005). On failure, every module created during the window is
    removed and a :class:`ControlledImportError` is raised with a structured
    cause; the original exception is kept as ``__cause__``.

    Args:
        plugin_dir: The plugin folder (the code to import).
        entry_module: Declared entry module (manifest ``entry.module``).
        namespace_root: Unique synthetic root (see
            :func:`generate_namespace_root`).

    Returns:
        The :class:`ImportedModule` bookkeeping record.

    Raises:
        ControlledImportError: The import failed (syntax error, missing
            module, error raised by the module itself, ...); the structured
            cause is in :attr:`ControlledImportError.cause`.
    """
    if namespace_root in sys.modules:
        msg = f"Namespace root {namespace_root!r} already exists in sys.modules"
        raise ControlledImportError(LoadFailureCause.create("import", msg))

    before = set(sys.modules)
    _create_namespace_root(namespace_root, plugin_dir)
    recorder = _SideEffectRecorder()
    added: list[str] = []
    sys.path.insert(0, str(plugin_dir))
    try:
        with _instrumented_import(recorder):
            module = importlib.import_module(f"{namespace_root}.{entry_module}")
        added = [name for name in sys.modules if name not in before]
    except BaseException as error:
        added = [name for name in sys.modules if name not in before]
        _cleanup_namespaces(added)
        sys.modules.pop(namespace_root, None)
        raise ControlledImportError(
            LoadFailureCause.create(
                "import",
                f"Import of the entry module {entry_module!r} failed: "
                f"{type(error).__name__}: {error}",
                exception_type=type(error).__name__,
                details={"entry_module": entry_module},
            )
        ) from error
    finally:
        _remove_from_sys_path(plugin_dir)

    namespace_modules = tuple(
        name for name in added if name == namespace_root or name.startswith(f"{namespace_root}.")
    )
    foreign_modules = tuple(
        name
        for name in added
        if name not in namespace_modules
        and _is_inside_plugin_dir(getattr(sys.modules[name], "__file__", None), plugin_dir)
    )
    return ImportedModule(
        module=module,
        namespace_root=namespace_root,
        namespace_modules=namespace_modules,
        foreign_modules=foreign_modules,
        threads=recorder.inventory,
        side_effects=tuple(recorder.effects),
    )


def _remove_from_sys_path(plugin_dir: Path) -> None:
    """Remove the plugin folder from ``sys.path`` (exactly the entries we
    added — a path the host itself had is left untouched)."""
    text = str(plugin_dir)
    for index in reversed(range(len(sys.path))):
        entry = sys.path[index]
        if entry == text:
            sys.path.pop(index)


def remove_plugin_modules(
    namespace_root: str,
    namespace_modules: tuple[str, ...],
    foreign_modules: tuple[str, ...],
    plugin_dir: Path,
) -> RemovalOutcome:
    """Remove the plugin's modules from ``sys.modules`` (unload step 1).

    Removes the namespace root, every module imported under it and the
    foreign (real-name) modules originating from the plugin folder, then
    scans ``sys.modules`` for **untracked** modules whose origin is inside
    the plugin folder — those are residual references (arch. 06 §3.2) and
    mark the unload partial.

    Args:
        namespace_root: The plugin's synthetic namespace root.
        namespace_modules: Namespace modules recorded at import.
        foreign_modules: Real-name modules recorded at import.
        plugin_dir: The plugin folder (origin check for the residual scan).

    Returns:
        The :class:`RemovalOutcome`: removed and residual module names.
    """
    targets = tuple(dict.fromkeys((namespace_root, *namespace_modules, *foreign_modules)))
    removed: list[str] = []
    for name in targets:
        if sys.modules.pop(name, None) is not None:
            removed.append(name)
    residual: list[str] = []
    for name, module in sys.modules.items():
        origin = getattr(module, "__file__", None) or getattr(
            getattr(module, "__spec__", None), "origin", None
        )
        if _is_inside_plugin_dir(origin, plugin_dir):
            residual.append(name)
    return RemovalOutcome(removed=tuple(removed), residual=tuple(sorted(residual)))
