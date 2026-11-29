"""PluginLoader — scan, validation, controlled import, load, unload
(prompt 02-03, arch. 03 §1 ``IPluginLoader``).

Public surface: :class:`PluginLoader` (the Core component), the folder scan
(:class:`PluginFolder`), the load result (:class:`LoadedPlugin`), the
structured causes and the typed errors. The controlled-import machinery
lives in the sibling module ``orbit.core.plugins.loader.import`` (reachable
only dynamically: ``import`` is a Python keyword).
"""

from __future__ import annotations

from orbit.core.plugins.loader.folder import (
    CAUSE_SUBPROCESS_MODE as CAUSE_FOLDER_SUBPROCESS_MODE,
)
from orbit.core.plugins.loader.folder import (
    INSTALL_MARKER,
    PluginFolder,
    RawFolderState,
    scan_plugin_folders,
)
from orbit.core.plugins.loader.loaded import (
    ImportSideEffect,
    LoadedPlugin,
    LoadedState,
    LoadFailureCause,
    LoadFailureKind,
    ThreadInventory,
)
from orbit.core.plugins.loader.loader import (
    CAUSE_SUBPROCESS_MODE,
    PluginAlreadyLoadedError,
    PluginLoader,
    PluginLoaderError,
    PluginLoadError,
    PluginNotLoadedError,
    UnloadResult,
)

__all__ = [
    "CAUSE_FOLDER_SUBPROCESS_MODE",
    "CAUSE_SUBPROCESS_MODE",
    "INSTALL_MARKER",
    "ImportSideEffect",
    "LoadFailureCause",
    "LoadFailureKind",
    "LoadedPlugin",
    "LoadedState",
    "PluginAlreadyLoadedError",
    "PluginFolder",
    "PluginLoadError",
    "PluginLoader",
    "PluginLoaderError",
    "PluginNotLoadedError",
    "RawFolderState",
    "ThreadInventory",
    "UnloadResult",
    "scan_plugin_folders",
]
