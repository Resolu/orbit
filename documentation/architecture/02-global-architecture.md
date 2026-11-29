# 02 — Architecture globale

Statuts : VALIDATED · PROPOSED · OPEN (voir [README.md](README.md) §4 pour le journal).

## 1. Vue d'ensemble

Orbit est un **processus Python unique** (le « processus principal ») hébergeant le Core et, par défaut, le code des plugins. Deux plans d'exposition existent : le serveur HTTP central (API des plugins) et la passerelle MCP. Les plugins peuvent aussi vivre dans des processus satellites (virtualenv propre) communiquant par IPC.

Toute consommation de fonctionnalité — par un plugin vers les services du Core ou vers un autre plugin — passe par des **contrats d'interface standardisés** ([11](11-capability-system.md), ARCH-009) : le Core est l'intermédiaire systématique (découverte, mise en relation, autorisation, acheminement) et le fournisseur par défaut des contrats techniques génériques.

```mermaid
flowchart TB
    subgraph Ext["Clients externes"]
        UI["Interface Orbit\n(Design System)"]
        MCP["Clients MCP\n(Claude, IDE…)"]
        HTTP["Consommateurs API\n(curl, scripts)"]
    end

    subgraph PP["Processus principal Orbit (Python + asyncio)"]
        direction TB
        subgraph Core["Orbit Core"]
            PM["PluginManager\n(facade)"]
            PW["InstallationWatcher"]
            PL["PluginLoader"]
            LC["LifecycleManager"]
            PR["PluginRegistry"]
            CR["CapabilityRegistry"]
            AR["AuthorizationRegistry\n+ PermissionManager"]
            CM["ConfigurationManager"]
            SM["StorageManager"]
            EB["EventBus"]
            AG["ApiGateway"]
            MG["McpGateway"]
            TM["ToolManager + ToolRegistry"]
            HM["HealthMonitor"]
            LS["LoggingSystem"]
            UH["UiBridge (orbit.ui)"]
        end
        subgraph PIn["Plugins in-process"]
            PA["Plugin A"]
            PB["Plugin B"]
        end
        CORESDK["Orbit SDK\n(contrats publics)"]
        PA -. "via SDK" .- Core
        PB -. "via SDK" .- Core
    end

    subgraph SP["Processus satellites (optionnels)"]
        PC["Plugin C\n(venv propre)"]
        HSC["Host Agent\n(JSON-RPC/stdio)"]
        PC --- HSC
    end

    Native["Outils natifs\n(fournisseur virtuel « core »)"]
    Native --> TM

    UI --> AG
    HTTP --> AG
    MCP --> MG
    MG --> TM
    MG --> CR
    AG --> CR
    PP <-. "IPC v1" .-> SP
```

**Règle (VALIDATED — DEC-V07)** : le serveur HTTP est unique et appartient au Core. Les plugins in-process enregistrent des handlers ; les plugins en subprocess obtiennent le même exposé via l'IPC.

## 2. Modèle d'exécution (VALIDATED — DEC-P02)

### 2.1 Boucle d'événements unique

- Le Core tourne sur **une boucle asyncio** : serveur HTTP, watcher, health monitor, MCP gateway, bus d'événements.
- Les handlers de plugins peuvent être `async` (recommandé) ou synchrones. Les handlers synchrones sont exécutés dans un `ThreadPoolExecutor` encadré (défaut : 8 threads, configurable), ce qui permet d'imposer des timeouts et de libérer la boucle.
- Les opérations SDK bloquantes (stockage, fichiers) sont encapsulées : l'API SDK expose des méthodes sync et async cohérentes.

### 2.2 Ce que ce modèle implique

| Conséquence | Traitement |
|---|---|
| Un plugin peut bloquer la boucle (calcul CPU, appel réseau sync) | Détection par heartbeat + mesure de lag de boucle (16) ; exécution sync dans des threads ; recommandation SDK d'async pour tout I/O |
| Un plugin peut lever une exception qui remonte | Cloisonnement systématique : toute entrée plugin (handler API, callback événement, outil) est protégée par un garde-fou du Core qui convertit l'exception en erreur structurée (16) |
| Un plugin peut crasher nativement (extension C) | Non récupérable dans le processus partagé : **crash du processus Orbit entier**. Mitigation : mode subprocess pour les plugins embarquant du natif (09, 17) |
| Pas d'isolation mémoire | Les permissions contrôlent l'accès aux mécanismes SDK, pas la mémoire (17) |

## 3. Arborescence disque (VALIDATED — DEC-P05, DEC-P06)

```text
<orbit-home>/                     # ~/.orbit ou ORBIT_HOME
├── config/
│   └── orbit.toml                # Configuration globale d'Orbit
├── plugins/                      # Répertoire surveillé (DEC-V08, DEC-V09)
│   ├── github-connector/
│   │   ├── orbit.plugin.yaml     # Manifeste (DEC-P03)
│   │   ├── plugin.py             # Point d'entrée
│   │   ├── ...
│   │   └── .orbit/install-state.json   # Marqueur d'installation (généré par le Core)
│   └── jira-sync/
│       ├── orbit.plugin.yaml
│       ├── .orbit/
│       │   └── venv/             # Virtualenv optionnel (DEC-V04)
│       └── ...
├── data/
│   ├── core/
│   │   └── orbit.db              # SQLite interne : registres, permissions, audit
│   └── plugins/
│       ├── github-connector/     # Données persistantes du plugin (DEC-V17)
│       │   ├── storage.db        # SQLite du plugin
│       │   ├── config.toml       # Configuration du plugin
│       │   ├── secrets.enc       # Secrets chiffrés (DEC-V25)
│       │   └── tmp/              # Données temporaires (purgeables)
│       └── jira-sync/
│           └── ...
├── logs/
│   ├── orbit.log                 # Log principal
│   ├── audit.log                 # Journal des accès/refus (append-only)
│   └── plugins/<id>/
└── cache/
    └── loader/                   # Index des manifestes compilés, etc.
```

