# Updating an installed plugin

## 1. How an update happens: folder replacement (08 §7)

There is no in-place patcher. You replace the plugin folder with the new
version; the installation watcher detects the change (`dir.replaced`, same
`id`, changed `version`), re-validates the manifest, and the Core drives:

```text
watcher detects replacement
  → full manifest re-validation
  → if a transition is running: deferred until it ends (LC-009)
  → graceful stop of the old version (configurable grace delay)
  → unload
  → load the new version
  → activate (grants are kept: same plugin id)
```

Practical recipe:

```sh
# 1. Stop worrying about data: it lives outside the plugin folder
#    ($ORBIT_HOME/data/plugins/<id>/), it is not in the folder you replace.
# 2. Replace the folder atomically enough to avoid a half-copied tree:
mv "$ORBIT_HOME/plugins/note-keeper" "$ORBIT_HOME/plugins/note-keeper.old"
cp -r /path/to/note-keeper-0.2.0 "$ORBIT_HOME/plugins/note-keeper"
# 3. Watch the state
curl -s -H "Authorization: Bearer $(cat "$ORBIT_HOME/state/loopback-token")" \
  "http://127.0.0.1:8420/api/core/plugins/note-keeper"
# 4. Once active again, remove the backup
rm -rf "$ORBIT_HOME/plugins/note-keeper.old"
```

Do not edit the folder while the plugin is running if you can avoid it: the
watcher debounces, but a half-written file can produce a temporary
`InstalledInvalid`. A `dir.replaced` during a transition is deferred
(LC-009).

## 2. What the consumer sees during the update (UPDATE-001)

The update is **atomic from a consumer's point of view**:

1. the old version's capabilities are withdrawn from the registry;
2. the new version registers its capabilities;
3. between the two, consumers see `CapabilityUnavailable`.

So a consumer must already handle `CapabilityUnavailable` (see
[`permissions.md`](permissions.md) §5). There is no window where a consumer
invokes a half-initialised provider.

## 3. Data migrations are the plugin's responsibility (UPDATE-003)

The plugin folder is disposable; the data space is durable (DEC-V17). When
your storage format changes between versions:

- read the stored shape defensively in `on_start` and migrate it there
  (in v1 the plugin manages its data during Initialize/Start; migration hooks
  in the manifest are a v2 possibility);
- write the new shape with the same collection/key or a versioned key;
- keep the old data readable until the migration succeeded;
- never store state in your own plugin folder: it is lost on update.

```python
stored = await ctx.storage.get_async("notes", "index")
if stored is None:
    notes = []
elif "items" in stored:                 # current shape
    notes = stored["items"]
elif "entries" in stored:               # legacy shape, migrated on read
    notes = stored["entries"]
    await ctx.storage.set_async("notes", "index", {"items": notes, "schema": 2})
```

(Adapt to your own plugin; the point is the defensive read + rewrite.)

## 4. Major coexistence during a transition

If your plugin provides a contract consumed by others, a breaking change
means a new major (`@2`). During the transition:

- keep `@1` exposed (old consumers keep working with their grants);
- expose `@2` in parallel (new consumers request new grants, COMPAT-003);
- retire `@1` in a later major release, after the consumers migrated.

The Core allows two majors of the same capability name to coexist: the major
is part of the identity.

## 5. Downgrades

A downgrade (new version ≤ installed version) is allowed but **logged with a
warning** and visible in the UI (UPDATE-002). Data written by the newer
version may be unreadable by the older one: migrate defensively.

## 6. Update checklist

- [ ] The new manifest is compatible with the running Core (`orbit.min`,
      `sdk.min`, `apiVersion`).
- [ ] The version number reflects the change (SemVer).
- [ ] Data migrations run in the plugin, are idempotent and keep a fallback.
- [ ] Consumers handle `CapabilityUnavailable` during the swap.
- [ ] A capability major change ships a new `@major` and keeps the old one
      during the transition.
- [ ] After the update: plugin `Active`, health `healthy`, no `Failed` state.
- [ ] Logs show no MANIFEST-001 gap and no `PluginUnloadedError`.
