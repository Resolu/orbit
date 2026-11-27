# Orbit

**Orbit** est un **Core Python générique de gestion de plugins** : il fournit les mécanismes techniques (cycle de vie, permissions, stockage, événements, API HTTP, MCP, outils, supervision, UI) et n'implémente **aucune logique métier**. Toute fonctionnalité métier (agents IA, workflows, intégrations…) est portée par un plugin.

## Statut du projet

Ce dépôt ne contient **aucun code** : uniquement la documentation de référence et la feuille de route de développement pilotée par prompts. Le développement se fait prompt par prompt, dans l'ordre, avec validation humaine entre chaque étape.

## Structure

```
documentation/
├── architecture/   # Documentation de référence technique (source de vérité)
├── design-system/  # Identité visuelle et composants UI
└── ui/             # Spécifications UX/UI des interfaces
prompts/            # Chaîne de prompts de développement, phase par phase
```

- [`documentation/architecture/README.md`](documentation/architecture/README.md) — entrée unique de l'architecture, journal des décisions (`DEC-xxx`), ordre de lecture recommandé.
- [`prompts/README.md`](prompts/README.md) — feuille de route de développement, de la préparation du projet à la validation globale.

## Règles d'or

- **ARCH-001** — Pas de métier dans le Core : toute fonctionnalité métier vit dans un plugin.
- **ARCH-002** — Un plugin n'accède au Core que via l'Orbit SDK.
- **ARCH-003** — Pas de communication directe entre plugins : l'interopérabilité passe par le Capability System.
- **ARCH-004** — Découverte ≠ autorisation : toute invocation de capacité est vérifiée au moment de l'invocation.

La liste complète est dans [`documentation/architecture/README.md`](documentation/architecture/README.md), § 5.

## Contributions

Les documentations sous `documentation/` sont intouchables (source de vérité) : toute correction passe par une proposition soumise à validation humaine. Voir [`AGENTS.md`](AGENTS.md) pour les règles détaillées.
