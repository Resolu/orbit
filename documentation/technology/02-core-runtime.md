# 02 — Technologies du Core

Rôle de ce document : consigner **quelles technologies portent les mécanismes** du Core, avec leur statut. Les mécanismes eux-mêmes (responsabilités, interfaces, flux) sont spécifiés dans `documentation/architecture/` et ne sont pas redéfinis ici.

## 1. Langage et runtime

| Technologie | Rôle | Statut | Détail |
|---|---|---|---|
| **Python** | Langage du Core et des plugins | **VALIDATED** (DEC-V01) | Contrainte du commanditaire ; SDK natif, typage progressif obligatoire dans les contrats publics (01§4). |
| **Python 3.12** | Version minimale visée | **VALIDATED** (commanditaire, 2026-11-28 — OQ-01, DEC-V20) | Support sécurité jusqu'à 10/2028, écosystème pydantic 2 / FastAPI / SDK MCP pleinement compatible. 3.11 reste acceptable si une cible de déploiement l'impose. |
| **asyncio** | Modèle d'exécution : une boucle d'événements pour le Core, handlers sync de plugins exécutés dans un ThreadPoolExecutor encadré | **VALIDATED** (DEC-P02) | Cohérent avec le serveur ASGI et le temps réel. Alternatives écartées : multiprocess, thread-pool généralisé. |

## 2. Persistance et configuration

| Technologie | Rôle | Statut | Détail |
|---|---|---|---|
| **SQLite** | Stockage par plugin (`storage.db`) et base interne du Core (`data/core/orbit.db` : registres, permissions, audit) | **VALIDATED** (DEC-P05, DEC-P09) | Managé par le Core, un fichier par plugin, API document/KV dans le SDK (pas de SQL brut en v1). Alternatives écartées : JSON files, PostgreSQL hors échelle v1. |
| **TOML** | Configuration (`config/orbit.toml` global, `config.toml` par plugin) | **VALIDATED** (DEC-P06) | Schémas déclarés au manifeste, validation pydantic. |
| **YAML + JSON Schema** | Manifeste de plugin (`orbit.plugin.yaml`) | **VALIDATED** (DEC-P03) | Validation avant tout chargement. |

## 3. Événements et IPC

| Technologie | Rôle | Statut | Détail |
|---|---|---|---|
| **Pub/sub en mémoire** (typé, hiérarchique) | Bus d'événements interne du Core, sans broker externe | **VALIDATED** (DEC-P04) | Best-effort, file par abonné. Interface `IEventBus` conçue pour évoluer vers la persistance (OQ-06). Un broker externe (Redis, NATS) n'est pas retenu en v1. |
| **JSON-RPC 2.0 sur stdio** (protocole `orbit.ipc/1`) | IPC avec les plugins en subprocess, via le Host Agent du SDK | **VALIDATED** (DEC-P07) | Framing type LSP, schémas versionnés, couche transport isolée (`orbit.ipc.transport`). gRPC écarté (09§7). |

## 4. Bibliothèques transverses

| Technologie | Rôle | Statut |
|---|---|---|
| **pydantic** | Validation des schémas (config, contrats de capacités API, entrées des routes) | VALIDATED (implicite dans DEC-P01/DEC-P06) |
| **SDK MCP officiel Python (`mcp`)** | Passerelle MCP, montée sur l'ASGI du serveur central | Recommandation (13 §3.1), décision d'implémentation en 08-01 ; transports : stdio v1, Streamable HTTP/SSE post-v1 (dépend OQ-05) |
| **logging stdlib + handlers structurés** | Journalisation, masquage des secrets | PROPOSED (03§6) |

## 5. Ce que le Core n'embarque pas

- **Aucun broker d'événements externe** en v1 (OQ-06).
- **Aucun Dependency Manager** (DEC-V05, VALIDATED).
- **Aucune dépendance au client desktop ni au frontend** : le Core démarre, répond et opère sans eux (principe P4, [01](01-technology-overview.md)). Le redémarrage après crash natif est assuré par un superviseur externe (systemd/watchdog, 16§2).
- **Aucune logique métier** (ARCH-001, VALIDATED).
