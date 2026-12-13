"""Encrypted secret store of the Core (prompt 08-02, hardened by 11-01;
arch. 15 §5/§6, OQ-07/DEC-V25).

DEC-V25 (OQ-07, validated) decides the storage model: the **OS keyring**
when a backend is available, otherwise files **encrypted by the Core**:

- one master key per Orbit home, read from the OS keyring when the optional
  ``keyring`` package and a backend exist, else from
  ``data/core/secrets.key`` (a machine-local secret, created once, mode
  ``0600``);
- per-plugin values encrypted with Fernet (AES-128-CBC + HMAC) in
  ``data/plugins/<id>/secrets.enc`` (mode ``0600``), never in ``plugins/``
  nor in the configuration (SEC-004);
- ``set``/``get``/``delete`` plus explicit **rotation**, with an atomic
  write (never a clear-text temporary file) and a strict name grammar.

Prompt 11-01 adds the security hardening without changing the SDK contract
(a later backend change stays invisible to plugins):

- every read/write/delete/rotation is appended to the AuditLog with the
  principal, the operation and the result — **never** the value (PERM-007);
- every value handled is registered on the shared redactor so the
  LoggingSystem masks it wherever it appears (SEC-004);
- ``rotate_master_key`` re-encrypts every plugin store under a fresh key
  (the old key is overwritten in the same backend);
- the on-disk format is unchanged (version 1, same Fernet scheme), so
  secrets stored by 08-02 remain readable without a migration step.

Values never go through the configuration, the manifest, a log record or an
audit entry; the MCP consumption layer audits only the *names* of the
secrets handed to an external subprocess.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cryptography.fernet import Fernet, InvalidToken

from orbit.core.logging.redaction import register_secret
from orbit.core.permissions.audit import AuditAction
from orbit.core.services import Service, ServiceState
from orbit.core.storage.manager import StorageManager

if TYPE_CHECKING:
    from orbit.core.permissions.audit import AuditLog

__all__ = ["SecretsError", "SecretsManager"]

logger = logging.getLogger("orbit.core.secrets")

_KEYRING_SERVICE = "orbit"
_KEYRING_USERNAME = "secrets-master-key"
_KEY_FILE_NAME = "secrets.key"
_FILE_VERSION = 1
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

try:  # optional: the OS keyring is preferred when it is usable (DEC-V25)
    import keyring as _keyring  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - depends on the deployment
    _keyring = None


class SecretsError(RuntimeError):
    """The secret store could not be read, written or decrypted."""


class SecretsManager(Service):
    """Per-plugin encrypted secret storage (CORE-001: storage only)."""

    def __init__(
        self,
        storage: StorageManager,
        *,
        key_path: Path | None = None,
        audit_log: AuditLog | None = None,
    ) -> None:
        super().__init__(name="secrets-manager", dependencies=("storage",))
        self._storage = storage
        self._key_path = key_path or (storage.paths.core_data_dir / _KEY_FILE_NAME)
        self._audit_log = audit_log
        self._lock = threading.RLock()
        self._fernet: Fernet | None = None
        self._backend = "keyfile"

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Load (or create) the master key once."""
        self._fernet = Fernet(self._load_master_key())
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        """Drop the in-memory cipher (the key material stays in the backend)."""
        self._fernet = None
        self._set_state(ServiceState.STOPPED)

    @property
    def backend(self) -> str:
        """``keyring`` or ``keyfile`` (honest diagnostics, never the key)."""
        return self._backend

    # ------------------------------------------------------------ public ---

    def set(self, plugin_id: str, name: str, value: str) -> None:
        """Store (or replace) one encrypted secret."""
        self._validate_name(name)
        if not isinstance(value, str):
            msg = "A secret value must be a string"
            raise SecretsError(msg)
        with self._lock:
            try:
                items = self._read(plugin_id)
                items[name] = self._cipher().encrypt(value.encode("utf-8")).decode("ascii")
                self._write(plugin_id, items)
            except Exception:
                self._audit(plugin_id, "write", name, "failed")
                raise
            register_secret(value)
            self._audit(plugin_id, "write", name, "allowed")

    def get(self, plugin_id: str, name: str) -> str | None:
        """Read one secret, ``None`` when absent."""
        self._validate_name(name)
        with self._lock:
            token = self._read(plugin_id).get(name)
            if token is None:
                self._audit(plugin_id, "read", name, "missing")
                return None
            try:
                value = self._cipher().decrypt(token.encode("ascii")).decode("utf-8")
            except (InvalidToken, ValueError) as error:
                self._audit(plugin_id, "read", name, "failed")
                raise SecretsError(
                    f"The secret {name!r} of plugin {plugin_id!r} cannot be decrypted "
                    "(wrong or rotated master key)"
                ) from error
            register_secret(value)
            self._audit(plugin_id, "read", name, "allowed")
            return value

    def delete(self, plugin_id: str, name: str) -> bool:
        """Delete one secret; ``True`` when it existed."""
        self._validate_name(name)
        with self._lock:
            try:
                items = self._read(plugin_id)
                if name not in items:
                    self._audit(plugin_id, "delete", name, "missing")
                    return False
                del items[name]
                self._write(plugin_id, items)
            except Exception:
                self._audit(plugin_id, "delete", name, "failed")
                raise
            self._audit(plugin_id, "delete", name, "allowed")
            return True

    def rotate(self, plugin_id: str) -> int:
        """Re-encrypt every secret of one plugin under the current key.

        Returns the number of re-encrypted secrets. Useful after a manual
        key restore; the master-key rotation is :meth:`rotate_master_key`.
        """
        with self._lock:
            items = self._read(plugin_id)
            if not items:
                return 0
            try:
                plain = {
                    name: self._decrypt(plugin_id, name, token) for name, token in items.items()
                }
                self._write(
                    plugin_id,
                    {
                        name: self._cipher().encrypt(value.encode("utf-8")).decode("ascii")
                        for name, value in plain.items()
                    },
                )
            except Exception:
                self._audit(plugin_id, "rotate", "*", "failed")
                raise
            self._audit(plugin_id, "rotate", "*", "allowed")
            return len(plain)

    def rotate_master_key(self) -> int:
        """Generate a fresh master key and re-encrypt every plugin store.

        The old key is decrypted in memory, the new key is written to the
        **same** backend (keyring or key file), then every ``secrets.enc``
        is rewritten atomically. On any failure before the rewrite the old
        key stays in place.

        Returns:
            The number of secrets re-encrypted.
        """
        with self._lock:
            old = self._cipher()
            plain: dict[str, dict[str, str]] = {}
            for plugin_id in self._plugin_ids():
                items = self._read(plugin_id)
                plain[plugin_id] = {
                    name: self._decode(old, plugin_id, name, token) for name, token in items.items()
                }
            new_key = Fernet.generate_key()
            self._store_master_key(new_key)
            self._fernet = Fernet(new_key)
            total = 0
            for plugin_id, items in plain.items():
                if not items:
                    continue
                self._write(
                    plugin_id,
                    {
                        name: self._fernet.encrypt(value.encode("utf-8")).decode("ascii")
                        for name, value in items.items()
                    },
                )
                total += len(items)
                self._audit(plugin_id, "rotate_master_key", "*", "allowed")
            return total

    # ----------------------------------------------------------- internals ---

    @staticmethod
    def _validate_name(name: str) -> None:
        if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
            msg = (
                "A secret name must start with a letter or digit and contain only "
                "letters, digits, dots, dashes or underscores"
            )
            raise SecretsError(msg)

    def _cipher(self) -> Fernet:
        if self._fernet is None:
            # Tolerate use before start (tests, CLI helpers): lazy load.
            self._fernet = Fernet(self._load_master_key())
        return self._fernet

    def _decode(self, cipher: Fernet, plugin_id: str, name: str, token: str) -> str:
        try:
            return cipher.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError) as error:
            raise SecretsError(
                f"The secret {name!r} of plugin {plugin_id!r} cannot be decrypted "
                "(wrong or rotated master key)"
            ) from error

    def _decrypt(self, plugin_id: str, name: str, token: str) -> str:
        return self._decode(self._cipher(), plugin_id, name, token)

    def _audit(self, plugin_id: str, operation: str, name: str, result: str) -> None:
        """Append one access to the audit journal (never the value)."""
        audit = self._audit_log
        if audit is None:
            return
        actions = {
            "read": AuditAction.SECRET_READ,
            "write": AuditAction.SECRET_WRITTEN,
            "delete": AuditAction.SECRET_DELETED,
            "rotate": AuditAction.SECRET_ROTATED,
            "rotate_master_key": AuditAction.SECRET_ROTATED,
        }
        try:
            audit.append(
                principal=f"plugin:{plugin_id}",
                object=f"secret:{name}",
                action=actions.get(operation, AuditAction.SECRET_READ),
                result=result,
                details={"operation": operation},
            )
        except Exception:  # pragma: no cover - audit storage failure
            logger.exception("Cannot audit the secret access of plugin %r", plugin_id)

    def _load_master_key(self) -> bytes:
        key = self._keyring_get()
        if key is not None:
            self._backend = "keyring"
            return key
        self._backend = "keyfile"
        return self._keyfile_get()

    def _store_master_key(self, key: bytes) -> None:
        """Write the master key back to the backend currently in use."""
        if self._backend == "keyring" and _keyring is not None:
            try:
                _keyring.set_password(_KEYRING_SERVICE, _KEYRING_USERNAME, key.decode("ascii"))
                return
            except Exception as error:  # pragma: no cover - locked keyring
                raise SecretsError(
                    f"Cannot rotate the master key in the OS keyring: {error}"
                ) from error
        self._write_keyfile(key)

    def _keyring_get(self) -> bytes | None:
        if _keyring is None:
            return None
        try:
            stored: str | None = _keyring.get_password(_KEYRING_SERVICE, _KEYRING_USERNAME)
            if stored is None:
                generated = Fernet.generate_key()
                _keyring.set_password(
                    _KEYRING_SERVICE, _KEYRING_USERNAME, generated.decode("ascii")
                )
                return generated
            return stored.encode("ascii")
        except Exception:  # pragma: no cover - no backend / locked keyring
            logger.info("OS keyring unavailable: falling back to Core-encrypted files")
            return None

    def _keyfile_get(self) -> bytes:
        self._key_path.parent.mkdir(parents=True, exist_ok=True)
        if self._key_path.is_file():
            try:
                key = self._key_path.read_bytes().strip()
            except OSError as error:
                raise SecretsError(f"Cannot read the master key file: {error}") from error
            if key:
                return key
        key = Fernet.generate_key()
        self._write_keyfile(key)
        return key

    def _write_keyfile(self, key: bytes) -> None:
        self._key_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(
                self._key_path,
                os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                0o600,
            )
            with os.fdopen(fd, "wb") as stream:
                stream.write(key)
            os.chmod(self._key_path, 0o600)
        except OSError as error:
            raise SecretsError(f"Cannot write the master key file: {error}") from error

    def _secrets_path(self, plugin_id: str) -> Path:
        return self._storage.provision(plugin_id).secrets_path

    def _plugin_ids(self) -> list[str]:
        """Plugin ids with an existing store (rotation enumeration)."""
        plugins_dir = self._storage.paths.plugins_data_dir
        if not plugins_dir.is_dir():
            return []
        return sorted(
            entry.name
            for entry in plugins_dir.iterdir()
            if entry.is_dir() and (entry / "secrets.enc").is_file()
        )

    def _read(self, plugin_id: str) -> dict[str, str]:
        path = self._secrets_path(plugin_id)
        if not path.is_file():
            return {}
        try:
            payload: Any = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise SecretsError(
                f"The secret store of plugin {plugin_id!r} is unreadable: {error}"
            ) from error
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), dict):
            raise SecretsError(f"The secret store of plugin {plugin_id!r} is malformed")
        version = payload.get("version", _FILE_VERSION)
        if version != _FILE_VERSION:
            raise SecretsError(
                f"The secret store of plugin {plugin_id!r} uses an unsupported format "
                f"version {version!r}"
            )
        return {str(key): str(value) for key, value in payload["items"].items()}

    def _write(self, plugin_id: str, items: dict[str, str]) -> None:
        path = self._secrets_path(plugin_id)
        payload = json.dumps({"version": _FILE_VERSION, "items": items}, sort_keys=True)
        temporary = path.with_name(f"{path.name}.tmp")
        try:
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(payload)
            os.replace(temporary, path)
            os.chmod(path, 0o600)
        except OSError as error:
            raise SecretsError(
                f"The secret store of plugin {plugin_id!r} cannot be written: {error}"
            ) from error
        finally:
            if temporary.exists():
                temporary.unlink(missing_ok=True)
