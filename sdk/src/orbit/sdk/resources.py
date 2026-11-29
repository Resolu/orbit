"""``ctx.resources`` — sandboxed asset reader and i18n catalogue
(arch. 04 §4 STRUCT-003, arch. 07 §3, I18N-001/AUD-023).

Only **reading** is offered: the plugin ``assets/`` folder is resolved and
sandboxed by the Core — any path escaping ``assets/`` (absolute path,
``..`` traversal, symlink leaving the folder) is refused with
:class:`~orbit.sdk.errors.PermissionDenied` and journalised Core-side.

The i18n catalogue (I18N-001, audit 00-01 AUD-023) is the mechanism that
makes the "zero hard-coded text" rule applicable to plugins: externalised
keys, plurals and placeholders live in JSON files under
``assets/i18n/<locale>.json``. It will be consumed by the declarative view
descriptors (prompt 03-06).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypeVar

from orbit.sdk._guard import on_event_loop, run_guarded_async, run_guarded_sync
from orbit.sdk.errors import CapabilityUnavailable

if TYPE_CHECKING:

    from orbit.sdk._host import ResourceProvider
    from orbit.sdk._state import ContextState

__all__ = ["I18n", "ResourceReader"]

T = TypeVar("T")

#: Folder (inside ``assets/``) holding the i18n catalogues, one JSON file per
#: locale: ``assets/i18n/<locale>.json``.
I18N_FOLDER: str = "i18n"

#: Default locale of the i18n catalogue (I18N-001: English is the reference).
I18N_DEFAULT_LOCALE: str = "en"


class I18n:
    """The i18n resource catalogue (I18N-001, AUD-023).

    Format — ``assets/i18n/<locale>.json``::

        {
          "welcome.title": "Welcome to {name}!",
          "items.count": {
            "one": "{count} item",
            "other": "{count} items"
          }
        }

    - Keys are externalised identifiers (never hard-coded text);
    - pluralised keys map to ``one``/``other`` sub-forms (selected by
      ``count`` — ``one`` for 1, ``other`` otherwise; a missing sub-form
      falls back to ``other``);
    - placeholders use the ``{name}`` syntax and are filled from the
      keyword arguments (a missing placeholder parameter is an error).
    """

    __slots__ = ("_cache", "_reader")

    def __init__(self, reader: ResourceReader) -> None:
        self._reader = reader
        self._cache: dict[str, tuple[int | None, dict[str, Any]]] = {}

    def _catalogue(self, locale: str) -> dict[str, Any]:
        """Load (and cache) the catalogue of ``locale``.

        The cache is validated against the file's current stamp (mtime) so
        an updated plugin folder is picked up without a restart.
        """
        relative = f"{I18N_FOLDER}/{locale}.json"
        stamp = self._reader.stamp(relative)
        entry = self._cache.get(locale)
        if entry is not None and entry[0] == stamp:
            return entry[1]
        catalogue = json.loads(self._reader.read_text(relative, encoding="utf-8"))
        if not isinstance(catalogue, dict):
            msg = f"The i18n catalogue {relative!r} must be a JSON object"
            raise ValueError(msg)
        self._cache[locale] = (stamp, catalogue)
        return catalogue

    def t(
        self,
        key: str,
        *,
        locale: str = I18N_DEFAULT_LOCALE,
        count: int | None = None,
        **params: Any,
    ) -> str:
        """Translate ``key`` in ``locale`` with placeholders and plurals.

        Args:
            key: Externalised key (ex. ``items.count``).
            locale: Locale file to read (default ``en``).
            count: When given, selects the ``one``/``other`` plural form and
                is exposed to the placeholders as ``count``.
            **params: Placeholder values.

        Returns:
            The localised, placeholder-substituted string.

        Raises:
            KeyError: Unknown key (fail loud: a missing translation must
                never silently render the key's text in the wrong language
                or hard-coded).
            ValueError: Missing placeholder parameter.
            PermissionDenied: The catalogue path escapes ``assets/``.
        """
        catalogue = self._catalogue(locale)
        if key not in catalogue:
            msg = (
                f"Unknown i18n key {key!r} (locale {locale!r}): externalise it in "
                f"assets/{I18N_FOLDER}/{locale}.json"
            )
            raise KeyError(msg)
        entry = catalogue[key]
        if count is not None:
            if not isinstance(entry, dict):
                msg = f"i18n key {key!r} (locale {locale!r}) has no plural forms"
                raise ValueError(msg)
            form = "one" if count == 1 else "other"
            template = entry.get(form) or entry.get("other")
            if template is None:
                msg = f"i18n key {key!r} (locale {locale!r}) lacks the plural form {form!r}"
                raise ValueError(msg)
            params = {**params, "count": count}
        else:
            if isinstance(entry, dict):
                msg = (
                    f"i18n key {key!r} (locale {locale!r}) is pluralised: pass "
                    "count= to select a form"
                )
                raise ValueError(msg)
            template = entry
        try:
            return str(template).format(**params)
        except KeyError as error:
            msg = f"Missing placeholder {error} for i18n key {key!r} (locale {locale!r})"
            raise ValueError(msg) from error


class ResourceReader:
    """The ``ctx.resources`` service (arch. 04 §4, STRUCT-003): read-only,
    sandboxed access to the plugin ``assets/`` folder, plus the i18n
    catalogue (:attr:`i18n`)."""

    __slots__ = ("_provider", "_state", "_timeout")

    def __init__(
        self,
        state: ContextState,
        provider: ResourceProvider | None,
        *,
        timeout: float,
    ) -> None:
        self._state = state
        self._provider = provider
        self._timeout = timeout

    def _require_provider(self) -> ResourceProvider:
        self._state.require_alive()
        if self._provider is None:
            msg = "The resources service is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        return self._provider

    def _run_sync(self, what: str, operation: Callable[[], T]) -> T:
        """DEC-P02 encadrement of a sync read made on the loop (bounded
        offload, see :mod:`orbit.sdk.storage`)."""
        if not on_event_loop():
            return operation()
        return run_guarded_sync(operation, what=what, timeout=self._timeout)

    # ------------------------------------------------------------ reads ---

    def read_bytes(self, relative: str) -> bytes:
        """Return the bytes of the asset ``relative`` (inside ``assets/``).

        Raises:
            PermissionDenied: The path escapes ``assets/`` (refused and
                journalised Core-side, STRUCT-003).
            FileNotFoundError: Unknown asset.
            PluginUnloadedError: Context invalidated (SDK-002).
        """
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return self._run_sync(
            f"resources.read_bytes({relative!r})",
            lambda: provider.read_bytes(plugin_id, relative),
        )

    async def read_bytes_async(self, relative: str) -> bytes:
        """Async variant of :meth:`read_bytes` (SDK-003, DEC-P02)."""
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return await run_guarded_async(
            lambda: provider.read_bytes(plugin_id, relative),
            what=f"resources.read_bytes({relative!r})",
            timeout=self._timeout,
        )

    def read_text(self, relative: str, encoding: str = "utf-8") -> str:
        """Return the text of the asset ``relative`` (inside ``assets/``)."""
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return self._run_sync(
            f"resources.read_text({relative!r})",
            lambda: provider.read_text(plugin_id, relative, encoding),
        )

    async def read_text_async(self, relative: str, encoding: str = "utf-8") -> str:
        """Async variant of :meth:`read_text` (SDK-003, DEC-P02)."""
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return await run_guarded_async(
            lambda: provider.read_text(plugin_id, relative, encoding),
            what=f"resources.read_text({relative!r})",
            timeout=self._timeout,
        )

    def exists(self, relative: str) -> bool:
        """Whether the asset ``relative`` exists (sandboxed)."""
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return provider.exists(plugin_id, relative)

    def stamp(self, relative: str) -> int | None:
        """Cheap change stamp of an asset (mtime ns), ``None`` when absent —
        used to validate the i18n cache (Core-side sandboxed)."""
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return provider.stamp(plugin_id, relative)

    # ------------------------------------------------------------ i18n ---

    @property
    def i18n(self) -> I18n:
        """The i18n catalogue of the plugin (I18N-001, AUD-023)."""
        self._require_provider()
        return I18n(self)
