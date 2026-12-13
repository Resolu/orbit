"""File sandbox of the native file/archive tools (prompt 06-02, arch. 17 §4,
DEC-V17).

Every ``file.*`` and ``archive.*`` native tool resolves the caller-supplied
paths through this sandbox before touching the filesystem:

- **roots** — the Orbit ``data/`` directory (DEC-V17) plus the directories
  explicitly allowed by the ``[tools] allowed_extra_dirs`` configuration;
- **relative paths** anchor on ``data/``; **absolute paths** are accepted
  only when they fall inside one of the allowed roots;
- **containment rules** — parent traversal (``..``), absolute paths outside
  the roots and symbolic links whose resolved target escapes the roots are
  refused. The resolution follows symlinks (``Path.resolve``), so an escape
  through an intermediate link is caught the same way;
- **typed refusal** — every violation is a canonical ``ValidationFailed``
  (caller error: the input violates the tool's path policy, arch. 14 §8)
  whose message never contains a resolved internal path, and the attempt is
  journalised in the Core logs.

Honest limit (ARCH-007, arch. 17 §1): this is **not** an OS sandbox. It
confines the paths the *tool* dereferences, not the rights of the Orbit
process — a plugin that bypasses the SDK can read the whole filesystem
directly. The tool descriptions repeat this so the authorization screens
never promise more than the mechanism delivers.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from pathlib import Path, PureWindowsPath

__all__ = ["FileSandbox", "FileSandboxError"]

logger = logging.getLogger("orbit.core.tools.native.sandbox")


class FileSandboxError(ValueError):
    """A path violates the sandbox policy (internal carrier).

    The native handlers translate it into the canonical ``ValidationFailed``
    with a contained message; this class exists so a future Core-side caller
    can catch sandbox refusals specifically.
    """


#: Windows drive-letter form (``C:`` / ``C:\\...``) and UNC (``\\\\server``).
#: The target platform is Linux, but the malicious forms are refused anyway
#: so a Windows deployment cannot be surprised by an old archive or path.
_WINDOWS_PREFIX_RE = re.compile(r"^[A-Za-z]:[\\/]|^[\\/]{2}")

#: Maximum accepted length of a tool-supplied path.
_MAX_PATH_LENGTH = 1024


class FileSandbox:
    """Path resolution confined to the Orbit data directory and the
    explicitly allowed directories (arch. 17 §4).

    The instance is immutable after construction; the native handlers build
    one per registration from the Core configuration.
    """

    def __init__(
        self,
        *,
        primary_root: Path,
        extra_roots: Sequence[Path] = (),
    ) -> None:
        """Build the sandbox over ``primary_root`` (the ``data/`` directory)
        and the additional allowed roots.

        Args:
            primary_root: The anchor of every relative tool path (``data/``).
            extra_roots: Additional allowed roots (absolute paths from the
                ``[tools] allowed_extra_dirs`` configuration); absolute tool
                paths must fall inside one of these or the primary root.
        """
        roots = [primary_root, *extra_roots]
        self._roots: tuple[Path, ...] = tuple(Path(root).expanduser().resolve() for root in roots)
        self._primary = self._roots[0]

    # ------------------------------------------------------------- queries ---

    @property
    def primary_root(self) -> Path:
        """The root every relative tool path anchors on (``data/``)."""
        return self._primary

    @property
    def roots(self) -> tuple[Path, ...]:
        """All the allowed roots (primary first)."""
        return self._roots

    # ---------------------------------------------------------- resolution ---

    def resolve(self, raw: object) -> Path:
        """Validate and resolve one tool-supplied path inside the sandbox.

        Args:
            raw: The caller-supplied path (a non-blank string; relative to
                the data root, or absolute inside one of the allowed roots).

        Returns:
            The confined, symlink-resolved filesystem path.

        Raises:
            FileSandboxError: The path violates the sandbox policy —
                translated by the native handlers into the canonical
                ``ValidationFailed`` (arch. 14 §8) after journalising the
                attempt.
        """
        if not isinstance(raw, str) or not raw or not raw.strip():
            raise FileSandboxError("A sandboxed tool path must be a non-blank string")
        if len(raw) > _MAX_PATH_LENGTH:
            raise FileSandboxError("The sandboxed tool path is too long")
        if "\x00" in raw:
            raise FileSandboxError("The sandboxed tool path contains a NUL byte")
        if _WINDOWS_PREFIX_RE.match(raw) or PureWindowsPath(raw).is_absolute():
            raise FileSandboxError(
                "The sandboxed tool path uses a Windows absolute form refused by the sandbox"
            )
        candidate = Path(raw)
        if candidate.is_absolute():
            resolved = candidate.resolve()
        else:
            if ".." in candidate.parts:
                raise FileSandboxError("The sandboxed tool path must not traverse upward (..)")
            resolved = (self._primary / candidate).resolve()
        if not self._contains(resolved):
            self._journal_violation(raw)
            raise FileSandboxError("The path escapes the file sandbox")
        return resolved

    # ------------------------------------------------------------ internals ---

    def _contains(self, resolved: Path) -> bool:
        """Whether ``resolved`` lies inside one of the allowed roots.

        The roots are themselves resolved at construction, so a symlinked
        ``data/`` directory cannot confuse the containment check; a
        ``..``-free relative candidate can still escape only through a
        symlink, which ``Path.resolve`` collapses before this check.
        """
        return any(resolved == root or resolved.is_relative_to(root) for root in self._roots)

    def _journal_violation(self, raw: str) -> None:
        """Journalise one sandbox violation (the refusal the caller sees is
        the contained ``ValidationFailed``; the detail stays Core-side)."""
        logger.warning(
            "File sandbox violation refused: tool path %r resolves outside the allowed "
            "roots (%s) — the tool paths are confined, not the process (ARCH-007)",
            raw,
            ", ".join(str(root) for root in self._roots),
        )
