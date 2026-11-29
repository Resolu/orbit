# 01 — Vue technologique globale

## 1. Position

Orbit est un **Core Python générique de gestion de plugins** (DEC-V01, VALIDATED) fonctionnant selon une architecture **centralisée** : un processus Python unique héberge le moteur (plugins, cycle de vie, permissions, capabilities, contrats d'interface, API Gateway, MCP Gateway, notifications, supervision) et expose des interfaces publiques documentées. Les interfaces utilisateur sont des **clients de contrôle indépendants** qui ne contiennent aucune logique métier appartenant au Core ou aux plugins.

Familles de clients, toutes égales devant l'API :

| Client | Statut | Rôle |
|---|---|---|
| **UI web** (Vue 3) | VALIDATED (DEC-T01) | Contrôle depuis un navigateur : machine hôte, réseau local, accès distant si configuré, tablette/téléphone dans les limites du design system (UI-OQ-03) |
| **Client desktop** (Tauri 2) | VALIDATED (DEC-T03) | Contrôle local dédié, installé sur la machine hôte ; capacités hôte spécifiques (démarrage/arrêt du Core — tranché : sidecar, DEC-T11) |
| **Application Android** | OPEN | Contrôle à distance, connexions intermittentes ; aucun développement à ce stade |
| **Clients MCP** | VALIDATED (DEC-V14/V15) | Exposition/consommation MCP via le McpGateway — hors périmètre de cette documentation |
| **Consommateurs API** (scripts, curl) | VALIDATED (implicite) | Principaux `http-client:*`, refus par défaut (API-AUTH-001) |

## 2. Architecture multi-clients

Voir le diagramme [diagrams/multi-clients.md](diagrams/multi-clients.md). Points structurels, tous hérités de décisions existantes :

- **Un seul serveur web, possédé par le Core** (DEC-V07, GLOB-001, VALIDATED). Tous les clients s'adressent à l'ApiGateway ; aucun client ne parle jamais à un plugin autrement que par les routes exposées (`/api/plugins/...`).
- **Les clients sont des principaux** du modèle d'autorisation (12§1) : authentification par le Core, autorisations vérifiées côté serveur à chaque invocation (ARCH-004, CUI-004), refus par défaut pour tout principal externe.
- **Aucune logique métier côté client** (corollaire d'ARCH-001) : un client ne calcule rien qui appartienne au Core ou à un plugin ; il présente l'état que l'API lui renvoie et transmet les actions.
- **L'ajout d'un client ne modifie ni le Core ni les plugins** : un nouveau client est un nouveau principal, pas une évolution du moteur (ARCH-005).

## 3. Principes structurants

| # | Principe | Détail |
|---|---|---|
| P1 | **Indépendance des clients** | Les clients consomment les services exposés par le Core via ses interfaces publiques. Ils ne contiennent ni logique métier, ni connaissance de l'implémentation interne des plugins. |
| P2 | **API commune** | Tous les clients utilisent les mêmes interfaces : REST `/api/core/*` et `/api/plugins/...`, canal d'événements WebSocket `/api/core/events` (DEC-T05, VALIDATED), OpenAPI comme contrat. Aucune API spécifique à un client sans justification technique documentée. |
| P3 | **Temps réel par le Core** | Le Core pousse les événements (état des plugins, notifications, permissions, progression, monitoring, logs) aux clients connectés. Voir [07](07-client-server-communication.md). |
| P4 | **Headless par défaut** | Orbit Core fonctionne sans navigateur ni client desktop, sur un serveur Linux sans environnement graphique (cf. [09](09-build-and-deployment.md)). Le client desktop n'est jamais une dépendance du Core. L'UI web est servie par le Core mais le Core répond sans elle. |
| P5 | **Multi-clients simultanés** | Plusieurs clients peuvent se connecter à une même instance Orbit. Chaque client a sa session, ses autorisations et son canal d'événements ; la cohérence d'état passe par l'API, pas par un état partagé client-à-client. Voir [07 §5](07-client-server-communication.md). |
| P6 | **Sécurité locale par défaut** | Bind loopback par défaut ; l'accès réseau est une activation explicite et configurable ; HTTPS obligatoire pour le distant. Voir [08](08-security-and-remote-access.md). |

## 4. Limites d'hypothèses à documenter explicitement

La documentation d'architecture repose sur « un Orbit par utilisateur/machine » (OQ-10) et un accès loopback. Cette documentation ne remet pas ces hypothèses en cause pour v1, mais les précise :

- **Multi-clients ≠ multi-utilisateurs** : plusieurs clients peuvent se connecter simultanément — chaque accès d'un même utilisateur (local ou distant) est un principal avec sa session (DEC-V28, DEC-T07). L'évolution vers le multi-utilisateurs passe par le champ `realm` des principaux, sans redéfinition du modèle.
- **L'exposition réseau est une activation explicite** (tranchée : DEC-T09 — loopback par défaut, LAN possible sans TLS en v1, TLS post-v1 obligatoire pour l'accès Internet distant). L'authentification des accès non locaux repose sur DEC-V23 (clés nommées révocables) et le modèle de sessions DEC-T08.
- Le design system est **desktop-only** (LAYOUT-018) : l'accès depuis tablette/téléphone via navigateur est dégradé par construction en v1 (UI-OQ-03) ; voir [04 §6](04-frontend.md).

## 5. Cartographie des technologies

Vue synthétique ; le statut de chaque choix est dans [10-technology-decisions.md](10-technology-decisions.md).

```mermaid
flowchart LR
    subgraph Clients["Clients de contrôle"]
        W["UI Web<br/>Vue 3 + TS + Vite"]
        D["Desktop<br/>Tauri 2"]
        A["Android<br/>Kotlin natif"]
    end
    subgraph Core["Orbit Core — Python + asyncio"]
        HTTP["FastAPI / Uvicorn<br/>REST + OpenAPI + WS"]
        EV["Pont EventBus → clients"]
        MGW["McpGateway"]
    end
    W -->|HTTP/HTTPS| HTTP
    D -->|loopback| HTTP
    A -->|HTTPS| HTTP
    HTTP --> EV
    MGW --> HTTP
```
