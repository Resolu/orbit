# 03 — Backend HTTP et API

## 1. Framework web : FastAPI sur Uvicorn (VALIDATED — DEC-P01)

Le choix détaillé est porté par [`documentation/architecture/10-api-gateway.md`](../architecture/10-api-gateway.md) §2 (comparaison FastAPI / Litestar / Starlette / Flask / aiohttp / Django). Résumé de la recommandation et de ses justifications :

- **Rôle** : servir l'ApiGateway — routes Core (`/api/core/*`), routes plugins (`/api/plugins/{plugin_id}/{api_name}/v{major}/...`), découverte OpenAPI, WebSocket, et à terme la passerelle MCP sur le même ASGI.
- **Intérêt** : validation pydantic et génération OpenAPI automatiques couvrent deux besoins structurels (contrats de capacités, découvrabilité) ; ASGI natif aligné sur asyncio (DEC-P02) ; WebSocket natif ; écosystème et documentation excellents.
- **Limite assumée** : le routage dynamique (montage/démontage des routes plugins) n'est pas natif — neutralisé par la table de dispatch tenue par le Core (API-RT-001) ; version majeure de FastAPI évolutive — l'isolation dans l'ApiGateway (jamais de types FastAPI exposés aux plugins) limite le coût d'un changement.
- **Alternatives** : Litestar, Starlette seul, Flask — voir la comparaison en 10§2.2. Aucune ne domine FastAPI sur l'ensemble des critères.
- **Serveur ASGI** : Uvicorn ; workers multiples possibles pour l'HTTP, l'état du Core restant mono-processus (02§2).

Statut : **VALIDATED** (DEC-P01 — validée en bloc par le commanditaire le 2026-11-28, journal d'architecture README §4.2, conformément à ARCH-008). L'ApiGateway est structuré de façon à rendre ce choix substituable.

## 2. API commune à tous les clients

Les principes sont dans [01 §3 P1-P2](01-technology-overview.md) ; les conventions techniques déjà spécifiées ne sont pas répétées ici :

| Sujet | Référence |
|---|---|
| Espaces de noms `/api/core/*` vs `/api/plugins/*` | arch. 10 §4, `ui/09-api.md` |
| Versioning d'API (majeure dans l'URL, coexistence par plugin) | API-VER-001 |
| Découverte (`/api/core/openapi.json`, `/api/plugins`, OpenAPI par plugin) | arch. 10 §7 |
| Format d'erreur commun (RFC 9457 inspiré, codes canoniques, `request_id`) | API-ERR-001/002 |
| Pagination, horodatage ISO 8601 UTC | 04-04 §5.3, TIME-001 |
| Authentification des principaux externes, refus par défaut | OQ-05, API-AUTH-001, [08](08-security-and-remote-access.md) |

**Règle (VALIDATED — DEC-T02)** : toute fonctionnalité accessible à un client l'est via cette API commune. Toute API spécifique à un client (ex. endpoint réservé au desktop) exige une justification technique documentée (capacité strictement liée à la machine hôte, cf. TQ-03) et passe quand même par l'ApiGateway.

## 3. Hébergement des fichiers statiques de l'UI web (VALIDATED — DEC-T04)

Angle mort identifié par l'audit : rien ne disait qui sert les assets du frontend. Proposition :

- **Le Core sert l'UI web** : le build de production du frontend (voir [04](04-frontend.md)) est un répertoire de fichiers statiques que l'ApiGateway expose (ex. `/ui/`), au même titre que ses autres routes. Ceci est une **extension de GLOB-001**, pas une exception : le serveur reste unique et possédé par le Core ; DEC-V07 (les plugins ne servent rien) n'est pas affectée.
- Le client desktop **embarque ses propres assets** dans le binaire Tauri (voir [05](05-desktop-client.md)) et ne dépend pas de ce service de statique.
- Conséquences à traiter à l'implémentation : cache headers et versioning d'assets (hash de contenu), CSP adaptée, aucune écriture dans l'arborescence servie pendant l'exécution. Détails tranchés : DEC-T15.
- En développement, le frontend est servi par l'outil de build avec proxy vers l'API du Core (convention déjà posée par `prompts/04-core-ui/04-01-ui-host-scaffold.md` §5.1).

## 4. MCP sur le même serveur

Le McpGateway est monté sur l'ASGI du serveur central (13§3.1) : un seul processus HTTP (GLOB-001). Le transport **stdio** en v1 et **Streamable HTTP/SSE** post-v1 conservent les statuts de [`documentation/architecture/13-mcp-gateway.md`](../architecture/13-mcp-gateway.md) ; l'accès distant MCP suit les mêmes règles que l'accès distant HTTP (OQ-05 tranchée : DEC-V23 ; exposition réseau tranchée : DEC-T09 — LAN sans TLS en v1).
