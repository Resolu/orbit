"""Installation subsystem of the Plugin System (prompt 02-05, arch. 08).

- :mod:`.debounce` — folder stability (INSTALL-002 anti-rebond), folder
  fingerprint, install marker ``.orbit/install-state.json`` (INSTALL-003);
- :mod:`.dependencies` — shared-environment verification (RT-005 report),
  the SEC-005 package-installation extension point (phase 04) and the venv
  step anchor (prompt 03-05);
- :mod:`.watcher` — :class:`InstallationWatcher`: watchdog + polling
  fallback, normalised events, LC-009 deferral, initial inventory;
- :mod:`.pipeline` — the installation pipeline (arch. 08 §3): validation →
  unicity → compatibility → dependencies → registry → auto-activation;
- :mod:`.update` — update by folder replacement (UPDATE-001/002).
"""

from __future__ import annotations
