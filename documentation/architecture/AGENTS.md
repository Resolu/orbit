# documentation/architecture/ — Architecture technique

Documentation de référence de l'architecture d'Orbit, écrite avant tout développement. Entrée unique : `README.md` (contient aussi le journal des décisions `DEC-*`). Statuts : VALIDATED = contrainte, PROPOSED = à valider, OPEN = décision requise.

- `README.md` — Entrée unique : conventions, arborescence, journal des décisions.
- `01-vision-and-principles.md` — Vision, principes, règle architecturale fondamentale.
- `02-global-architecture.md` — Vue d'ensemble, modèle d'exécution, arborescence disque.
- `03-core-components.md` — Composants du Core, responsabilités, interfaces.
- `04-plugin-architecture.md` — Structure d'un plugin, contrat, ressources.
- `05-plugin-manifest.md` — Format du manifeste, schéma complet, exemples.
- `06-plugin-lifecycle.md` — Machine à états du cycle de vie des plugins.
- `07-plugin-sdk.md` — SDK : contrat officiel Core ↔ plugins.
- `08-plugin-installation.md` — Pipeline d'installation, watcher, dépendances.
- `09-runtime-and-dependencies.md` — Runtimes et gestion des dépendances.
- `10-api-gateway.md` — Passerelle HTTP, exposition et authentification.
- `11-capability-system.md` — Registres de capacités et autorisations.
- `12-permissions-and-authorization.md` — Permissions et modèle d'autorisation.
- `13-mcp-gateway.md` — Exposition et consommation MCP.
- `14-tool-system.md` — Système d'outils et registre.
- `15-configuration-and-storage.md` — Configuration et stockage.
- `16-monitoring-and-errors.md` — Supervision, santé, erreurs.
- `17-security.md` — Sécurité, identité et secrets.
- `18-versioning-and-compatibility.md` — Versioning et compatibilité Core/plugins.
- `19-open-questions.md` — Questions ouvertes (décisions requises).
- [`diagrams/`](diagrams/AGENTS.md) — Diagrammes Mermaid réutilisables.
