"""ConfigurationManager (prompt 01-04, arch. 03 §1 ``IConfigurationManager``,
arch. 15 §2, DEC-P06).

Responsibility (CORE-001): load, validate, serve and react to changes of the
configuration (global and per-plugin). It stores **no** application data
(that is the StorageManager's role, 01-06) and writes **never** to the
configuration files at v1 (CFG-003; editing via the UI arrives in phase 04).

Global configuration (``<orbit-home>/config/orbit.toml``):

- **Merge layers**: schema defaults < ``orbit.toml`` < overrides. The merge is
  explicit and journalised at debug level (which layer brought which keys).
- **CFG-001 (blocking at startup)**: an absent file starts with the schema
  defaults (the configuration is optional); a present-but-invalid file (TOML
  syntax, unknown field, out-of-range value, unsupported schema version) is a
  startup blocker: :class:`ConfigurationValidationError` lists every violation
  (path, value, rule) and subclasses the bootstrap's startup error.
- **CFG-002 (hot change)**: the file is watched (polling + anti-rebounce,
  see :mod:`orbit.core.config.watch`). Each stabilised change is revalidated:
  a valid change replaces the active configuration and publishes
  ``core.config.changed`` on the EventBus (payload: changed paths with
  old/new values); an invalid change keeps the previous configuration active,
  journals the error and publishes ``core.config.invalid``. The invalid file
  is never rewritten by the Core.

Subscription API (arch. 03 §1): ``subscribe(scope, callback)`` with
``scope`` equal to ``"global"`` or a section name (``server``, ``plugins``,
``events``, ``logs`` at v1). Callbacks receive the new
:class:`~orbit.core.config.schema.OrbitConfig` **after** the event is
published; a failing callback is isolated (journaled, others still called).

Per-plugin configuration (mechanism only — the SDK integration ``ctx.config``
lands in phase 03, arch. 15 §2.3): :meth:`ConfigurationManager.get_plugin_config`
resolves and validates ``data/plugins/<id>/config.toml`` with the same merge
layers (plugin defaults < plugin file < global ``plugins.overrides.<id>``,
Core-reserved override keys excluded) against the pydantic model supplied by
the plugin.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import stat
import tempfile
import threading
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, TypeVar

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ValidationError

from orbit.core.config.errors import (
    ConfigurationConflictError,
    ConfigurationError,
    ConfigurationNotLoadedError,
    ConfigurationReadError,
    ConfigurationValidationError,
    ConfigurationWriteError,
    ConfigViolation,
    violation_from_pydantic_error,
)
from orbit.core.config.schema import (
    CONFIG_SECTIONS,
    ORBIT_CONFIG_SCHEMA_VERSION,
    SCOPE_GLOBAL,
    OrbitConfig,
    deep_merge,
)
from orbit.core.config.watch import (
    DEFAULT_DEBOUNCE_SECONDS,
    DEFAULT_POLL_INTERVAL_SECONDS,
    ConfigFileWatcher,
)
from orbit.core.config.writer import dump_toml
from orbit.core.events.bus import EventBus
from orbit.core.events.model import ConfigChange
from orbit.core.paths import OrbitPaths
from orbit.core.services import Service

logger = logging.getLogger("orbit.core.config")

#: Valid plugin identifiers (arch. 05 §3).
_PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")

#: Name of the global configuration file inside ``<orbit-home>/config/``.
ORBIT_CONFIG_FILE_NAME = "orbit.toml"

#: Core-reserved keys of ``[plugins.overrides.<id>]``: they configure Core
#: plugin-management behaviour and never reach the plugin's own configuration.
#: The ``*_timeout_seconds`` keys drive the LifecycleManager timeouts of
#: prompt 02-04 (arch. 06 §4).
RESERVED_OVERRIDE_KEYS: frozenset[str] = frozenset(
    {
        "auto_activate",
        "initialize_timeout_seconds",
        "start_timeout_seconds",
        "pause_timeout_seconds",
        "resume_timeout_seconds",
        "stop_timeout_seconds",
    }
)

#: Bounds of an editable plugin configuration (15-10, 15-01 §6.4).
MAX_PLUGIN_CONFIG_FILE_BYTES = 1024 * 1024
MAX_PLUGIN_CONFIG_PATCH_BYTES = 32 * 1024
MAX_PLUGIN_CONFIG_PATCH_KEYS = 32
MAX_PLUGIN_CONFIG_PATCH_DEPTH = 8
MAX_PLUGIN_CONFIG_PATCH_NODES = 512

#: Placeholder returned instead of a secret value (never its length).
CONFIG_SECRET_MASK = "***"

#: Key names considered secret regardless of the plugin schema.
_SECRET_KEY_RE = re.compile(r"(password|secret|token|api_key|private_key)", re.IGNORECASE)

_TConfig = TypeVar("_TConfig", bound=BaseModel)

ConfigCallback = Callable[[OrbitConfig], None]
PluginConfigCallback = Callable[[dict[str, Any]], None]
Unsubscribe = Callable[[], None]


class ConfigurationManager(Service):
    """Loader/validator/watcher of the Orbit configuration, registry service."""

    def __init__(
        self,
        paths: OrbitPaths,
        *,
        overrides: Mapping[str, Any] | None = None,
        event_bus: EventBus | None = None,
        poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
        debounce_seconds: float = DEFAULT_DEBOUNCE_SECONDS,
    ) -> None:
        super().__init__(name="configuration_manager", dependencies=("event_bus",))
        self._paths = paths
        self._overrides: dict[str, Any] = dict(overrides) if overrides else {}
        self._event_bus = event_bus
        self._config: OrbitConfig | None = None
        self._watcher: ConfigFileWatcher | None = None
        self._poll_interval = poll_interval_seconds
        self._debounce = debounce_seconds
        self._subscribers: list[tuple[str, ConfigCallback]] = []
        # 15-10: one lock serialises read-validate-write of every plugin
        # configuration, so two saves carrying the same revision cannot both
        # win. Listeners are the live SDK config providers of this process.
        self._plugin_lock = threading.RLock()
        self._plugin_listeners: dict[str, list[PluginConfigCallback]] = {}
        self._audit_log: Any | None = None

    # -------------------------------------------------------------- paths ---

    @property
    def config_path(self) -> Path:
        """Path of the global configuration file (never written by the Core)."""
        return self._paths.home / "config" / ORBIT_CONFIG_FILE_NAME

    def plugin_config_path(self, plugin_id: str) -> Path:
        """Path of ``<plugin_id>``'s configuration file (arch. 15 §1)."""
        _validate_plugin_id(plugin_id)
        return self._paths.home / "data" / "plugins" / plugin_id / "config.toml"

    # ----------------------------------------------------------- loading ---

    def load(self) -> OrbitConfig:
        """Load, merge and validate the global configuration (CFG-001).

        Idempotent until the file changes; called once by the bootstrap
        **before** any component is constructed, so that no component can
        read an unvalidated configuration (prompt 01-04 §5.7).

        Raises:
            ConfigurationReadError: If the file exists but cannot be read.
            ConfigurationValidationError: If the file is invalid (blocking).
        """
        loaded = self._read_and_validate(self.config_path, source=self.config_path.name)
        merged = self._apply_overrides(loaded, self._overrides, "overrides")
        self._config = merged
        logger.debug(
            "Configuration loaded and validated (schema v%d) from %s",
            merged.schema_version,
            self.config_path,
        )
        return merged

    @property
    def config(self) -> OrbitConfig:
        """The active, validated configuration.

        Raises:
            ConfigurationNotLoadedError: If :meth:`load` has not run yet.
        """
        if self._config is None:
            msg = "The configuration has not been loaded yet (call load() first)"
            raise ConfigurationNotLoadedError(msg)
        return self._config

    #: Arch. 03 §1 contract alias for :attr:`config`.
    def get_global(self) -> OrbitConfig:
        """Return the active global configuration (arch. 03 §1)."""
        return self.config

    def set_event_bus(self, event_bus: EventBus) -> None:
        """Attach the event bus used to publish configuration events.

        The bootstrap wires this after constructing the bus, whose buffer
        size itself comes from the configuration.
        """
        self._event_bus = event_bus

    # ------------------------------------------------------- merge layers ---

    def _read_and_validate(self, path: Path, *, source: str) -> OrbitConfig:
        raw = self._read_toml(path, source=source)
        if raw is None:
            return OrbitConfig()  # absent file: schema defaults (CFG-001)
        return self._validate_mapping(raw, source=source)

    def _read_toml(self, path: Path, *, source: str) -> dict[str, Any] | None:
        """Read and parse a TOML file; ``None`` when it does not exist.

        Raises:
            ConfigurationReadError: On unreadable file (permissions, ...).
            ConfigurationValidationError: On TOML syntax error (CFG-001).
        """
        try:
            with path.open("rb") as handle:
                return tomllib.load(handle)
        except FileNotFoundError:
            return None
        except PermissionError as exc:
            msg = f"Cannot read the configuration file {path}: {exc}"
            raise ConfigurationReadError(msg) from exc
        except OSError as exc:
            msg = f"Cannot read the configuration file {path}: {exc}"
            raise ConfigurationReadError(msg) from exc
        except tomllib.TOMLDecodeError as exc:
            raise ConfigurationValidationError(
                source,
                [
                    ConfigViolation(
                        path="<file>",
                        value="",
                        rule="toml-syntax",
                        message=f"Invalid TOML syntax: {exc}",
                    )
                ],
            ) from exc

    def _validate_mapping(self, raw: Mapping[str, Any], *, source: str) -> OrbitConfig:
        """Validate a raw mapping against the versioned schema (CFG-001)."""
        declared_version = raw.get("schema_version", ORBIT_CONFIG_SCHEMA_VERSION)
        if declared_version != ORBIT_CONFIG_SCHEMA_VERSION:
            raise ConfigurationValidationError(
                source,
                [
                    ConfigViolation(
                        path="schema_version",
                        value=repr(declared_version),
                        rule="unsupported-schema-version",
                        message=f"Unsupported configuration schema version {declared_version!r}; "
                        f"this Core supports v{ORBIT_CONFIG_SCHEMA_VERSION} (breaking "
                        "changes require a new schema version)",
                    )
                ],
            )
        try:
            return OrbitConfig.model_validate(raw)
        except ValidationError as error:
            raise violation_from_pydantic_error(source, error) from error

    def _apply_overrides(
        self, config: OrbitConfig, overrides: Mapping[str, Any], source: str
    ) -> OrbitConfig:
        """Apply the overrides layer (defaults < file < overrides) and journal it."""
        if not overrides:
            return config
        merged_raw = deep_merge(config.model_dump(mode="json"), dict(overrides))
        try:
            merged = OrbitConfig.model_validate(merged_raw)
        except ValidationError as error:
            raise violation_from_pydantic_error(source, error) from error
        logger.debug(
            "Configuration merge (defaults < file < overrides %s): override keys applied: %s",
            source,
            ", ".join(sorted(overrides)) or "<none>",
        )
        return merged

    # -------------------------------------------------------- hot reload ---

    async def start(self) -> None:
        """Start the hot-change watcher (the config itself is already loaded).

        Raises:
            ConfigurationNotLoadedError: If :meth:`load` has not been called.
        """
        _ = self.config  # explicit not-loaded failure before any watcher starts
        self._watcher = ConfigFileWatcher(
            self.config_path,
            self._on_file_changed,
            poll_interval_seconds=self._poll_interval,
            debounce_seconds=self._debounce,
        )
        await self._watcher.start()
        logger.info(
            "Configuration manager started (schema v%d, watching %s)",
            self._config.schema_version if self._config else ORBIT_CONFIG_SCHEMA_VERSION,
            self.config_path,
        )

    async def stop(self) -> None:
        """Stop the watcher and drop the subscriptions."""
        if self._watcher is not None:
            await self._watcher.stop()
            self._watcher = None
        self._subscribers.clear()

    def reload(self) -> None:
        """Re-read, revalidate and (if valid) activate the global configuration.

        Public entry point used by the watcher callback (CFG-002 semantics)
        and available for explicit revalidation.
        """
        self._on_file_changed()

    def _on_file_changed(self) -> None:
        """Revalidate the file after a stabilised change (CFG-001/CFG-002)."""
        try:
            candidate = self._read_and_validate(self.config_path, source=self.config_path.name)
            candidate = self._apply_overrides(candidate, self._overrides, "overrides")
        except ConfigurationError as error:
            # CFG-002: keep the previous configuration active, journal and
            # notify; the invalid file is never rewritten by the Core.
            logger.error(
                "Configuration revalidation failed after change of %s; the previous "
                "configuration stays active (CFG-002): %s",
                self.config_path,
                error,
            )
            self._publish_invalid(source=self.config_path.name, error=error)
            return
        previous = self._config
        changes = _diff_config(previous, candidate)
        self._config = candidate
        if not changes:
            logger.debug("Configuration change produced no value difference; nothing published")
            return
        logger.info(
            "Configuration changed at runtime: %d key(s) updated (%s)",
            len(changes),
            ", ".join(change.path for change in changes),
        )
        self._publish_changed(changes)
        self._notify_subscribers(changes, candidate)

    def _publish_changed(self, changes: list[ConfigChange]) -> None:
        bus = self._event_bus
        if bus is None:
            logger.debug("No event bus attached; skipping core.config.changed publication")
            return
        try:
            bus.publish(
                "core.config.changed",
                {
                    "changed_keys": [change.path for change in changes],
                    "changes": [change.model_dump(mode="json") for change in changes],
                },
                producer=bus.create_producer("core.configuration_manager"),
            )
        except Exception:
            logger.exception("Failed to publish core.config.changed")

    def _publish_invalid(self, *, source: str, error: ConfigurationError) -> None:
        bus = self._event_bus
        violations = (
            [str(violation) for violation in error.violations]
            if isinstance(error, ConfigurationValidationError)
            else [str(error)]
        )
        if bus is None:
            logger.debug("No event bus attached; skipping core.config.invalid publication")
            return
        try:
            bus.publish(
                "core.config.invalid",
                {"source": source, "violations": violations},
                producer=bus.create_producer("core.configuration_manager"),
            )
        except Exception:
            logger.exception("Failed to publish core.config.invalid")

    # ------------------------------------------------------ subscription ---

    def subscribe(self, scope: str, callback: ConfigCallback) -> Unsubscribe:
        """Subscribe ``callback`` to a configuration scope (arch. 03 §1).

        Args:
            scope: ``"global"`` or a section name (``server``, ``plugins``,
                ``events``, ``logs`` at v1). A callback is invoked when a
                change touches its section (global callbacks always are).
            callback: Called with the new :class:`OrbitConfig` after the
                ``core.config.changed`` event is published.

        Returns:
            An idempotent unsubscription callable.

        Raises:
            ValueError: If the scope is unknown.
        """
        _validate_scope(scope)
        _ = self.config  # subscribing before a validated config exists is an error
        entry = (scope, callback)
        self._subscribers.append(entry)

        def unsubscribe() -> None:
            try:
                self._subscribers.remove(entry)
            except ValueError:
                return  # idempotent

        return unsubscribe

    def _notify_subscribers(self, changes: list[ConfigChange], config: OrbitConfig) -> None:
        touched = {change.path.split(".", 1)[0] for change in changes}
        for scope, callback in list(self._subscribers):
            if scope != SCOPE_GLOBAL and scope not in touched:
                continue
            try:
                callback(config)
            except Exception:
                logger.exception(
                    "Configuration subscriber (scope %r) failed; other subscribers are unaffected",
                    scope,
                )

    # -------------------------------------------------- plugin configuration ---

    def get_plugin_config(
        self,
        plugin_id: str,
        model: type[_TConfig],
        *,
        defaults: Mapping[str, Any] | None = None,
    ) -> _TConfig:
        """Resolve and validate the configuration of one plugin (arch. 15 §2).

        Merge layers: plugin ``defaults`` < ``data/plugins/<id>/config.toml``
        < global ``plugins.overrides.<id>`` (Core-reserved keys excluded).
        The result is validated by the pydantic model supplied by the plugin
        (phase 03 wires this through ``ctx.config``; the mechanism only lives
        here).

        Args:
            plugin_id: Immutable plugin identifier (arch. 05 §3).
            model: Pydantic model of the plugin configuration (``extra``
                should be ``"forbid"`` so unknown fields are violations).
            defaults: Plugin-provided defaults (manifest ``config.defaults``).

        Returns:
            The validated configuration instance of ``model``.

        Raises:
            ConfigurationReadError: If the file exists but cannot be read.
            ConfigurationValidationError: On syntax error, unknown field or
                invalid value (the plugin then loads in config failure,
                arch. 15 §2.2 — handled by the plugin system in phase 02).
        """
        _validate_plugin_id(plugin_id)
        path = self.plugin_config_path(plugin_id)
        file_raw = self._read_toml(path, source=f"plugins/{plugin_id}/config.toml")
        override_raw = self._plugin_override_raw(plugin_id)
        layers: dict[str, Any] = {}
        if defaults:
            layers = deep_merge(layers, dict(defaults))
        if file_raw is not None:
            layers = deep_merge(layers, file_raw)
        if override_raw:
            layers = deep_merge(layers, override_raw)
        logger.debug(
            "Plugin configuration merge for %s (defaults < file < overrides): "
            "defaults keys=%s, file keys=%s, override keys=%s",
            plugin_id,
            sorted(defaults) if defaults else "<none>",
            sorted(file_raw) if file_raw else "<absent file>",
            sorted(override_raw) if override_raw else "<none>",
        )
        try:
            return model.model_validate(layers)
        except ValidationError as error:
            raise violation_from_pydantic_error(
                f"plugins/{plugin_id}/config.toml", error
            ) from error

    def _plugin_override_raw(self, plugin_id: str) -> dict[str, Any]:
        """Global override entries for ``plugin_id``, minus Core-reserved keys."""
        config = self.config
        override = config.plugins.overrides.get(plugin_id)
        if override is None:
            return {}
        raw = override.model_dump(mode="json", exclude_none=True)
        return {key: value for key, value in raw.items() if key not in RESERVED_OVERRIDE_KEYS}

    # ------------------------------------------------ plugin config editing ---

    def set_audit_log(self, audit_log: Any) -> None:
        """Attach the append-only audit journal used by configuration saves."""
        self._audit_log = audit_log

    def subscribe_plugin_config(
        self, plugin_id: str, callback: PluginConfigCallback
    ) -> Unsubscribe:
        """Subscribe to validated saves of one plugin configuration.

        The callback receives the new effective configuration **after** a
        successful save (hot reload, CFG-002). It is the live SDK provider's
        hook; external file edits are still observed by its own watcher.
        """
        entry = callback
        self._plugin_listeners.setdefault(plugin_id, []).append(entry)

        def unsubscribe() -> None:
            listeners = self._plugin_listeners.get(plugin_id)
            if not listeners:
                return
            with contextlib.suppress(ValueError):
                listeners.remove(entry)
            if not listeners:
                self._plugin_listeners.pop(plugin_id, None)

        return unsubscribe

    def effective_plugin_config(
        self,
        plugin_id: str,
        *,
        schema: Mapping[str, Any] | None = None,
        defaults: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return the validated effective configuration (defaults < file <
        overrides), as the save path sees it."""
        _validate_plugin_id(plugin_id)
        file_raw = self._read_toml(
            self.plugin_config_path(plugin_id), source=f"plugins/{plugin_id}/config.toml"
        )
        layers: dict[str, Any] = {}
        if defaults:
            layers = deep_merge(layers, dict(defaults))
        if file_raw:
            layers = deep_merge(layers, file_raw)
        override_raw = self._plugin_override_raw(plugin_id)
        if override_raw:
            layers = deep_merge(layers, override_raw)
        self._validate_plugin_layers(plugin_id, layers, schema)
        return layers

    def plugin_config_revision(
        self,
        plugin_id: str,
        *,
        schema: Mapping[str, Any] | None = None,
        defaults: Mapping[str, Any] | None = None,
    ) -> str:
        """SHA-256 hex digest (64 chars) of the effective configuration."""
        return plugin_config_revision(
            self.effective_plugin_config(plugin_id, schema=schema, defaults=defaults)
        )

    def save_plugin_config(
        self,
        plugin_id: str,
        patch: Mapping[str, Any],
        *,
        principal: str,
        schema: Mapping[str, Any] | None = None,
        defaults: Mapping[str, Any] | None = None,
        if_revision: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate and atomically write a patch of one plugin configuration.

        Merge order is **unchanged** (defaults < plugin file < global
        overrides): the patch is merged into the plugin file only, then the
        effective configuration is validated against the plugin JSON schema
        before anything is written. ``if_revision`` implements optimistic
        concurrency: it must equal the current effective revision, otherwise
        :class:`ConfigurationConflictError` is raised and nothing is written.

        Returns:
            ``{"revision": str, "config": dict (masked), "changed": [paths]}``.

        Raises:
            ConfigurationConflictError: Stale ``if_revision`` (mapped 409).
            ConfigurationValidationError: Invalid patch or resulting config.
            ConfigurationWriteError: The atomic write failed (file intact).
        """
        _validate_plugin_id(plugin_id)
        if principal.startswith("plugin:"):
            caller = principal[len("plugin:") :]
            if caller != plugin_id:
                msg = (
                    f"Plugin {caller!r} cannot edit the configuration of plugin "
                    f"{plugin_id!r}: a plugin only edits its own configuration"
                )
                raise PermissionError(msg)
        path = self.plugin_config_path(plugin_id)
        changed_keys = sorted(str(key) for key in patch)
        try:
            patch_raw = _validate_patch(patch)
            with self._plugin_lock:
                file_raw = self._read_toml(path, source=f"plugins/{plugin_id}/config.toml") or {}
                override_raw = self._plugin_override_raw(plugin_id)
                before = _merge_layers(defaults, file_raw, override_raw)
                self._validate_plugin_layers(plugin_id, before, schema)
                revision = plugin_config_revision(before)
                if if_revision is not None and if_revision != revision:
                    raise ConfigurationConflictError(
                        plugin_id, expected=if_revision, current=revision
                    )
                reserved = sorted(set(patch_raw) & RESERVED_OVERRIDE_KEYS)
                if reserved:
                    raise ConfigurationValidationError(
                        f"plugins/{plugin_id}/config.toml",
                        [
                            ConfigViolation(
                                path=key,
                                value="<redacted>",
                                rule="core-reserved-key",
                                message="This key is reserved to the Core plugin management",
                            )
                            for key in reserved
                        ],
                    )
                candidate_file = deep_merge(file_raw, patch_raw)
                after = _merge_layers(defaults, candidate_file, override_raw)
                self._validate_plugin_layers(plugin_id, after, schema)
                text = dump_toml(candidate_file)
                if len(text.encode("utf-8")) > MAX_PLUGIN_CONFIG_FILE_BYTES:
                    raise ConfigurationValidationError(
                        f"plugins/{plugin_id}/config.toml",
                        [
                            ConfigViolation(
                                path="<file>",
                                value="<too large>",
                                rule="max-file-size",
                                message=(
                                    "The resulting configuration file would exceed "
                                    f"{MAX_PLUGIN_CONFIG_FILE_BYTES} bytes"
                                ),
                            )
                        ],
                    )
                if candidate_file != file_raw:
                    _write_atomic(
                        path,
                        text,
                        contains_secrets=_contains_secret(candidate_file, schema),
                    )
                changed = [change.path for change in _diff_mappings(before, after)]
                new_revision = plugin_config_revision(after)
                if changed:
                    self._notify_plugin_config(plugin_id, after)
                    self._publish_plugin_config_changed(plugin_id, changed)
                self._audit_plugin_config(
                    principal,
                    plugin_id,
                    keys=changed_keys,
                    result="committed",
                    request_id=request_id,
                )
                return {
                    "revision": new_revision,
                    "config": redact_plugin_config(after, schema),
                    "changed": changed,
                }
        except (ConfigurationValidationError, ConfigurationConflictError, PermissionError):
            self._audit_plugin_config(
                principal,
                plugin_id,
                keys=changed_keys,
                result="denied",
                request_id=request_id,
            )
            raise
        except OSError:
            self._audit_plugin_config(
                principal,
                plugin_id,
                keys=changed_keys,
                result="failed",
                request_id=request_id,
            )
            raise

    def _validate_plugin_layers(
        self,
        plugin_id: str,
        layers: Mapping[str, Any],
        schema: Mapping[str, Any] | None,
    ) -> None:
        """Validate the effective configuration against the plugin schema."""
        if schema is None:
            return
        validator = Draft202012Validator(dict(schema))
        errors = sorted(validator.iter_errors(dict(layers)), key=lambda error: list(error.path))
        if not errors:
            return
        violations: list[ConfigViolation] = []
        for error in errors:
            path = ".".join(str(part) for part in error.absolute_path) or "<root>"
            secret = _path_is_secret(path, schema)
            violations.append(
                ConfigViolation(
                    path=path,
                    value=CONFIG_SECRET_MASK if secret else _short_repr(error.instance),
                    rule=str(error.validator or "schema"),
                    message=(
                        "The value does not satisfy the schema." if secret else str(error.message)
                    ),
                )
            )
        raise ConfigurationValidationError(f"plugins/{plugin_id}/config.toml", violations)

    def _notify_plugin_config(self, plugin_id: str, config: dict[str, Any]) -> None:
        for callback in list(self._plugin_listeners.get(plugin_id, ())):
            try:
                callback(dict(config))
            except Exception:
                logger.exception(
                    "Plugin configuration listener for %r failed; others are unaffected",
                    plugin_id,
                )

    def _publish_plugin_config_changed(self, plugin_id: str, changed: list[str]) -> None:
        bus = self._event_bus
        if bus is None:
            return
        try:
            bus.publish(
                f"plugin.{plugin_id}.config.changed",
                {"plugin_id": plugin_id, "changed_keys": changed},
                producer=bus.create_producer("core.configuration_manager"),
            )
        except Exception:
            logger.exception("Failed to publish plugin.%s.config.changed", plugin_id)

    def _audit_plugin_config(
        self,
        principal: str,
        plugin_id: str,
        *,
        keys: list[str],
        result: str,
        request_id: str | None,
    ) -> None:
        audit = self._audit_log
        if audit is None:
            return
        try:
            audit.append(
                principal=principal,
                object=f"config:{plugin_id}",
                action="config.save",
                result=result,
                request_id=request_id,
                # Keys only: a value (secret or not) never reaches the journal.
                details={"plugin_id": plugin_id, "keys": keys},
            )
        except Exception:
            logger.exception("Failed to audit the configuration save of %r", plugin_id)


# ------------------------------------------------------------------ helpers ---


def _validate_plugin_id(plugin_id: str) -> None:
    if not _PLUGIN_ID_RE.fullmatch(plugin_id):
        msg = (
            f"Invalid plugin id {plugin_id!r}: must match "
            r"^[a-z][a-z0-9-]{0,62}$ (arch. 05 §3)"
        )
        raise ValueError(msg)


def _validate_scope(scope: str) -> None:
    if scope != SCOPE_GLOBAL and scope not in CONFIG_SECTIONS:
        msg = (
            f"Unknown configuration scope {scope!r}: expected {SCOPE_GLOBAL!r} "
            f"or one of {', '.join(CONFIG_SECTIONS)}"
        )
        raise ValueError(msg)


def _diff_config(previous: OrbitConfig | None, candidate: OrbitConfig) -> list[ConfigChange]:
    """Diff two configurations into a flat list of changed dotted paths.

    Nested dicts are walked recursively; lists and scalars are compared
    wholesale. ``old`` is ``None`` for keys absent from the previous
    configuration and ``new`` is ``None`` for removed keys.
    """
    if previous is None:
        return []
    old_dump = previous.model_dump(mode="json")
    new_dump = candidate.model_dump(mode="json")
    changes: list[ConfigChange] = []

    def walk(old: dict[str, Any], new: dict[str, Any], prefix: str) -> None:
        for key in sorted(set(old) | set(new)):
            path = f"{prefix}.{key}" if prefix else key
            old_value = old.get(key)
            new_value = new.get(key)
            if isinstance(old_value, dict) and isinstance(new_value, dict):
                walk(old_value, new_value, path)
            elif old_value != new_value:
                changes.append(ConfigChange(path=path, old=old_value, new=new_value))

    walk(old_dump, new_dump, "")
    return changes


# ------------------------------------------- 15-10 plugin config helpers ---


def plugin_config_revision(config: Mapping[str, Any]) -> str:
    """SHA-256 hex digest of a configuration (canonical JSON, key order fixed)."""
    canonical = json.dumps(
        config, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def redact_plugin_config(
    config: Mapping[str, Any], schema: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Recursively mask secrets: schema ``writeOnly``/``format=password`` and
    key names ``password|secret|token|api_key|private_key`` (case-insensitive).

    The mask is always :data:`CONFIG_SECRET_MASK`: neither the value nor its
    length can be inferred.
    """
    redacted = _redact_node(dict(config), dict(schema or {}), depth=0)
    return redacted if isinstance(redacted, dict) else {}


def select_plugin_config_paths(config: Mapping[str, Any], keys: list[str] | None) -> dict[str, Any]:
    """Project the requested dotted paths (already bounded by the caller)."""
    if keys is None:
        return dict(config)
    selected: dict[str, Any] = {}
    for dotted in keys:
        segments = dotted.split(".")
        value: Any = config
        for segment in segments:
            if not isinstance(value, Mapping) or segment not in value:
                value = _MISSING
                break
            value = value[segment]
        if value is _MISSING:
            continue
        node = selected
        for segment in segments[:-1]:
            child = node.get(segment)
            if not isinstance(child, dict):
                child = {}
                node[segment] = child
            node = child
        node[segments[-1]] = value
    return selected


_MISSING = object()


def _merge_layers(
    defaults: Mapping[str, Any] | None,
    file_raw: Mapping[str, Any],
    overrides: Mapping[str, Any],
) -> dict[str, Any]:
    layers: dict[str, Any] = {}
    if defaults:
        layers = deep_merge(layers, dict(defaults))
    if file_raw:
        layers = deep_merge(layers, dict(file_raw))
    if overrides:
        layers = deep_merge(layers, dict(overrides))
    return layers


def _validate_patch(patch: Mapping[str, Any]) -> dict[str, Any]:
    """Enforce the shape and bounds of a client-supplied patch (15-10 §6)."""
    if not isinstance(patch, Mapping):
        raise _patch_error("<root>", "A configuration patch must be an object")
    nodes = 0

    def walk(value: Any, path: str, depth: int) -> Any:
        nonlocal nodes
        nodes += 1
        if depth > MAX_PLUGIN_CONFIG_PATCH_DEPTH:
            raise _patch_error(path, "The patch is nested too deeply")
        if nodes > MAX_PLUGIN_CONFIG_PATCH_NODES:
            raise _patch_error(path, "The patch has too many entries")
        if value is None:
            raise _patch_error(path, "TOML cannot represent null")
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            if isinstance(value, float) and value != value:  # NaN
                raise _patch_error(path, "NaN is not a valid configuration value")
            return value
        if isinstance(value, str):
            return value
        if isinstance(value, Mapping):
            result: dict[str, Any] = {}
            for key, item in value.items():
                if not isinstance(key, str) or not key:
                    raise _patch_error(path, "Every key must be a non-empty string")
                result[key] = walk(item, f"{path}.{key}" if path else key, depth + 1)
            return result
        if isinstance(value, list):
            rendered = []
            for index, item in enumerate(value):
                if isinstance(item, Mapping):
                    raise _patch_error(
                        f"{path}[{index}]",
                        "Arrays of objects are not representable by the TOML writer",
                    )
                rendered.append(walk(item, f"{path}[{index}]", depth + 1))
            return rendered
        raise _patch_error(path, f"Unsupported value type {type(value).__name__}")

    validated = walk(dict(patch), "", 0)
    if len(validated) > MAX_PLUGIN_CONFIG_PATCH_KEYS:
        raise _patch_error(
            "<root>",
            f"The patch has more than {MAX_PLUGIN_CONFIG_PATCH_KEYS} top-level keys",
        )
    size = len(json.dumps(validated, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    if size > MAX_PLUGIN_CONFIG_PATCH_BYTES:
        raise _patch_error("<root>", f"The patch exceeds {MAX_PLUGIN_CONFIG_PATCH_BYTES} bytes")
    return dict(validated)


def _patch_error(path: str, message: str) -> ConfigurationValidationError:
    return ConfigurationValidationError(
        "plugins/<id>/config.toml",
        [
            ConfigViolation(
                path=path or "<root>",
                value="<invalid>",
                rule="invalid-patch",
                message=message,
            )
        ],
    )


def _schema_property(schema: Mapping[str, Any], key: str) -> dict[str, Any]:
    properties = schema.get("properties")
    if isinstance(properties, Mapping):
        child = properties.get(key)
        if isinstance(child, Mapping):
            return dict(child)
    return {}


def _is_secret_key(key: str, property_schema: Mapping[str, Any]) -> bool:
    if _SECRET_KEY_RE.search(key):
        return True
    if property_schema.get("writeOnly") is True:
        return True
    return property_schema.get("format") == "password"


def _redact_node(value: Any, schema: Mapping[str, Any], *, depth: int) -> Any:
    if depth > 16:
        return CONFIG_SECRET_MASK
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            child = _schema_property(schema, str(key))
            if _is_secret_key(str(key), child):
                result[str(key)] = CONFIG_SECRET_MASK
            else:
                result[str(key)] = _redact_node(item, child, depth=depth + 1)
        return result
    if isinstance(value, list):
        items = schema.get("items")
        item_schema = dict(items) if isinstance(items, Mapping) else {}
        return [_redact_node(item, item_schema, depth=depth + 1) for item in value]
    return value


def _contains_secret(value: Any, schema: Mapping[str, Any] | None) -> bool:
    if isinstance(value, Mapping):
        for key, item in value.items():
            child = _schema_property(dict(schema or {}), str(key))
            if _is_secret_key(str(key), child):
                return True
            if _contains_secret(item, child):
                return True
        return False
    if isinstance(value, list):
        return any(_contains_secret(item, schema) for item in value)
    return False


def _path_is_secret(path: str, schema: Mapping[str, Any]) -> bool:
    node: Mapping[str, Any] = schema
    for segment in path.split("."):
        if segment.isdigit():
            items = node.get("items")
            node = items if isinstance(items, Mapping) else {}
            continue
        child = _schema_property(node, segment)
        if _is_secret_key(segment, child):
            return True
        node = child
    return False


def _short_repr(value: Any) -> str:
    rendered = repr(value)
    return rendered if len(rendered) <= 80 else f"{rendered[:77]}..."


def _write_atomic(path: Path, text: str, *, contains_secrets: bool) -> None:
    """Write ``text`` through a same-directory temporary file, fsync, replace.

    The original file is never truncated: on any failure the temporary file is
    removed and the previous bytes stay intact.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        mode = 0o600
        if path.exists() and not contains_secrets:
            mode = stat.S_IMODE(path.stat().st_mode)
        descriptor, temporary = tempfile.mkstemp(
            dir=path.parent, prefix=".orbit-plugin-config-", suffix=".tmp"
        )
    except OSError as exc:
        msg = f"Cannot prepare the plugin configuration file {path}: {exc}"
        raise ConfigurationWriteError(msg) from exc
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except OSError as exc:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        msg = f"Cannot write the plugin configuration file {path}: {exc}"
        raise ConfigurationWriteError(msg) from exc


def _diff_mappings(previous: Mapping[str, Any], candidate: Mapping[str, Any]) -> list[ConfigChange]:
    """One :class:`ConfigChange` per changed dotted path (values kept internal)."""
    changes: list[ConfigChange] = []

    def walk(old: Mapping[str, Any], new: Mapping[str, Any], prefix: str) -> None:
        for key in sorted(set(old) | set(new)):
            path = f"{prefix}.{key}" if prefix else key
            old_value, new_value = old.get(key), new.get(key)
            if isinstance(old_value, Mapping) and isinstance(new_value, Mapping):
                walk(old_value, new_value, path)
            elif old_value != new_value:
                changes.append(ConfigChange(path=path, old=old_value, new=new_value))

    walk(previous, candidate, "")
    return changes
