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

import logging
import re
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from orbit.core.config.errors import (
    ConfigurationError,
    ConfigurationNotLoadedError,
    ConfigurationReadError,
    ConfigurationValidationError,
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

_TConfig = TypeVar("_TConfig", bound=BaseModel)

ConfigCallback = Callable[[OrbitConfig], None]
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
