# prompts/01-foundations/ — Phase 01 : fondations du projet

Objectif : un Core minimal qui démarre et s'arrête proprement, avec configuration, logs, erreurs, stockage et bus d'événements.

- `01-01-project-structure.md` — Arborescence, packaging, outilage (tests, lint, typage), conventions.
- `01-02-core-bootstrap.md` — Cycle de vie de l'application, câblage des composants, serveur HTTP minimal.
- `01-03-event-bus.md` — Bus d'événements pub/sub mémoire typé, hiérarchique, non bloquant.
- `01-04-configuration.md` — `config/orbit.toml`, schémas pydantic, changement à chaud.
- `01-05-logging-and-errors.md` — Logs structurés, corrélation, taxonomie d'erreurs, rotation.
- `01-06-storage.md` — StorageManager, base interne SQLite + migrations, espaces de données plugins.
