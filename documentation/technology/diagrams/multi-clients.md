# Diagramme — Architecture multi-clients

Les trois familles de clients de contrôle devant l'unique serveur du Core (GLOB-001). Aucun client ne contient de logique métier ; tous sont des principaux authentifiés et autorisés par le Core.

```mermaid
flowchart TB
    subgraph Clients["Clients de contrôle (aucune logique métier)"]
        W["UI Web — Vue 3 + TS + Vite<br/>servie par le Core (DEC-T04)"]
        D["Client Desktop — Tauri 2<br/>assets embarqués, loopback"]
        A["App Android — Kotlin natif<br/>future, accès distant"]
        S["Scripts / consommateurs API<br/>principaux http-client:*"]
    end

    subgraph PP["Processus principal Orbit (Python + asyncio)"]
        subgraph Core["Orbit Core"]
            AG["ApiGateway<br/>REST + OpenAPI + WebSocket /api/core/events"]
            AUTH["Authentification + AuthorizationRegistry<br/>(refus par défaut)"]
            EB["EventBus → pont d'événements clients"]
            MGW["McpGateway"]
            PM["PluginManager + Cycle de vie"]
            SUB["Plugins in-process / subprocess (IPC JSON-RPC)"]
        end
    end

    W -->|"HTTP / HTTPS"| AG
    D -->|"loopback HTTP"| AG
    A -->|"HTTPS (futur)"| AG
    S -->|"clé / jeton nommé"| AG
    AG --> AUTH
    AG --> PM
    EB --> AG
    MGW --> AG
    PM --> SUB
    MC["Clients MCP (Claude, IDE...)"] --> MGW
```

Statuts des technologies : [../10-technology-decisions.md](../10-technology-decisions.md).
