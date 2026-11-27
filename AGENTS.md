# Orbit — AGENTS.md

**Orbit** est un **Core Python générique de gestion de plugins** : il fournit les mécanismes (cycle de vie, permissions, stockage, événements, API HTTP, MCP, outils, supervision, UI) et n'implémente **aucune logique métier**. Toute fonctionnalité métier (agents IA, workflows, intégrations…) est portée par un plugin.

Ce dépôt ne contient **aucun code** : uniquement la documentation de référence et la feuille de route de développement pilotée par prompts.

## Règles essentielles

- Les documentations sous `documentation/` sont **intouchables** (source de vérité). Toute correction passe par une proposition soumise à validation humaine.
- Le développement se fait **prompt par prompt** (`prompts/`), dans l'ordre, avec validation humaine obligatoire entre chaque étape.
- Pas de métier dans le Core (ARCH-001) ; les plugins n'accèdent au Core que via le SDK (ARCH-002) ; pas de communication directe entre plugins (ARCH-003) ; découverte ≠ autorisation (ARCH-004).

## Structure

| Dossier | Contenu |
|---|---|
| [`documentation/`](documentation/AGENTS.md) | Documentation de référence : architecture, UX/UI, design system |
| [`prompts/`](prompts/AGENTS.md) | Chaîne de prompts de développement, phase par phase |

## Fichiers racine

- `orbit.sublime-project` / `orbit.sublime-workspace` — configuration de l'éditeur Sublime Text (aucune incidence projet).
