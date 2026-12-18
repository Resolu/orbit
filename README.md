# Orbit

**Orbit** est un **Core Python générique de gestion de plugins** : il fournit les mécanismes techniques (cycle de vie, permissions, stockage, événements, API HTTP, MCP, outils, supervision, UI) et n'implémente **aucune logique métier**. Toute fonctionnalité métier (agents IA, workflows, intégrations…) est portée par un plugin.

## Statut du projet

Le développement a démarré (phase 01 — fondations) : le dépôt contient la documentation de référence, la feuille de route pilotée par prompts et les paquets Python en cours de construction. Le développement se fait prompt par prompt, dans l'ordre, avec validation humaine entre chaque étape.

## Structure

```
core/               # Paquet Python orbit.core — le Core
sdk/                # Paquet Python orbit.sdk — contrat public des plugins (ARCH-002)
tests/              # Suites unit / integration / e2e
ui/                 # UI Host (Vue 3 + TypeScript + Vite) — réservé à la phase 04
examples/           # Plugins de démonstration (futur)
documentation/      # Documentation de référence (source de vérité, intouchable)
├── architecture/   # Architecture technique, journal des décisions (DEC-xxx)
├── design-system/  # Identité visuelle et composants UI
└── ui/             # Spécifications UX/UI des interfaces
prompts/            # Feuille de route de développement, phase par phase
```

- [`documentation/architecture/README.md`](documentation/architecture/README.md) — entrée unique de l'architecture, journal des décisions (`DEC-xxx`), ordre de lecture recommandé.
- [`prompts/README.md`](prompts/README.md) — feuille de route de développement, de la préparation du projet à la validation globale.
- [`prompts/reports/development-conventions.md`](prompts/reports/development-conventions.md) — cadre technique transverse (outillage, conventions de tests, commits).

## Développement

### Prérequis

- [uv](https://docs.astral.sh/uv/) (gestionnaire de paquets, confirmé au prompt 01-01)
- Python >= 3.12 (uv le télécharge automatiquement si nécessaire)
- GNU make

### Installation

```sh
uv sync
```

Crée l'environnement virtuel et installe les paquets du workspace (`orbit-core`, `orbit-sdk`) ainsi que l'outillage de développement.

### Vérification (commande unique)

```sh
make test
```

Enchaîne lint (ruff), typage statique (mypy, strict) et tests (pytest + pytest-asyncio + couverture). `make format` applique le formatage.

### Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `ORBIT_HOME` | Racine de l'état runtime (`data/`, `config/`, `logs/`, `backups/`) | `~/.orbit` (`%APPDATA%\orbit` sous Windows) |
| `ORBIT_PLUGINS_DIR` | Répertoire des plugins | `<ORBIT_HOME>/plugins` |

La résolution effective (lecture de l'env, défauts, plateformes) est implémentée par le bootstrap du Core (prompt 01-02) ; les constantes partagées vivent dans `orbit.core`.

## Règles d'or

- **ARCH-001** — Pas de métier dans le Core : toute fonctionnalité métier vit dans un plugin.
- **ARCH-002** — Un plugin n'accède au Core que via l'Orbit SDK.
- **ARCH-003** — Pas de communication directe entre plugins : l'interopérabilité passe par le Capability System.
- **ARCH-004** — Découverte ≠ autorisation : toute invocation de capacité est vérifiée au moment de l'invocation.

La liste complète est dans [`documentation/architecture/README.md`](documentation/architecture/README.md), § 5.

## Contributions

Les documentations sous `documentation/` sont intouchables (source de vérité) : toute correction passe par une proposition soumise à validation humaine. Voir [`AGENTS.md`](AGENTS.md) pour les règles détaillées.
