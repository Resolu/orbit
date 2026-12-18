"""Static audit of the plugin-facing SDK surface (prompt 11-01, AC2,
PERM-004, DEC-P08, SDK-001).

No public API handed to a plugin may let it transmit or declare its own
identity: the proxies stamp the verified identity Core-side and their
signatures never accept it. ``_host.py`` (Core-side provider protocols),
``_state.py`` and ``context.py`` (constructed by the Core, never by a plugin)
are outside the scanned surface.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

import orbit.sdk
from orbit.sdk.context import PluginContext

pytestmark = pytest.mark.unit

_SDK_ROOT = Path(__file__).parents[2] / "sdk" / "src" / "orbit" / "sdk"

#: Plugin-facing modules: their public classes are SDK proxies.
_PROXY_MODULES = (
    "api.py",
    "capabilities.py",
    "config.py",
    "events.py",
    "lifecycle.py",
    "logger.py",
    "mcp.py",
    "permissions.py",
    "resources.py",
    "secrets.py",
    "storage.py",
    "tools.py",
    "ui.py",
)

#: Parameter names that would carry an identity from the plugin to the Core.
_FORBIDDEN_PARAMETERS = frozenset(
    {
        "plugin_id",
        "instance_id",
        "identity",
        "principal",
        "consumer",
        "owner",
        "token",
        "provider_id",
    }
)


def _public_functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    functions: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                    not member.name.startswith("_") or member.name == "__init__"
                ):
                    functions.append(member)
    return functions


def _parameter_names(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    arguments = function.args
    names = [arg.arg for arg in arguments.posonlyargs + arguments.args + arguments.kwonlyargs]
    if arguments.vararg is not None:
        names.append(arguments.vararg.arg)
    if arguments.kwarg is not None:
        names.append(arguments.kwarg.arg)
    return names


def test_no_proxy_accepts_an_identity_parameter() -> None:
    violations: list[str] = []
    for module in _PROXY_MODULES:
        source = _SDK_ROOT / module
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for function in _public_functions(tree):
            for name in _parameter_names(function):
                if name in _FORBIDDEN_PARAMETERS:
                    violations.append(f"{module}:{function.lineno} {function.name}({name})")
    assert violations == []


def test_identity_properties_are_read_only() -> None:
    for name in ("plugin_id", "plugin_version", "instance_id", "sdk_version"):
        attribute = inspect.getattr_static(PluginContext, name)
        assert isinstance(attribute, property)
        assert attribute.fset is None, f"ctx.{name} must not be settable (SDK-001)"


def test_context_exposes_no_identity_token() -> None:
    public = {name for name in dir(PluginContext) if not name.startswith("_")}
    assert not {name for name in public if "token" in name.lower()}


def test_secret_value_is_masked_by_default() -> None:
    value = orbit.sdk.SecretValue("sentinel-11-01")
    assert str(value) == "[REDACTED]"
    assert repr(value) == "SecretValue([REDACTED])"
    assert f"{value}" == "[REDACTED]"
    assert value.reveal() == "sentinel-11-01"
