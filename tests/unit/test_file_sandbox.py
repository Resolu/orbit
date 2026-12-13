"""Unit tests of the native file sandbox (prompt 06-02 §5 task 3).

Mandatory failure cases (prompt §8.2) exercised at the resolver level:

- parent traversal ``..`` → refused;
- absolute path outside the allowed roots → refused;
- symlink pointing outside the root → refused (including through an
  intermediate link);
- Windows absolute forms → refused;
- relative path → anchored on the data root;
- absolute path inside an explicitly allowed directory → accepted;
- symlink staying inside the root → accepted.

The sandbox is the pure resolver: the typed ``ValidationFailed`` the
handlers raise is covered by the integration suite; here the carrier
(:class:`FileSandboxError`) and the journalising are the objects under
test.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from orbit.core.tools.native.sandbox import FileSandbox, FileSandboxError

pytestmark = pytest.mark.unit


@pytest.fixture(name="sandbox_home")
def _sandbox_home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    (home / "data").mkdir(parents=True)
    return home


def _sandbox(sandbox_home: Path, extra: tuple[Path, ...] = ()) -> FileSandbox:
    return FileSandbox(primary_root=sandbox_home / "data", extra_roots=extra)


def test_relative_paths_anchor_on_the_data_root(sandbox_home: Path) -> None:
    sandbox = _sandbox(sandbox_home)
    resolved = sandbox.resolve("plugins/demo/config.toml")
    assert resolved == (sandbox_home / "data" / "plugins" / "demo" / "config.toml").resolve()


def test_dotted_segments_without_traversal_are_accepted(sandbox_home: Path) -> None:
    sandbox = _sandbox(sandbox_home)
    assert sandbox.resolve("./a/./b.txt") == sandbox.resolve("a/b.txt")


@pytest.mark.parametrize("raw", ["../secret.txt", "a/../../secret", "..", "a/../.."])
def test_parent_traversal_is_refused(sandbox_home: Path, raw: str) -> None:
    sandbox = _sandbox(sandbox_home)
    with pytest.raises(FileSandboxError, match="sandbox"):
        sandbox.resolve(raw)


@pytest.mark.parametrize(
    "raw",
    ["/etc/passwd", str(Path("/etc/passwd"))],
)
def test_absolute_path_outside_the_roots_is_refused(sandbox_home: Path, raw: str) -> None:
    sandbox = _sandbox(sandbox_home)
    with pytest.raises(FileSandboxError, match="sandbox"):
        sandbox.resolve(raw)


def test_absolute_path_inside_an_allowed_extra_root_is_accepted(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / "data").mkdir(parents=True)
    allowed = tmp_path / "workspace"
    (allowed / "project").mkdir(parents=True)
    sandbox = FileSandbox(primary_root=home / "data", extra_roots=(allowed,))
    resolved = sandbox.resolve(str(allowed / "project" / "notes.md"))
    assert resolved == (allowed / "project" / "notes.md").resolve()
    # ... and the data root stays addressable the same way.
    assert sandbox.resolve(str(home / "data" / "x.txt")) == (home / "data" / "x.txt").resolve()


def test_absolute_path_inside_a_disallowed_directory_is_refused(
    sandbox_home: Path, tmp_path: Path
) -> None:
    other = tmp_path / "not-allowed"
    other.mkdir()
    sandbox = _sandbox(sandbox_home, extra=(tmp_path / "workspace",))
    (tmp_path / "workspace").mkdir()
    with pytest.raises(FileSandboxError, match="sandbox"):
        sandbox.resolve(str(other / "file.txt"))


@pytest.mark.parametrize("raw", ["C:\\temp\\evil.txt", "C:/temp/evil.txt", "\\\\server\\share\\f"])
def test_windows_absolute_forms_are_refused(sandbox_home: Path, raw: str) -> None:
    sandbox = _sandbox(sandbox_home)
    with pytest.raises(FileSandboxError, match="sandbox"):
        sandbox.resolve(raw)


def test_symlink_pointing_outside_the_root_is_refused(sandbox_home: Path, tmp_path: Path) -> None:
    secret = tmp_path / "outside.txt"
    secret.write_text("secret", encoding="utf-8")
    (sandbox_home / "data" / "link.txt").symlink_to(secret)
    sandbox = _sandbox(sandbox_home)
    with pytest.raises(FileSandboxError, match="sandbox"):
        sandbox.resolve("link.txt")


def test_symlink_escape_through_an_intermediate_link_is_refused(
    sandbox_home: Path, tmp_path: Path
) -> None:
    """The prompt §5 task 3: an intermediate directory link counts too —
    ``Path.resolve`` collapses the whole chain before the containment
    check, so the escape is caught however deep the link chain is."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "deep.txt").write_text("x", encoding="utf-8")
    (sandbox_home / "data" / "mirror").symlink_to(outside)
    sandbox = _sandbox(sandbox_home)
    with pytest.raises(FileSandboxError, match="sandbox"):
        sandbox.resolve("mirror/deep.txt")


def test_symlink_staying_inside_the_root_is_accepted(sandbox_home: Path) -> None:
    (sandbox_home / "data" / "real.txt").write_text("x", encoding="utf-8")
    (sandbox_home / "data" / "alias.txt").symlink_to(sandbox_home / "data" / "real.txt")
    sandbox = _sandbox(sandbox_home)
    assert sandbox.resolve("alias.txt") == sandbox.resolve("real.txt")


def test_symlinked_data_root_is_contained_by_resolution(tmp_path: Path) -> None:
    """The roots themselves are resolved at construction: a data directory
    reached through a symlink behaves identically."""
    real_data = tmp_path / "real-data"
    real_data.mkdir()
    link_home = tmp_path / "link-home"
    link_home.mkdir()
    (link_home / "data").symlink_to(real_data)
    sandbox = FileSandbox(primary_root=link_home / "data")
    assert sandbox.primary_root == real_data.resolve()
    assert sandbox.resolve("file.txt") == (real_data / "file.txt").resolve()


@pytest.mark.parametrize("raw", ["", "   ", "\x00evil", "x" * 2000])
def test_malformed_paths_are_refused(sandbox_home: Path, raw: str) -> None:
    sandbox = _sandbox(sandbox_home)
    with pytest.raises(FileSandboxError):
        sandbox.resolve(raw)


def test_non_string_paths_are_refused(sandbox_home: Path) -> None:
    sandbox = _sandbox(sandbox_home)
    with pytest.raises(FileSandboxError):
        sandbox.resolve(42)
    with pytest.raises(FileSandboxError):
        sandbox.resolve(None)


def test_every_refusal_is_journaled(sandbox_home: Path, caplog: pytest.LogCaptureFixture) -> None:
    (sandbox_home / "data" / "link.txt").symlink_to(sandbox_home / "real-outside.txt")
    sandbox = _sandbox(sandbox_home)
    with (
        caplog.at_level(logging.WARNING, logger="orbit.core.tools.native.sandbox"),
        pytest.raises(FileSandboxError),
    ):
        sandbox.resolve("link.txt")
    assert any("File sandbox violation refused" in message for message in caplog.messages)
