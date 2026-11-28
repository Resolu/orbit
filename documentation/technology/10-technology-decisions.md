# 10 — Journal des décisions technologiques

Décisions propres à cette documentation (`DEC-T*`). Les décisions `DEC-V*` et `DEC-P*` (VALIDATED) citées ici appartiennent au journal de [`documentation/architecture/README.md`](../architecture/README.md) §4 et ne sont pas redécidées.

## 1. Registre

| ID | Décision | Statut | Alternative principale | Justification |
|---|---|---|---|---|
| DEC-T01 | **Frontend : Vue 3 + TypeScript + Vite** pour l'UI d'Orbit (web et desktop) | **VALIDATED** (arbitrage du commanditaire) | React + TS (recommandation d'OQ-02) | [04 §2](04-frontend.md). Supplante la recommandation React d'OQ-02 ; reporté dans le journal d'architecture (README §4.1, OQ-02 marquée TRANCHÉE dans 19-open-questions.md). |
| DEC-T02 | **API commune à tous les clients** ; toute API spécifique à un client exige une justification technique documentée | **VALIDATED** (commanditaire, 2026-11-28) | API par client | [03 §2](03-backend-and-api.md). Corollaire d'ARCH-001/ARCH-005 : un client est un principal, pas une évolution du moteur. |
| DEC-T03 | **Client desktop : Tauri 2**, frontend partagé avec l'UI web, côté natif Rust limité au shell | **VALIDATED** (commanditaire, 2026-11-28) | Electron (webview homogène mais lourd), client Qt | [05 §1](05-desktop-client.md). Précise le « shell Tauri ou Electron » d'OQ-02. |
| DEC-T04 | **Le Core sert les fichiers statiques de l'UI web** ; le desktop embarque ses assets | **VALIDATED** (commanditaire, 2026-11-28) | Serveur de statique séparé, assets dans chaque client | [03 §3](03-backend-and-api.md). Extension de GLOB-001 (un seul serveur). |
| DEC-T05 | **Canal d'événements WebSocket unique** `/api/core/events`, multiplexé, filtré par permissions côté Core | **VALIDATED** (commanditaire, 2026-11-28) | Canaux par vue, polling, SSE | [07 §2](07-client-server-communication.md). Tranche l'option (a) d'UI-OQ-05. |
| DEC-T06 | **Client Android : Kotlin natif** comme piste privilégiée | **VALIDATED** (commanditaire, 2026-11-28) | Réutilisation Vue (WebView/Capacitor) | [06 §2](06-android-client.md). Aucun développement à ce stade. |
| DEC-T07 | **Multi-clients simultanés** : sessions indépendantes par client, états reconstruits par GET, filtrage d'événements par client | **VALIDATED** (modèle — commanditaire, 2026-11-28), OPEN (détail — TQ-01) | Session unique partagée | [07 §5](07-client-server-communication.md). Compatible mono-utilisateur v1 (OQ-10). |

## 2. Décisions héritées citées comme fondations

| ID (architecture) | Décision | Statut |
|---|---|---|
| DEC-V01 | Python pour le Core et les plugins | VALIDATED |
| DEC-V07 / GLOB-001 | Un seul serveur web, possédé par le Core | VALIDATED |
| DEC-V12 / ARCH-004 | Découverte ≠ autorisation, vérification à chaque invocation | VALIDATED |
| DEC-V14 / DEC-V15 | Passerelle MCP centralisée | VALIDATED |
| DEC-V19 | Interfaces = contrat `orbit.ui` du design system | VALIDATED |
| DEC-P01 | FastAPI sur Uvicorn | VALIDATED |
| DEC-P02 | asyncio, boucle unique | VALIDATED |
| DEC-P04 | Bus d'événements en mémoire, sans broker | VALIDATED |
| DEC-P05 / DEC-P09 | SQLite | VALIDATED |
| DEC-P06 / DEC-P03 | TOML (config) / YAML (manifeste) | VALIDATED |
| DEC-P07 | JSON-RPC 2.0 sur stdio (IPC subprocess) | VALIDATED |
| DEC-P10 | SemVer 2.0.0 | VALIDATED |

## 3. Problèmes explicitement REJECTED

| Solution | Motif |
|---|---|
| Broker d'événements externe (Redis, NATS) en v1 | Hors échelle v1 ; interface `IEventBus` conçue pour l'évolution (OQ-06) |
| gRPC pour l'IPC des plugins | Remplacé par JSON-RPC/stdio (DEC-P07, 09§7) |
| Bibliothèque de composants frontend tierce | COMP-USE-001 / CUI-1601 : catalogue du design system uniquement |
| API distinctes par client | DEC-T02 — contraire à l'API commune |
| Core exécuté dans le client desktop | Contredit le headless (P4) et DEC-V07 ; le desktop est un client, jamais l'hôte du moteur |

## 4. Règle de mise à jour

Toute évolution d'une décision de ce journal suit les statuts du [README](README.md) §1 et, lorsqu'elle touche une recommandation d'architecture (OQ-02, UI-OQ-05…), doit être reportée dans le journal d'architecture par validation explicite du commanditaire (ARCH-008).
