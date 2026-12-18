"""Unit tests for the controlled import (prompt 02-03 §5.3/§5.4): isolated
namespace, sys.path restoration, structured import failures, PLUGIN-CLS-005
side-effect detection (threads, subprocesses)."""

from __future__ import annotations

import importlib
import subprocess
import sys
import threading
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

# The module under test is named `import.py` (prompt 02-03 §7 layout); as
# `import` is a Python keyword, it is reachable only through importlib.
_controlled: ModuleType = importlib.import_module("orbit.core.plugins.loader.import")
NAMESPACE_PREFIX: str = _controlled.NAMESPACE_PREFIX
ControlledImportError: type[Exception] = _controlled.ControlledImportError
generate_namespace_root: Any = _controlled.generate_namespace_root
import_entry_module: Any = _controlled.import_entry_module
remove_plugin_modules: Any = _controlled.remove_plugin_modules

pytestmark = pytest.mark.unit

PLUGIN_DIR_NAME = "some-plugin"


@pytest.fixture
def plugin_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "plugins" / PLUGIN_DIR_NAME
    directory.mkdir(parents=True)
    return directory


def test_namespace_root_is_unique_and_valid() -> None:
    first = generate_namespace_root("github-connector", "1.0.0")
    second = generate_namespace_root("github-connector", "1.0.0")
    assert first.startswith(NAMESPACE_PREFIX)
    assert first.isidentifier()
    assert first != second  # unique per load, even for the same identity


def test_import_lands_in_the_isolated_namespace(plugin_dir: Path, make_entry_source) -> None:
    (plugin_dir / "plugin.py").write_text(make_entry_source(), encoding="utf-8")
    root = generate_namespace_root("isolated", "0.1.0")
    imported = import_entry_module(plugin_dir, "plugin", root)
    try:
        assert f"{root}.plugin" in sys.modules
        assert imported.module.__name__ == f"{root}.plugin"
        assert f"{root}.plugin" in imported.namespace_modules
        assert root in imported.namespace_modules
        # The declared name never appears in sys.modules: no collision possible.
        assert "plugin" not in sys.modules
    finally:
        remove_plugin_modules(root, imported.namespace_modules, (), plugin_dir)


def test_sys_path_is_restored_after_import(plugin_dir: Path, make_entry_source) -> None:
    (plugin_dir / "plugin.py").write_text(make_entry_source(), encoding="utf-8")
    root = generate_namespace_root("path-check", "0.1.0")
    before = list(sys.path)
    imported = import_entry_module(plugin_dir, "plugin", root)
    remove_plugin_modules(root, imported.namespace_modules, (), plugin_dir)
    assert list(sys.path) == before


def test_dotted_entry_module_and_relative_imports_are_isolated(
    tmp_path: Path, plugin_dir: Path
) -> None:
    """A plugin with an internal package lands entirely in its namespace."""
    # An earlier integration test may leave a foreign ``orbit_plugin`` package
    # in sys.modules; purge it so this test resolves its own fixture copy.
    for name in [
        name for name in sys.modules if name == "orbit_plugin" or name.startswith("orbit_plugin.")
    ]:
        sys.modules.pop(name, None)
    (plugin_dir / "orbit_plugin").mkdir()
    (plugin_dir / "orbit_plugin" / "__init__.py").write_text("", encoding="utf-8")
    (plugin_dir / "orbit_plugin" / "helpers.py").write_text("VALUE = 41\n", encoding="utf-8")
    (plugin_dir / "plugin.py").write_text(
        "from orbit_plugin.helpers import VALUE\ndef create_plugin():\n    return VALUE + 1\n",
        encoding="utf-8",
    )
    root = generate_namespace_root("packaged", "0.1.0")
    imported = import_entry_module(plugin_dir, "plugin", root)
    try:
        assert imported.module.create_plugin() == 42
        # The plugin's internal package was imported through sys.path under
        # its real name: it is tracked as a foreign module for the unload.
        assert "orbit_plugin.helpers" in imported.foreign_modules
        assert "orbit_plugin" in imported.foreign_modules
        tracked = set(imported.namespace_modules) | set(imported.foreign_modules)
        assert f"{root}.plugin" in tracked
    finally:
        outcome = remove_plugin_modules(
            root, imported.namespace_modules, imported.foreign_modules, plugin_dir
        )
        assert not outcome.residual