Règles :

- `plugins/` est le seul répertoire « possédé » partiellement par les plugins ; tout le reste appartient au Core.
- `data/plugins/<id>/` survit à la suppression du dossier du plugin (DEC-V17). Sa purge est une action explicite de l'utilisateur (15).
- Les chemins du home Orbit sont résolus par `ORBIT_HOME`, défaut `~/.orbit`. OPEN mineur : emplacement Windows (19).

## 4. Flux majeurs

### 4.1 Démarrage d'Orbit

```mermaid
sequenceDiagram
    participant B as Boot
    participant Cfg as ConfigurationManager
    participant LS as LoggingSystem
    participant DB as Storage interne
    participant AG as ApiGateway
    participant MG as McpGateway
    participant PW as InstallationWatcher
    participant PM as PluginManager

    B->>Cfg: charger config/orbit.toml
    B->>LS: initialiser logging
    B->>DB: ouvrir orbit.db (migrations internes)
    B->>AG: démarrer serveur HTTP (port connu)
    B->>MG: initialiser passerelle MCP
    B->>PW: surveiller plugins/
    PW->>PM: inventaire initial des dossiers présents
    PM->>PM: valider manifestes (08)
    PM->>PM: démarrer les plugins auto-activate=true (06)
    B-->>B: Orbit prêt (réponse dégradée tant que les plugins démarrent)
```

Point de conception : au démarrage, Orbit est **répondant avant que tous les plugins soient actifs**. Chaque plugin démarre indépendamment, avec timeout propre ; un plugin lent ou en échec ne retarde pas le système.

### 4.2 Requête API → plugin

```mermaid
sequenceDiagram
    participant Client as Client HTTP
    participant AG as ApiGateway
    participant AR as AuthorizationRegistry
    participant Proxy as Proxy SDK du plugin
    participant P as Plugin (in-process)

    Client->>AG: GET /api/plugins/github-connector/v1/pulls
    AG->>AG: auth externe (DEC-V23) + résolution de la route
    AG->>AR: autorisé ? (consommateur= externe:*, fournisseur=github-connector, capacité=api)
    AR-->>AG: oui (décision journalisée)
    AG->>Proxy: invocation handler(params, request-context)
    Proxy->>P: appel du handler enregistré
    P-->>Proxy: réponse ou exception
    Proxy-->>AG: réponse structurée normalisée
    AG-->>Client: réponse (format commun, 10)
```

Chaque flèche traversant une frontière Core/plugin passe par un **proxy** : c'est le point unique où sont appliqués autorisation, timeout, garde-fou d'exception et journalisation.

### 4.3 Invocation de capacité entre plugins

Voir [11-capability-system.md](11-capability-system.md) pour la séquence complète (découverte, demande d'accès, invocation, révocation).

## 5. Choix technologiques de premier niveau (résumé)

| Domaine | Choix PROPOSED | Statut | Détail |
|---|---|---|---|
| Runtime | Python 3.12 (DEC-V20), asyncio | DEC-P02 | 09 |
| Framework web | FastAPI / Uvicorn | DEC-P01 | 10 |
| Manifeste | YAML + JSON Schema | DEC-P03 | 05 |
| Config | TOML + validation pydantic | DEC-P06 | 15 |
| Stockage | SQLite (fichier par plugin + base interne Core) | DEC-P05 | 15 |
| Événements | Pub/sub mémoire typé | DEC-P04 | 03 |
| IPC subprocess | JSON-RPC 2.0 sur stdio | DEC-P07 | 09 |
| MCP | SDK MCP officiel Python (stdio + HTTP/SSE) | PROPOSED | 13 |
| Logs | logging stdlib + handlers structurés | PROPOSED | 03 |

## 6. Principes d'organisation interne du Core

- **Facade** : `PluginManager` est la facade d'administration (état, activation, diagnostic) ; les plugins n'interagissent jamais avec lui, seulement avec le SDK.
- **Proxies partout** : chaque service exposé aux plugins existe en deux couches — l'implémentation interne (Core) et le proxy SDK (frontière). Les politiques (permissions, timeouts, audit) vivent dans les proxys.
- **Un composant = une responsabilité**, listée dans [03-core-components.md](03-core-components.md) ; deux responsabilités ne partagent pas une classe.
- **Dépendances unidirectionnelles** : les composants du Core peuvent dépendre des registres, jamais des plugins. Les plugins dépendent du SDK, jamais du Core interne.
- **Intermédiation par contrats** (ARCH-009) : les services exposés aux plugins (stockage, événements, outils…) sont les **fournisseurs par défaut** de contrats techniques génériques ; la découverte des fonctionnalités, la mise en relation consommateurs/fournisseurs et l'application des permissions passent par les registres ([11](11-capability-system.md)).

## 7. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| GLOB-001 | Un seul serveur HTTP, possédé par le Core | MUST | VALIDATED |
| GLOB-002 | Les plugins n'ouvrent pas de port réseau propre | MUST | PROPOSED (corollaire de DEC-V07) |
| GLOB-003 | Toute traversée de frontière Core/plugin passe par un proxy (autorisations, timeout, garde-fou, audit) | MUST | PROPOSED |
| GLOB-004 | Orbit est répondant même si des plugins sont lents ou en échec | MUST | PROPOSED |
| GLOB-005 | `data/plugins/<id>/` survit à la désinstallation | MUST | VALIDATED |
