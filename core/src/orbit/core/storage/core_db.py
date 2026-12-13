"""Internal Core database ``data/core/orbit.db`` with versioned migrations
(prompt 01-06 §5.1, arch. 15 §6).

The internal SQLite database is the **single source of truth** of the Core
states and registries (DEC-P09): PluginRegistry, CapabilityRegistry,
AuthorizationRegistry, AuditLog, health history, the NotificationCenter
notifications and action requests (UI-EVOL-01, UI-DEC-P07) and the UI
preferences (LAYOUT-014, DEC-J03). It **never** holds plugin application data
(arch. 15 §6) — plugin data live in ``data/plugins/<id>/storage.db``.

**Migrations** (arch. 15 §6): ordered, idempotent, version-stamped in
``orbit_schema_meta``. Every pending migration runs in its own transaction
*after* a pre-migration backup of the base (SQLite backup API, target under
``<orbit-home>/backups/``); a failure rolls back the migration, leaves the
base at its previous version and aborts the Core startup explicitly
(:class:`StorageMigrationError`) — the state of the base is never ambiguous.

**STOR-002 (mono-process)**: one SQLite connection per file per process.
Opening the same file twice inside the Core process is refused; future
subprocess access will go through the IPC layer (phase 03, prompt 03-05),
never through a direct second file connection.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from orbit.core.storage.errors import StorageMigrationError
from orbit.core.storage.kv import DocumentStore

__all__ = ["LATEST_SCHEMA_VERSION", "MIGRATIONS", "CoreDatabase", "Migration"]

logger = logging.getLogger("orbit.core.storage")


@dataclass(frozen=True)
class Migration:
    """One ordered, idempotent schema migration step."""

    version: int
    name: str
    statements: tuple[str, ...]


#: Initial schema (arch. 15 §6, extended per the applied decision set):
#: the tables of the future registries, the NotificationCenter tables
#: (UI-EVOL-01, UI-DEC-P07), the UI preferences (DEC-J03) and the backing
#: table of the document/KV layer. Column sets stay minimal here: each
#: consuming prompt (02-02, 05-01, 09-01, 04-04) migrates its own columns
#: forward instead of anticipating a schema it does not own yet.
_MIGRATION_1_INITIAL_SCHEMA = Migration(
    version=1,
    name="initial-core-schema",
    statements=(
        # --- Registries (arch. 15 §6; consumers: prompts 02-02 and 05-01) ---
        """
        CREATE TABLE plugin_registry (
            plugin_id TEXT PRIMARY KEY,
            state TEXT NOT NULL,
            manifest TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE capability_registry (
            capability_id TEXT PRIMARY KEY,
            provider_id TEXT NOT NULL,
            contract TEXT NOT NULL,
            definition TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE authorization_registry (
            grant_id TEXT PRIMARY KEY,
            consumer_id TEXT NOT NULL,
            capability_id TEXT NOT NULL,
            status TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE audit_log (
            entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            action TEXT NOT NULL,
            target TEXT NOT NULL,
            outcome TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '{}'
        )
        """,
        """
        CREATE TABLE health_history (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            plugin_id TEXT NOT NULL,
            ts TEXT NOT NULL,
            event TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '{}'
        )
        """,
        # --- NotificationCenter (UI-EVOL-01, UI-DEC-P07; consumer: 09-01) ---
        """
        CREATE TABLE notifications (
            notification_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            priority TEXT NOT NULL,
            payload TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            read_at TEXT
        )
        """,
        """
        CREATE TABLE action_requests (
            request_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            status TEXT NOT NULL,
            payload TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            resolved_at TEXT,
            resolution TEXT
        )
        """,
        # --- UI preferences (LAYOUT-014, DEC-J03; consumer: 04-04) ---
        """
        CREATE TABLE ui_preferences (
            preference_id TEXT PRIMARY KEY,
            scope TEXT NOT NULL DEFAULT 'default',
            payload TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        )
        """,
        # --- Document/KV backing table (this module; consumers: 02-02, 05-01) ---
        """
        CREATE TABLE kv_documents (
            collection TEXT NOT NULL,
            key TEXT NOT NULL,
            document TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (collection, key)
        )
        """,
    ),
)

#: Second step, kept intentionally small: it exercises the incremental
#: migration path (a base at version 1 is migrated forward) and serves the
#: query patterns of the KV layer.
_MIGRATION_2_KV_INDEXES = Migration(
    version=2,
    name="kv-query-indexes",
    statements=(
        "CREATE INDEX idx_kv_documents_updated_at ON kv_documents (collection, updated_at)",
    ),
)

#: Full column set of the plugin registry (prompt 02-02 §5.1, arch. 11 §1):
#: identity (id, version, name, execution mode, folder fingerprint), current
#: state, last error cause (``InstalledInvalid``/``Failed``), timestamps
#: (installation, last state change) and folder path. The registry never
#: stores the full manifest (prompt 02-02 §12): the normalised manifest lives
#: with the plugin folder (throwable); the registry keeps identity, state and
#: summaries. The placeholder table of migration 1 is rebuilt in place: its
#: rows (never consumed before 02-02) are preserved, the unused full-manifest
#: column is dropped.
_MIGRATION_3_PLUGIN_REGISTRY = Migration(
    version=3,
    name="plugin-registry-columns",
    statements=(
        """
        CREATE TABLE plugin_registry_v3 (
            plugin_id TEXT PRIMARY KEY,
            state TEXT NOT NULL,
            name TEXT,
            version TEXT,
            execution_mode TEXT NOT NULL DEFAULT 'in-process',
            folder_path TEXT,
            folder_fingerprint TEXT,
            error_cause TEXT,
            installed_at TEXT,
            state_changed_at TEXT,
            updated_at TEXT NOT NULL
        )
        """,
        """
        INSERT INTO plugin_registry_v3 (plugin_id, state, updated_at)
        SELECT plugin_id, state, updated_at FROM plugin_registry
        """,
        "DROP TABLE plugin_registry",
        "ALTER TABLE plugin_registry_v3 RENAME TO plugin_registry",
    ),
)

#: Full column sets of the permission-layer tables (prompt 05-01, arch. 11
#: §1, arch. 12 §1/§6/§7, arch. 15 §6). The three placeholder tables of
#: migration 1 were never consumed (like the migration-1 ``plugin_registry``):
#: they are rebuilt in place, their (never-read) rows preserved where the
#: shape allows it, and the unused columns are dropped.
#:
#: - ``capability_registry`` — the **active** capability inventory
#:   (CapabilityRegistry): reference (``<kind>:<provider>:<name>@<major>``,
#:   event refs ``event:<action>:<pattern>``), provider, kind, name, major
#:   (NULL for event refs), declared contract (schemas, idempotence,
#:   description) and availability (available / paused / stopping). The
#:   table mirrors the active set only (reconciled at each activation,
#:   cleared at Core start — arch. 11 §1: "reconstruite à chaque activation").
#: - ``authorization_registry`` — the **grants** (AuthorizationRegistry,
#:   arch. 12 §1): consumer x provider x capability x scope, state
#:   ``active|suspended|revoked``, human decision metadata (granted_by/at,
#:   reason) and the suspension/restoration timestamps (PERM-006).
#: - ``audit_log`` — the append-only AuditLog (PERM-007, arch. 12 §7):
#:   timestamp, principal, object, action, context (``request_id`` /
#:   ``invocation_id``), result and structured details.
_MIGRATION_4_PERMISSION_REGISTERS = Migration(
    version=4,
    name="permission-registers-full-schema",
    statements=(
        """
        CREATE TABLE capability_registry_v4 (
            capability_ref TEXT PRIMARY KEY,
            provider_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            name TEXT NOT NULL,
            major INTEGER,
            version TEXT,
            description TEXT NOT NULL DEFAULT '',
            input_schema TEXT NOT NULL DEFAULT '{}',
            output_schema TEXT NOT NULL DEFAULT '{}',
            idempotent INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'available',
            registered_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        "DROP TABLE capability_registry",
        "ALTER TABLE capability_registry_v4 RENAME TO capability_registry",
        "CREATE INDEX idx_capability_registry_provider ON capability_registry (provider_id)",
        """
        CREATE TABLE authorization_registry_v4 (
            grant_id TEXT PRIMARY KEY,
            consumer TEXT NOT NULL,
            provider TEXT NOT NULL,
            capability TEXT NOT NULL,
            scope TEXT NOT NULL DEFAULT '{}',
            state TEXT NOT NULL,
            granted_by TEXT NOT NULL,
            granted_at TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            suspended_at TEXT,
            restored_at TEXT,
            revoked_at TEXT,
            updated_at TEXT NOT NULL
        )
        """,
        "DROP TABLE authorization_registry",
        "ALTER TABLE authorization_registry_v4 RENAME TO authorization_registry",
        "CREATE INDEX idx_authorization_registry_consumer ON authorization_registry (consumer)",
        "CREATE INDEX idx_authorization_registry_capability ON authorization_registry (capability)",
        "CREATE INDEX idx_authorization_registry_state ON authorization_registry (state)",
        """
        CREATE TABLE audit_log_v4 (
            entry_id TEXT PRIMARY KEY,
            ts TEXT NOT NULL,
            principal TEXT NOT NULL,
            object TEXT NOT NULL,
            action TEXT NOT NULL,
            request_id TEXT,
            invocation_id TEXT,
            result TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '{}'
        )
        """,
        "DROP TABLE audit_log",
        "ALTER TABLE audit_log_v4 RENAME TO audit_log",
        "CREATE INDEX idx_audit_log_ts ON audit_log (ts)",
        "CREATE INDEX idx_audit_log_principal ON audit_log (principal)",
        "CREATE INDEX idx_audit_log_action ON audit_log (action)",
    ),
)

#: Access-request table (prompt 05-03, arch. 11 §4, CAP-003/004): the
#: persisted access requests ("who asked for what, when, and what was
#: decided?"). The request state lives **here** — never in the notification
#: system (arch. 11 §4: the notification is only an information channel, so
#: the request would disappear with the notification cleanup). States:
#: ``pending`` | ``granted`` | ``rejected``; a decision is final (CUI-804:
#: a decided request is consulted, never silently removed).
_MIGRATION_5_ACCESS_REQUESTS = Migration(
    version=5,
    name="access-requests-table",
    statements=(
        """
        CREATE TABLE access_requests (
            request_id TEXT PRIMARY KEY,
            consumer TEXT NOT NULL,
            capability TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            decided_at TEXT,
            decided_by TEXT,
            grant_id TEXT
        )
        """,
        "CREATE INDEX idx_access_requests_consumer ON access_requests (consumer)",
        "CREATE INDEX idx_access_requests_capability ON access_requests (capability)",
        "CREATE INDEX idx_access_requests_state ON access_requests (state)",
    ),
)

#: Tool metadata table (prompt 06-01, arch. 14 §2/§3): the tool-specific
#: contract fields that the generic capability inventory does not carry
#: (risk, forced audit flag, default timeout), keyed by the canonical
#: capability reference ``tool:<provider>:<name>@<major>``. The availability
#: (available/paused/stopping) stays in ``capability_registry`` — one truth
#: for one lifecycle — and a withdrawal removes the row here at the same
#: time as the capability registration (LC-006).
_MIGRATION_6_TOOL_REGISTRY = Migration(
    version=6,
    name="tool-registry",
    statements=(
        """
        CREATE TABLE tool_registry (
            capability_ref TEXT PRIMARY KEY,
            provider_id TEXT NOT NULL,
            name TEXT NOT NULL,
            major INTEGER NOT NULL,
            version TEXT,
            description TEXT NOT NULL DEFAULT '',
            input_schema TEXT NOT NULL,
            output_schema TEXT NOT NULL,
            idempotent INTEGER NOT NULL,
            risk TEXT NOT NULL,
            audited INTEGER NOT NULL,
            timeout_default REAL NOT NULL,
            registered_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX idx_tool_registry_provider ON tool_registry (provider_id)",
    ),
)

#: Named external API keys (prompt 07-02, OQ-05/DEC-V23, arch. 10 §8,
#: arch. 17 §4). Only the **one-way hash** of a key is stored: the secret is
#: revealed once at creation and never persisted in clear. Revocation keeps
#: the row (``revoked_at``) so the history and the audit stay consultable —
#: revocation is a state, never a deletion. The storage is deliberately
#: local and provisional until prompt 11-01 delivers the encrypted secret
#: store: the hash is one-way, so a database dump never leaks a usable key.
_MIGRATION_7_API_KEYS = Migration(
    version=7,
    name="api-keys",
    statements=(
        """
        CREATE TABLE api_keys (
            key_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            principal TEXT NOT NULL,
            secret_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL DEFAULT '',
            last_used_at TEXT,
            revoked_at TEXT,
            revoked_by TEXT
        )
        """,
        "CREATE INDEX idx_api_keys_principal ON api_keys (principal)",
        "CREATE UNIQUE INDEX idx_api_keys_secret_hash ON api_keys (secret_hash)",
        # A revoked name can be reused for a fresh key: the history row stays,
        # only one **active** key may carry a given name at a time.
        "CREATE UNIQUE INDEX idx_api_keys_active_name ON api_keys (name) WHERE revoked_at IS NULL",
    ),
)

#: Full notification schema (prompt 09-01, UI-EVOL-01, UI-DEC-P07, ui 13 §1).
#: The migration-1 ``notifications`` table was a placeholder never consumed
#: before 09-01: it is rebuilt in place, its rows preserved. The complete
#: model lives in explicit columns (identity, verified source, category,
#: level, priority, plain-text title/body, actions, request state, context,
#: presentation channels, read flag, timestamps, expiration and the
#: aggregation group of CUI-1307). ``action_requests`` is left untouched:
#: its lifecycle is prompt 09-02.
_MIGRATION_8_NOTIFICATIONS = Migration(
    version=8,
    name="notification-center-schema",
    statements=(
        """
        CREATE TABLE notifications_v8 (
            notification_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            category TEXT NOT NULL,
            level TEXT NOT NULL,
            priority TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            actions TEXT NOT NULL DEFAULT '[]',
            request_state TEXT,
            context TEXT NOT NULL DEFAULT '{}',
            channels TEXT NOT NULL DEFAULT '[]',
            "read" INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            read_at TEXT,
            answered_at TEXT,
            answered_by TEXT,
            expires_at TEXT,
            aggregation_key TEXT,
            aggregation_count INTEGER NOT NULL DEFAULT 1,
            aggregation_started_at TEXT
        )
        """,
        """
        INSERT INTO notifications_v8 (
            notification_id, source, category, level, priority, title, body,
            actions, request_state, context, channels, "read", created_at,
            read_at, answered_at, answered_by, expires_at, aggregation_key,
            aggregation_count, aggregation_started_at
        )
        SELECT notification_id, source, 'informative', 'info', priority,
            payload, '', '[]', NULL, '{}', '[]',
            CASE WHEN read_at IS NULL THEN 0 ELSE 1 END,
            created_at, read_at, NULL, NULL, NULL, NULL, 1, NULL
        FROM notifications
        """,
        "DROP TABLE notifications",
        "ALTER TABLE notifications_v8 RENAME TO notifications",
        "CREATE INDEX idx_notifications_source ON notifications (source)",
        "CREATE INDEX idx_notifications_created_at ON notifications (created_at)",
        'CREATE INDEX idx_notifications_read ON notifications ("read")',
        "CREATE INDEX idx_notifications_category ON notifications (category)",
        "CREATE INDEX idx_notifications_priority ON notifications (priority)",
        "CREATE INDEX idx_notifications_aggregation ON notifications (aggregation_key)",
    ),
)

#: Action-request lifecycle schema (prompt 09-02, ui 13 §5, CUI-1310/1311).
#: The migration-1 ``action_requests`` table was a placeholder never consumed:
#: it is rebuilt in place, its rows preserved. One row per interactive request,
#: keyed by the notification id (``request_id``): the emitter source, the state
#: machine value, the chosen action, the validated navigation context and its
#: outcome, the decision history (``answered_at``/``answered_by``), the
#: expiration and the persistent relay state of the response to the emitter
#: (never lost when the plugin is stopped).
_MIGRATION_9_ACTION_REQUESTS = Migration(
    version=9,
    name="action-request-lifecycle",
    statements=(
        """
        CREATE TABLE action_requests_v9 (
            request_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            state TEXT NOT NULL,
            action_id TEXT,
            context TEXT NOT NULL DEFAULT '{}',
            target_valid INTEGER NOT NULL DEFAULT 0,
            target_error TEXT,
            created_at TEXT NOT NULL,
            expires_at TEXT,
            answered_at TEXT,
            answered_by TEXT,
            resolved_at TEXT,
            relay_state TEXT NOT NULL DEFAULT 'pending',
            relayed_at TEXT
        )
        """,
        """
        INSERT INTO action_requests_v9 (
            request_id, source, state, action_id, context, target_valid,
            target_error, created_at, expires_at, answered_at, answered_by,
            resolved_at, relay_state, relayed_at
        )
        SELECT request_id, source, status, NULL, payload, 0, NULL, created_at,
            NULL, resolved_at, NULL, resolved_at, 'pending', NULL
        FROM action_requests
        """,
        "DROP TABLE action_requests",
        "ALTER TABLE action_requests_v9 RENAME TO action_requests",
        "CREATE INDEX idx_action_requests_state ON action_requests (state)",
        "CREATE INDEX idx_action_requests_source ON action_requests (source)",
        "CREATE INDEX idx_action_requests_expires ON action_requests (expires_at)",
        "CREATE INDEX idx_action_requests_relay ON action_requests (relay_state)",
    ),
)

#: Persistent HealthMonitor incident history (prompt 10-01, arch. 16 §8).
#: The migration-1 ``health_history`` table was a placeholder never consumed
#: before 10-01: it is rebuilt in place, its (never written) rows preserved.
#: One row per incident: timestamp, plugin, structured kind/severity, cause
#: message (never a raw stack, ERR-003), structured JSON details, correlation
#: (``invocation_id``), the action taken and its result, and the consecutive
#: failure counter at record time. The table is bounded by a FIFO purge
#: (configurable ``[health] history_limit``) performed by the store.
_MIGRATION_10_HEALTH_HISTORY = Migration(
    version=10,
    name="health-monitor-history",
    statements=(
        """
        CREATE TABLE health_history_v10 (
            incident_id TEXT PRIMARY KEY,
            plugin_id TEXT NOT NULL,
            ts TEXT NOT NULL,
            kind TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '{}',
            invocation_id TEXT,
            action TEXT,
            result TEXT,
            consecutive_failures INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        INSERT INTO health_history_v10 (
            incident_id, plugin_id, ts, kind, severity, message, details,
            invocation_id, action, result, consecutive_failures
        )
        SELECT 'legacy-' || event_id, plugin_id, ts, event, 'degraded', event,
            details, NULL, NULL, NULL, 0
        FROM health_history
        """,
        "DROP TABLE health_history",
        "ALTER TABLE health_history_v10 RENAME TO health_history",
        "CREATE INDEX idx_health_history_plugin ON health_history (plugin_id, ts)",
        "CREATE INDEX idx_health_history_ts ON health_history (ts)",
    ),
)

#: Ordered list of all applied migrations (append-only, never rewritten).
MIGRATIONS: tuple[Migration, ...] = (
    _MIGRATION_1_INITIAL_SCHEMA,
    _MIGRATION_2_KV_INDEXES,
    _MIGRATION_3_PLUGIN_REGISTRY,
    _MIGRATION_4_PERMISSION_REGISTERS,
    _MIGRATION_5_ACCESS_REQUESTS,
    _MIGRATION_6_TOOL_REGISTRY,
    _MIGRATION_7_API_KEYS,
    _MIGRATION_8_NOTIFICATIONS,
    _MIGRATION_9_ACTION_REQUESTS,
    _MIGRATION_10_HEALTH_HISTORY,
)

#: Highest migration version known to this build.
LATEST_SCHEMA_VERSION: int = max(migration.version for migration in MIGRATIONS)

#: Registry of database files currently open in this process (STOR-002).
_OPEN_DATABASES: set[Path] = set()
_OPEN_DATABASES_LOCK = threading.Lock()


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _backup_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")


@dataclass(frozen=True)
class _OpenGuard:
    """Registers a database path for the process lifetime of a connection."""

    path: Path

    def __post_init__(self) -> None:
        with _OPEN_DATABASES_LOCK:
            if self.path in _OPEN_DATABASES:
                msg = (
                    f"The database file {self.path} is already open in this "
                    "process (STOR-002): one SQLite access per file, subprocess "
                    "access goes through the IPC layer (phase 03)"
                )
                raise StorageMigrationError(msg)
            _OPEN_DATABASES.add(self.path)

    def release(self) -> None:
        with _OPEN_DATABASES_LOCK:
            _OPEN_DATABASES.discard(self.path)


class CoreDatabase:
    """The internal Core database: opening, migrations, backup, KV documents."""

    def __init__(self, path: Path, connection: sqlite3.Connection) -> None:
        self._path = path
        self._connection = connection

    # -------------------------------------------------------------- open ---

    @classmethod
    def open(
        cls,
        path: Path,
        *,
        backups_dir: Path,
        target_version: int | None = None,
        migrations: tuple[Migration, ...] | None = None,
    ) -> CoreDatabase:
        """Open (creating if needed) the internal database and run migrations.

        Args:
            path: Location of ``orbit.db`` (``<orbit-home>/data/core/orbit.db``).
            backups_dir: Root of the backup area (``<orbit-home>/backups``);
                pre-migration backups are written under ``backups_dir/core``.
            target_version: Stop the migrations at this version (tooling and
                tests only; ``None`` migrates to the latest version).
            migrations: Migration list override (tests only; defaults to
                :data:`MIGRATIONS`).

        Returns:
            The open database.

        Raises:
            StorageMigrationError: On a corrupted base, a migration failure
                (the base is left at its previous version, untouched, and a
                pre-migration backup has been attempted) or a STOR-002
                double open.
        """
        steps = MIGRATIONS if migrations is None else migrations
        existed_before = path.exists()
        guard: _OpenGuard | None = None
        try:
            guard = _OpenGuard(path.resolve())
        except StorageMigrationError:
            raise
        connection: sqlite3.Connection | None = None
        try:
            connection = cls._connect(path)
            cls._ensure_meta_table(connection)
            current_version = cls._current_version(connection)
            latest = max(step.version for step in steps)
            goal = latest if target_version is None else target_version
            pending = [step for step in steps if current_version < step.version <= goal]
            backup_path: Path | None = None
            if pending and existed_before:
                backup_path = cls._pre_migration_backup(
                    connection, path, backups_dir, current_version, goal
                )
            for step in pending:
                cls._apply_migration(connection, step)
            if backup_path is not None:
                logger.info(
                    "Migrations v%d -> v%d applied on %s (pre-migration backup: %s)",
                    current_version,
                    goal,
                    path,
                    backup_path,
                )
            return cls(path, connection)
        except sqlite3.DatabaseError as error:
            if connection is not None:
                connection.close()
            if guard is not None:
                guard.release()
            msg = (
                f"The internal Core database {path} cannot be opened or read "
                f"(corrupted base or unsupported file): {error}"
            )
            raise StorageMigrationError(msg) from error
        except StorageMigrationError:
            if connection is not None:
                connection.close()
            if guard is not None:
                guard.release()
            raise
        except Exception:
            if connection is not None:
                connection.close()
            if guard is not None:
                guard.release()
            raise

    @staticmethod
    def _connect(path: Path) -> sqlite3.Connection:
        """Open the SQLite connection in explicit-transaction mode with WAL.

        The connection is opened ``check_same_thread=False``: the internal
        threads of the Core (DEC-V20 — a sync lifecycle hook via
        ``asyncio.to_thread``, the IPC serve thread of a subprocess plugin,
        the SDK guard executor) reach the Core-internal registers through
        the same single connection (STOR-002 is untouched: one connection
        per database file, one process). SQLite runs in serialized mode
        (``sqlite3.threadsafety == 3``): sharing the connection across
        threads is safe; every statement runs in autocommit
        (``isolation_level=None``), so no cross-thread transaction
        interleaving occurs.
        """
        try:
            connection = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA synchronous=FULL")
            return connection
        except sqlite3.Error as error:
            msg = f"Cannot open the internal Core database {path}: {error}"
            raise StorageMigrationError(msg) from error

    # --------------------------------------------------------- metadata ---

    @staticmethod
    def _ensure_meta_table(connection: sqlite3.Connection) -> None:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS orbit_schema_meta (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )

    @staticmethod
    def _current_version(connection: sqlite3.Connection) -> int:
        row = connection.execute(
            "SELECT COALESCE(MAX(version), 0) FROM orbit_schema_meta"
        ).fetchone()
        return int(row[0]) if row is not None else 0

    @staticmethod
    def _apply_migration(connection: sqlite3.Connection, step: Migration) -> None:
        """Apply one migration in a single transaction (all or nothing)."""
        logger.info("Applying internal migration v%d (%s)...", step.version, step.name)
        connection.execute("BEGIN IMMEDIATE")
        try:
            for statement in step.statements:
                connection.execute(statement)
            connection.execute(
                "INSERT INTO orbit_schema_meta (version, name, applied_at) VALUES (?, ?, ?)",
                (step.version, step.name, _utc_now_iso()),
            )
        except BaseException as error:
            connection.execute("ROLLBACK")
            msg = (
                f"Internal migration v{step.version} ({step.name}) failed and was "
                f"rolled back: the database is left at its previous version; "
                f"startup is refused (prompt 01-06 §5.1). Diagnostic: {error}"
            )
            raise StorageMigrationError(msg) from error
        connection.execute("COMMIT")
        logger.info("Internal migration v%d (%s) applied", step.version, step.name)

    # ------------------------------------------------------------ backup ---

    @staticmethod
    def _pre_migration_backup(
        connection: sqlite3.Connection,
        path: Path,
        backups_dir: Path,
        from_version: int,
        to_version: int,
    ) -> Path | None:
        """Copy the base coherently (SQLite backup API) before migrating.

        A failed backup does not silently allow the migration: it is logged
        and the caller still migrates, but the eventual migration error is
        raised with the backup context. A corrupted base fails here and is
        reported as such by the caller.
        """
        target_dir = backups_dir / "core"
        target = target_dir / (
            f"orbit-pre-migration-v{from_version}-to-v{to_version}-{_backup_timestamp()}.db"
        )
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            target_connection = sqlite3.connect(target)
            try:
                connection.backup(target_connection)
            finally:
                target_connection.close()
            logger.info("Pre-migration backup written to %s", target)
            return target
        except sqlite3.Error as error:
            logger.error(
                "Pre-migration backup of %s failed: %s (continuing; the base "
                "will only be migrated if the migration itself succeeds)",
                path,
                error,
            )
            return None

    def backup_to(self, target_dir: Path) -> Path:
        """Write a coherent copy of the base (SQLite backup API) under ``target_dir``.

        Returns:
            The path of the written backup file.

        Raises:
            StorageMigrationError: If the backup cannot be written.
        """
        target = target_dir / f"orbit-backup-{_backup_timestamp()}.db"
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            target_connection = sqlite3.connect(target)
            try:
                self._connection.backup(target_connection)
            finally:
                target_connection.close()
        except sqlite3.Error as error:
            msg = f"Cannot back up the internal Core database to {target}: {error}"
            raise StorageMigrationError(msg) from error
        logger.info("Internal Core database backed up to %s", target)
        return target

    # ----------------------------------------------------------- access ---

    @property
    def path(self) -> Path:
        """Location of the database file."""
        return self._path

    @property
    def schema_version(self) -> int:
        """Currently applied schema version."""
        return self._current_version(self._connection)

    @property
    def documents(self) -> DocumentStore:
        """The internal document/KV store (CORE-003 contract for the registries)."""
        return DocumentStore(self._connection)

    def connection(self) -> sqlite3.Connection:
        """The raw connection (Core internals only, single process).

        Since prompt 02-02 the Core registries consume **the storage layer
        only** (CORE-003): the PluginRegistry reads/writes its dedicated
        ``plugin_registry`` table (migrations of this module) through this
        connection; it never opens its own SQLite connection.
        """
        return self._connection

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Context manager yielding the raw connection (tests and tooling)."""
        yield self._connection

    def close(self) -> None:
        """Close the connection and release the STOR-002 registration."""
        if self._path.resolve() in _OPEN_DATABASES:
            with _OPEN_DATABASES_LOCK:
                _OPEN_DATABASES.discard(self._path.resolve())
        self._connection.close()

    @classmethod
    def is_open(cls, path: Path) -> bool:
        """Whether the given file is currently open in this process (STOR-002)."""
        with _OPEN_DATABASES_LOCK:
            return path.resolve() in _OPEN_DATABASES
