"""Plugin System of the Orbit Core (phase 02).

Sub-packages:

- ``registry`` — PluginRegistry: persistent inventory of the installed
  plugins and of their states (prompt 02-02).
- ``loader`` — PluginLoader: scan of the plugins directory, manifest
  validation, controlled import, single factory call, ``LoadedPlugin`` and
  unload (prompt 02-03).
- lifecycle, installation — later prompts of phase 02 (02-04, 02-05).
"""

from __future__ import annotations
