# 10 — API Gateway

## 1. Principe (VALIDATED — DEC-V07)

**Un seul serveur web, possédé par le Core.** Les plugins n'hébergent jamais de serveur HTTP (GLOB-002) : ils déclarent des handlers, le Core les enregistre et les expose. Bénéfices : une seule surface d'authentification, un routage et un versioning cohérents, un contrôle total des permissions et de l'audit, aucun conflit de port.

## 2. Choix du framework web (VALIDATED — DEC-P01)

### 2.1 Besoins

| Besoin | Origine |
|---|---|
| Async natif (boucle asyncio unique, DEC-P02) | Modèle d'exécution |
| Routage dynamique à l'exécution (plugins activés/désactivés) | Cycle de vie |
| Déclaration de schémas de requête/réponse par les plugins | Contrats de capacités API (11) |
| Génération OpenAPI automatique (y compris par plugin) | Découvrabilité de l'écosystème |
| Validation des entrées avant d'atteindre le code plugin | Sécurité (17) |
| WebSocket (flux d'événements vers l'UI) | Design system (STREAM-*) |
| Emprunt de dépendances raisonnable | Maintenance |

### 2.2 Comparaison

| Critère | FastAPI (+Starlette/Uvicorn) | Litestar | Starlette seul | Flask | aiohttp | Django |
|---|---|---|---|---|---|---|
| Async natif | Oui (ASGI) | Oui (ASGI) | Oui | Non (WSGI, async limité) | Oui | Partiel |
| Validation/schémas | pydantic, natif | Structmsg/piccolos natif | Manuelle | Manuelle | Manuelle | Forms/DRF |
| OpenAPI | Automatique | Automatique | Manuelle | Extensions | Extensions | DRF |
| Routage dynamique (montage/démontage à chaud) | Moyen (routes montées à l'init ; nécessite un routeur racine redirigeant) | Moyen | Bon (routeur manipulable) | Moyen | Moyen | Non (URLconf statique) |
| Écosystème, recrutement, doc | Excellent | Bon | Excellent | Excellent | Correct | Excellent |
| Poids | Moyen | Moyen | Léger | Léger | Léger | Très lourd |
| WebSocket | Oui | Oui | Oui | Limité | Oui | Channels |

### 2.3 Recommandation : **FastAPI sur Uvicorn**

- La validation pydantic et l'OpenAPI automatique couvrent directement deux besoins structurels (contrats de capacités, découvrabilité) que Starlette seul imposerait de construire.
- Le point faible — routage dynamique — est neutralisé par un **routeur racine unique** : les routes plugins sont montées/démontées dans une table de dispatch gérée par le Core, pas dans la table du framework (§4). Le framework n'a alors besoin de connaître qu'un nombre fixe de patterns (`/api/plugins/{plugin_id}/{...path}`), ce qui élimine tout rechargement de la table de routage.
- Uvicorn (serveur ASGI) avec workers multiples si besoin ; la partie état Core reste mono-processus (02§2), les workers servent l'HTTP.

Réserve assumée : la version majeure de FastAPI évolue vite ; l'isolation dans l'ApiGateway (le Core n'expose jamais les types FastAPI aux plugins — les contrats SDK sont des types Orbit) limite le coût d'un changement futur.

## 3. Enregistrement des routes par un plugin

```python
# Dans on_initialize (07§3.4)
@ctx.api.register("GET", "/pulls", summary="Liste les PR suivies")
async def list_pulls(request: ApiRequest) -> ApiResponse: ...

# Déclaration explicite avec schémas (recommandé)
ctx.api.register(
    method="POST", path="/pulls/{owner}/{repo}/sync",
    handler=sync_pulls,
    request_schema=SyncRequest,          # pydantic model
    response_schema=SyncResult,
    summary="Déclenche une synchronisation",
)
```

- Les chemins sont **relatifs** : l'exposition réelle est `/api/plugins/<plugin-id>/<api-name>/v<major><path>` (l'`api-name` vient de la capacité `kind: api` du manifeste, 05).
- **API-REG-001 (MUST)** — L'enregistrement ne s'effectue que pendant Initialize (06) et échoue en dehors.
- **API-REG-002 (MUST)** — Une route déjà prise (méthode+chemin+version) pour le même plugin est rejetée à l'Initialize (MANIFEST-001).

## 4. Routage

```text
/api/plugins/{plugin_id}/{api_name}/v{major}/{...path}
```

- Le routeur racine du framework matche le pattern générique, l'ApiGateway **résout** `(plugin_id, api_name, major, path)` dans sa propre table (mise à jour à chaque transition de plugin, 06).
- Plugin inexistant → `404` documenté ; plugin présent mais inactif/en pause → `503` avec `Retry-After` et corps d'erreur standard (§8).
- Les routes internes du Core (administration, santé, découverte) vivent sous `/api/core/…` — même mécanisme, fournisseur `core`.

## 5. Conflits de routes

| Cas | Résolution |
|---|---|
| Deux routes identiques du même plugin | Rejet à l'Initialize (API-REG-002) |
| Deux plugins, mêmes chemins relatifs | **Aucun conflit possible** : préfixe par plugin-id |
| Un plugin déclare une capacité `api` de même nom à deux versions majeures | Autorisé : `…/pulls/v1/…` et `…/pulls/v2/…` coexistent (versioning par plugin, §6) |
| Collision avec une route Core | Impossible : espaces de noms disjoints (`/api/core/` vs `/api/plugins/`) |

## 6. Versioning d'API

- **Par plugin et par capacité** : la version majeure est dans l'URL (`v1`, `v2`), coexistence possible.
- Une capacité `api` **version 2** est une capacité distincte dans le CapabilityRegistry (11) ; l'autorisation est par version.
- Politique : une version majeure d'API est supportée tant que le plugin la déclare ; le Core n'impose pas de durée de dépréciation (rôle du fournisseur), mais expose la liste des versions actives dans la découverte (§7).

## 7. Découverte

- `GET /api/core/openapi.json` : spécification agrégée (Core + plugins actifs).
- `GET /api/plugins` : inventaire des plugins actifs et de leurs capacités `api` — **découverte ≠ autorisation** : l'inventaire est public, l'invocation est autorisée (ARCH-004).
- Par plugin : `GET /api/plugins/<id>/openapi.json` (généré à partir des schémas déclarés).

## 8. Authentification et permissions

| Appelant | Mécanisme | Statut |
|---|---|---|
| UI Orbit (même machine) | Jeton local émis par le Core (loopback) | VALIDATED (OQ-05, DEC-V23) |
| Client externe | Clé d'API / token par consommateur, définis dans la config du Core | VALIDATED (OQ-05, DEC-V23) |
| Client MCP | Canal MCP du Core (13) — n'utilise pas l'API HTTP des plugins directement | VALIDATED |

L'authentification **externe** est distincte des permissions **internes** (plugin ↔ capacité, [12](12-permissions-and-authorization.md)) :

- Le principal externe (`http-client:<nom>`) est un consommateur comme un autre dans l'AuthorizationRegistry : chaque route de plugin peut lui être accordée ou refusée.
- Défaut : **refus par défaut** (`deny by default`) pour les principaux externes ; l'UI locale dispose des accès de base.
- Chaque requête est journalisée : principal, route, décision, latence (12§7).

## 9. Gestion des erreurs — format commun

Toutes les réponses d'erreur, Core et plugins, suivent un format unique (inspiré RFC 9457 « problem details ») :

```jsonc
{
  "error": {
    "code": "CAPABILITY_UNAVAILABLE",       // code stable, catalogué
    "message": "Plugin 'github-connector' is paused.",
    "plugin_id": "github-connector",        // si applicable
    "request_id": "req_01H…",               // corrélation logs (03§6)
    "details": { }                          // optionnel, schématisé
  }
}
```

Codes canoniques : `NOT_FOUND`, `PLUGIN_INACTIVE`, `CAPABILITY_UNAVAILABLE`, `UNAUTHENTICATED`, `PERMISSION_DENIED`, `VALIDATION_FAILED`, `RATE_LIMITED`, `PLUGIN_ERROR`, `TIMEOUT`, `INTERNAL`.

- **API-ERR-001 (MUST)** — Une exception Python d'un plugin n'est jamais transmise brute au client : garde-fou proxy → `PLUGIN_ERROR` + `request_id`, détails dans les logs du plugin (ERR-003 côté UI).
- **API-ERR-002 (MUST)** — Le garde-fou n'expose ni stack trace ni chemins système.

## 10. Réponses et formats communs

- JSON UTF-8 par défaut ; `Content-Type` respecté.
- Pagination standard (`limit`/`cursor`), définie au niveau des conventions, appliquée par les plugins qui paginent (recommandation SDK).
- Horodatage ISO 8601 UTC (TIME-001 côté UI).
- WebSocket de plugins : `/api/plugins/<id>/…/ws` possible (register_websocket, 07§3.4 du SDK) ; events push via l'EventBus → UI (STREAM-*). Ces routes suivent le routage normal des capacités API et sont **distinctes** du canal d'administration `/api/core/events` (§10bis).

## 10bis. WebSocket d'administration `/api/core/events` (VALIDATED — DEC-T05, DEC-T15)

En complément des routes WebSocket de plugins (§10), le Core expose un **canal d'événements unique et multiplexé** vers les clients (UI web, desktop, Android), spécifié en détail dans [`../technology/07-client-server-communication.md`](../technology/07-client-server-communication.md) §2 :

- **Route unique** : `/api/core/events` (authentification §8) — elle multiplexe tous les types d'événements (états de plugins, santé, notifications, configuration, monitoring…) ; le filtrage par permissions du client est effectué **côté Core** (le WebSocket n'expose jamais de décisions d'autorisation précalculées — ARCH-004).
- **Enveloppe** : JSON `{seq, type, ts, payload}` (DEC-T15), horodatage ISO 8601 UTC (TIME-001).
- **Connexion** : heartbeat / ping-pong ~30 s ; tampon d'envoi borné, client lent déconnecté puis resynchronisé.
- **Resynchronisation** (DEC-T13) : à la reconnexion, le client transmet son curseur (dernier `seq`) ; le Core rejoue les événements manqués depuis le journal borné (DEC-V24) ; au-delà de la borne, le client se réconcilie par GET.

## 11. Plugins subprocess (cohérence garantie)

Pour un plugin subprocess, la chaîne est identique : la route est enregistrée via IPC (09§4.1), le handler est invoqué par JSON-RPC. L'ApiGateway ne connaît qu'une différence : le handler est un **invocateur distant** avec un surcoût de latence et un mode de défaillance supplémentaire (`PLUGIN_UNREACHABLE` → 503). Côté consommateur, aucune différence visible : même préfixe, même auth, même format d'erreur.

## 12. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| API-REG-001 | Enregistrement des routes uniquement en Initialize | MUST | PROPOSED |
| API-REG-002 | Route dupliquée d'un plugin rejetée à l'enregistrement | MUST | PROPOSED |
| API-RT-001 | Table de dispatch Core distincte de la table du framework | MUST | PROPOSED |
| API-VER-001 | Version majeure d'API dans l'URL, coexistence par plugin | MUST | PROPOSED |
| API-AUTH-001 | Refus par défaut pour les principaux externes | MUST | PROPOSED |
| API-ERR-001 | Jamais d'exception brute transmise au client | MUST | PROPOSED |
| API-ERR-002 | Pas de stack trace ni de chemin système dans les réponses | MUST | PROPOSED |
| API-IPC-001 | Plugins subprocess exposés via le même schéma de routes | MUST | PROPOSED |
