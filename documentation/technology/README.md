# documentation/technology/ — Technologies et architecture multi-clients

Documentation des **technologies envisagées** pour Orbit et de l'**architecture technique multi-clients** (interface web, client desktop, futur client Android). Écrite avant tout développement, dans le prolongement de [`documentation/architecture/`](../architecture/AGENTS.md) et [`documentation/ui/`](../ui/AGENTS.md).

**Périmètre** : cette documentation décrit *quelles technologies* portent les mécanismes et *comment les clients de contrôle s'y rattachent*. Elle ne redéfinit aucun mécanisme : les responsabilités du Core, le système de plugins, les permissions et les contrats restent spécifiés dans `documentation/architecture/`, et la spécification UX des pages natives dans `documentation/ui/`.

## 1. Statuts des décisions

Mêmes conventions que la documentation d'architecture :

| Statut | Signification |
|---|---|
| **VALIDATED** | Décision validée par le commanditaire. Contrainte, ne peut être remise en question que par une décision explicite. |
| **PROPOSED** | Recommandation argumentée, à valider avant implémentation. |
| **OPEN** | Question sans réponse ; décision requise avant implémentation de la partie concernée. |
| **REJECTED** | Solution écartée, avec motif conservé. |

Les décisions spécifiques à cette documentation portent l'identifiant `DEC-T*` (journal : [`10-technology-decisions.md`](10-technology-decisions.md)) ; les questions ouvertes l'identifiant `TQ-*` (journal : [`11-open-questions.md`](11-open-questions.md)). Les décisions `DEC-V*` / `DEC-P*` / `OQ-*` citées ici appartiennent au journal de `documentation/architecture/README.md` et restent gouvernées par celui-ci (ARCH-008).

## 2. Arborescence

| Fichier | Contenu |
|---|---|
| [`01-technology-overview.md`](01-technology-overview.md) | Vision technologique globale, principes multi-clients, règle d'indépendance des clients |
| [`02-core-runtime.md`](02-core-runtime.md) | Technologies du Core : Python, asyncio, stockage, config, IPC |
| [`03-backend-and-api.md`](03-backend-and-api.md) | Backend HTTP : FastAPI/Uvicorn, OpenAPI, hébergement des fichiers statiques |
| [`04-frontend.md`](04-frontend.md) | UI web : Vue 3, TypeScript, Vite, transposition du design system |
| [`05-desktop-client.md`](05-desktop-client.md) | Client desktop : Tauri 2, connexion loopback, capacités hôte |
| [`06-android-client.md`](06-android-client.md) | Vision du futur client Android : Kotlin natif, contraintes de mobilité |
| [`07-client-server-communication.md`](07-client-server-communication.md) | REST, WebSocket, événements temps réel, sessions, reconnexion |
| [`08-security-and-remote-access.md`](08-security-and-remote-access.md) | Accès local par défaut, HTTPS, authentification, protection des API |
| [`09-build-and-deployment.md`](09-build-and-deployment.md) | Principes de construction, empaquetage, déploiement headless |
| [`10-technology-decisions.md`](10-technology-decisions.md) | Journal des décisions DEC-T* avec statuts |
| [`11-open-questions.md`](11-open-questions.md) | Questions ouvertes TQ* |
| [`diagrams/`](diagrams/AGENTS.md) | Diagrammes Mermaid réutilisables |

## 3. Ordre de lecture recommandé

| Profil | Parcours |
|---|---|
| Vue d'ensemble | 01 → diagrams |
| Trancher un choix technologique | 10 → 11 → documents cités |
| Développer le backend | 02 → 03 → 07 → 08 |
| Développer un client (web, desktop, mobile) | 01 → 07 → 08 → document du client |

## 4. Renvois essentiels

- [`documentation/architecture/10-api-gateway.md`](../architecture/10-api-gateway.md) — passerelle HTTP, choix du framework, routage, formats d'erreur.
- [`documentation/architecture/13-mcp-gateway.md`](../architecture/13-mcp-gateway.md) — passerelle MCP, transports.
- [`documentation/architecture/17-security.md`](../architecture/17-security.md) — modèle de confiance et limites.
- [`documentation/architecture/19-open-questions.md`](../architecture/19-open-questions.md) — questions ouvertes d'architecture (OQ-*).
- [`documentation/ui/09-api.md`](../ui/09-api.md) — API consommée par l'UI ; [`documentation/ui/19-open-questions.md`](../ui/19-open-questions.md) — questions UI (UI-OQ-*).
- `documentation/design-system/` — source de vérité visuelle (tokens, composants, règles CONN-*, STREAM-*).
