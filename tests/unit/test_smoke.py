"""Smoke tests proving the test toolchain itself works (pytest, pytest-asyncio,
coverage). No application component is tested here: phase 01-01 only ships
structure and tooling."""

from orbit.core import (
    DEFAULT_ORBIT_HOME,
    DEFAULT_PLUGINS_DIR_NAME,
    ENV_ORBIT_HOME,
    ENV_ORBIT_PLUGINS_DIR,
)


def test_core_constants_are_exported() -> None:
    assert ENV_ORBIT_HOME == "ORBIT_HOME"
    assert ENV_ORBIT_PLUGINS_DIR == "ORBIT_PLUGINS_DIR"
    assert DEFAULT_ORBIT_HOME == "~/.orbit"
    assert DEFAULT_PLUGINS_DIR_NAME == "plugins"


async def test_asyncio_runner_works() -> None:
    result: int = 21 * 2
    assert result == 42


def test_sdk_package_is_importable() -> None:
    import orbit.sdk

    assert orbit.sdk.__doc__ is not None