def test_syntax_error_gives_a_structured_cause(plugin_dir: Path) -> None:
    (plugin_dir / "plugin.py").write_text("def create_plugin(:\n", encoding="utf-8")
    root = generate_namespace_root("broken", "0.1.0")
    with pytest.raises(ControlledImportError) as excinfo:
        import_entry_module(plugin_dir, "plugin", root)
    cause = excinfo.value.cause
    assert cause.exception_type == "SyntaxError"
    assert "plugin" in cause.details["entry_module"]
    # No partial state left behind.
    assert root not in sys.modules
    assert not any(name.startswith(f"{root}.") for name in sys.modules)


def test_missing_entry_module_gives_a_structured_cause(plugin_dir: Path) -> None:
    root = generate_namespace_root("missing", "0.1.0")
    with pytest.raises(ControlledImportError) as excinfo:
        import_entry_module(plugin_dir, "plugin", root)
    assert excinfo.value.cause.exception_type == "ModuleNotFoundError"


def test_thread_started_at_import_is_detected_and_warned(
    plugin_dir: Path, caplog: pytest.LogCaptureFixture, make_entry_source
) -> None:
    """PLUGIN-CLS-005 (SHOULD): signal recorded and logged, import continues."""
    (plugin_dir / "plugin.py").write_text(
        "import threading\n"
        "_event = threading.Event()\n"
        "def _wait():\n"
        "    _event.wait(timeout=2)\n"
        "threading.Thread(target=_wait, name='import-thread', daemon=True).start()\n"
        + make_entry_source(),
        encoding="utf-8",
    )
    root = generate_namespace_root("threaded", "0.1.0")
    with caplog.at_level("WARNING", logger="orbit.core.plugins.loader.import"):
        imported = import_entry_module(plugin_dir, "plugin", root)
    try:
        assert [effect.kind for effect in imported.side_effects] == ["thread"]
        assert "import-thread" in imported.side_effects[0].detail
        assert any("PLUGIN-CLS-005" in record.message for record in caplog.records)
        # The import was not refused: the entry module is loaded.
        assert imported.module.create_plugin() is not None
    finally:
        remove_plugin_modules(root, imported.namespace_modules, (), plugin_dir)


def test_subprocess_spawned_at_import_is_detected(
    plugin_dir: Path, caplog: pytest.LogCaptureFixture, make_entry_source
) -> None:
    (plugin_dir / "plugin.py").write_text(
        "import subprocess, sys\n"
        "subprocess.run([sys.executable, '-c', 'pass'], check=False)\n" + make_entry_source(),
        encoding="utf-8",
    )
    root = generate_namespace_root("subprocessy", "0.1.0")
    with caplog.at_level("WARNING", logger="orbit.core.plugins.loader.import"):
        imported = import_entry_module(plugin_dir, "plugin", root)
    try:
        assert [effect.kind for effect in imported.side_effects] == ["subprocess"]
        assert any("PLUGIN-CLS-005" in record.message for record in caplog.records)
    finally:
        remove_plugin_modules(root, imported.namespace_modules, (), plugin_dir)


def test_instrumentation_is_removed_even_on_import_failure(
    plugin_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing plugin import must not leave the interpreter instrumented."""
    original_start = threading.Thread.start
    original_popen_init = subprocess.Popen.__init__
    (plugin_dir / "plugin.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    root = generate_namespace_root("boom", "0.1.0")
    with pytest.raises(ControlledImportError):
        import_entry_module(plugin_dir, "plugin", root)
    assert threading.Thread.start is original_start
    assert subprocess.Popen.__init__ is original_popen_init


def test_remove_plugin_modules_reports_residual_untracked_modules(
    plugin_dir: Path,
) -> None:
    """A plugin module imported under an untracked real name is residual
    (arch. 06 §3.2): it is detected by the origin scan."""
    (plugin_dir / "helper.py").write_text("VALUE = 1\n", encoding="utf-8")
    # Simulate an untracked import under the plugin's real path.
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "orbit_untracked_helper", plugin_dir / "helper.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["orbit_untracked_helper"] = module
    spec.loader.exec_module(module)
    try:
        outcome = remove_plugin_modules("nonexistent_root", (), (), plugin_dir)
        assert outcome.residual == ("orbit_untracked_helper",)
    finally:
        sys.modules.pop("orbit_untracked_helper", None)
