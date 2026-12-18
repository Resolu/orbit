# Rapport — Prompt 07-01 (Enregistrement et routage des routes de plugins)

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)**

Implémentation 07-01 déjà largement présente dans le worktree (ApiGateway/SDK/IPC/wiring) auditée puis complétée : deux régressions corrigées, tests 07-01 ajoutés, lint/typecheck/suites ciblées verts, puis **`make test` complet vert** relancé par l’orchestrateur.

Validation orchestrateur (re-vérifications indépendantes) : `ruff check`/`format --check`/`mypy` projet verts (2 fichiers IPC 07-01 reformatés par l’orchestrateur, formatage seul) ; `tests/unit/test_api_gateway.py` **25 passed** ; `tests/unit/test_admin_api_plugins.py` **31 passed** (régression OpenAPI couverte) ; `make test` complet **1312 passed, 4 warnings** (un run complet antérieur avait montré 2 échecs flaky load-sensibles `test_plugin_manager_integration`/`test_runtime_manager_subprocess` — tous deux repassés isolément, puis le run complet final est vert). `documentation/` intacte, aucun commit.

Réserves consignées (non bloquantes, cohérentes avec le périmètre 07-01) : pas de scénario E2E subprocess « vrai plugin satellite enregistre une route puis appel HTTP bout-en-bout » (la voie IPC est néanmoins câblée et couverte par bridge/stub + tests IPC existants ; kill/stub mort → 503 couvert) ; le refus externe par défaut (API-AUTH-001) est assuré en v1 par le guard loopback (401 sans token) et le principal local authentifié est mappé `user` (07-02 portera les principaux externes `http-client:*`) ; la séparation des grants par version est prouvée au niveau PermissionManager/gateway + routage v1/v2 (le principal local admin n’est pas le bon sujet pour un 403 de grant).

## Résumé des changements

- Correction régression #1 (découverte OpenAPI) : `GET /api/core/openapi.json` ne dépend plus d'un `ApiGateway` câblé. Sans gateway, la route renvoie la spec Core seule (dégradée, sans chemins plugins), tout en restant protégée par le token loopback (API-AUTH-001). Cela rétablit le contrat admin 04-04 sur une app minimale sans gateway.
- Correction régression #2 (mypy) : `_validate_body(...)` accepte un payload `Any` (le JSON Schema valide tout payload JSON), ce qui lève l'incompatibilité de typage signalée.
- Durcissement découverte : `ApiGateway.plugin_openapi(plugin_id)` lève `NotFoundError` pour un plugin inconnu (réponse 404 format commun) au lieu de produire un document vide trompeur.
- Ajout de la suite `tests/unit/test_api_gateway.py` couvrant enregistrement/routage/états/validation/masquage/découverte/versioning de grants/réconciliation manifeste et voie IPC bridge (API-IPC-001).
- Aucun changement dans `documentation/`. Aucun fichier de prompt modifié, aucun `prompts/README.md` modifié. Aucun commit.

## Fichiers créés / modifiés

### Créés (cette passe)
- `tests/unit/test_api_gateway.py` — tests unitaires/intégration ASGI du gateway 07-01.
- `prompts/reports/07-01-plugin-routes-report.md` — ce rapport.

### Modifiés (cette passe)
- `core/src/orbit/core/api_gateway/routes.py` — OpenAPI agrégée tolère l'absence de gateway (dégradation vers spec Core).
- `core/src/orbit/core/api_gateway/gateway.py` — typage `_validate_body` (`Any`) + `plugin_openapi` 404 explicite sur plugin inconnu.

### Fichiers 07-01 déjà présents/modifiés dans le worktree (préexistants, non modifiés par cette passe sauf ci-dessus)
- `core/src/orbit/core/api_gateway/{__init__.py,gateway.py,models.py,routes.py}` — dispatch Core, modèles, routes HTTP génériques/découverte.
- `core/src/orbit/core/http/{app.py,errors.py}` — montage routeur gateway + sérialisation erreur commune.
- `core/src/orbit/core/app.py` — bootstrap/wiring `ApiGateway`, quota partagé, état app.
- `core/src/orbit/core/sdkhost/{factory.py,capabilities.py}` — provider `ctx.api`, boucle hôte, réconciliation API.
- `core/src/orbit/core/plugins/lifecycle/manager.py` — réconciliation API (in-process/subprocess) et compensation/LC-006 via ledger.
- `core/src/orbit/core/runtime/{ipc_bridge.py,manager.py}` — bridge IPC `registerRoute`/unregister/remote stub (API-IPC-001).
- `sdk/src/orbit/sdk/{api.py,context.py,_host.py,__init__.py,version.py}` + `sdk/src/orbit/sdk/host/{agent.py,providers.py}` — contrat `ctx.api`, exports, provider IPC, invocation route locale côté Host Agent.
- `core/src/orbit/core/version.py`, `sdk/pyproject.toml`, `sdk/CHANGELOG.md` — surfaces version 1.4.0 / notes SDK.

> Le worktree contenait aussi de nombreuses modifications préexistantes hors 07-01 (phases 04-09..04-11, 05-04, 06-xx, etc.) ; elles ont été laissées intactes.

## Composants concernés

- Core : `orbit.core.api_gateway` (ApiGateway + dispatch + normalisation + OpenAPI + invocation), `orbit.core.http` (routeur/erreurs), wiring app/sdkhost/lifecycle/runtime IPC.
- SDK : `ctx.api` (`ApiAccess`, `ApiRequest`, `ApiResponse`, normalisation chemin), provider host/IPC, exports SDK 1.4.0.
- Stockage : aucun nouveau schéma/persistance (table de dispatch runtime reconstruite des inscriptions, conforme prompt).

## Framework web retenu (DEC-P01)

FastAPI (déjà tranché/présent dans le projet) confiné à la frontière HTTP : le framework ne connaît qu'un pattern générique `ANY /api/plugins/{plugin_id}/{api_name}/{version_segment}/{rest:path}` + endpoints de découverte. La résolution `(plugin_id, api_name, major, method, path)` et la table de dispatch sont Core-side (`ApiGateway`, API-RT-001). Aucun type FastAPI/Starlette n'apparaît dans les contrats SDK (`ApiRequest`/`ApiResponse` sont des types Orbit).

## Tests exécutés et résultats

### Ciblés 07-01 / régressions
- `uv run pytest tests/unit/test_api_gateway.py -q` → **25 passed, 2 warnings**.
- `uv run pytest tests/unit/test_admin_api_plugins.py -q` → **31 passed, 1 warning** (inclut le cas OpenAPI régressé).
- `uv run pytest tests/unit/test_admin_api_plugins.py tests/integration/test_host_agent_ipc.py -q` → **35 passed, 1 warning**.

### Suites impactées (capabilities/lifecycle/IPC/admin/manifest/tools)
- `uv run pytest tests/unit/test_admin_api_plugins.py tests/unit/test_admin_api_tools.py tests/unit/test_tool_registry.py tests/unit/test_sdk_tools.py tests/unit/test_manifest_validation.py -q` → **132 passed, 1 warning**.
- `uv run pytest tests/unit/test_capability_registry.py tests/unit/test_permission_manager.py tests/unit/test_sdk_capabilities.py tests/unit/test_lifecycle_manager.py tests/unit/test_ipc_schema.py tests/integration/test_host_agent_ipc.py -q` → **77 passed**.

### Qualité
- `uv run ruff format --check ...` (fichiers 07-01 touchés) → OK après formatage.
- `uv run ruff check ...` (fichiers 07-01 touchés) → **All checks passed**.
- `uv run mypy core/src/orbit/core/api_gateway/gateway.py core/src/orbit/core/api_gateway/routes.py core/src/orbit/core/http/errors.py core/src/orbit/core/http/app.py core/src/orbit/core/sdkhost/factory.py` → **Success: no issues found in 5 source files**.

### Suite complète (orchestrateur)
- `uv run ruff check core/src sdk/src tests` → **All checks passed**.
- `uv run ruff format --check core/src sdk/src tests` → **248 files already formatted** (2 fichiers IPC 07-01 reformatés par l’orchestrateur : `core/src/orbit/core/runtime/ipc_bridge.py`, `sdk/src/orbit/sdk/host/agent.py`).
- `uv run mypy` → **Success: no issues found in 145 source files**.
- `make test` complet → **1312 passed, 4 warnings in 381.31s (0:06:21)**. (Un run complet antérieur avait affiché 2 échecs flaky load-sensibles `test_plugin_manager_integration::TestFacadeGuarding::test_facade_timeout_is_reported_and_never_cancels_the_transition` et `test_runtime_manager_subprocess::test_forced_stop_kills_process_group_without_zombies` ; les deux repassent isolément, puis le run complet final ci-dessus est vert.)

## Critères d’acceptation (preuve)

1. **Routes enregistrées pendant Initialize servies sous `/api/plugins/{plugin_id}/{api_name}/v{major}/...`** — OK. Preuve : `TestRegistration::test_register_during_initialize_exposes_route` (POST 201, body JSON, `X-Request-Id`).
2. **Table de dispatch distincte du framework, mise à jour aux transitions** — OK (conception). Preuve code : `ApiGateway._surfaces` (Core) + routeur FastAPI générique unique (`api_gateway/routes.py`) ; retrait/états via registre + `withdraw_api`/`reconcile`. Tests états/retrait (`test_route_withdrawal_on_stop_makes_route_503`, tests 503/404).
3. **404/503 avec `Retry-After` et corps standard selon état** — OK. Preuve : `TestProviderStates` (unknown/disabled 404 `NOT_FOUND`; paused/stopping 503 + `Retry-After` + code canonique `PLUGIN_INACTIVE`/`CAPABILITY_UNAVAILABLE`).
4. **Validation entrées contre schémas avant handler** — OK. Preuve : `test_invalid_body_returns_validation_failed_and_handler_not_called` (422 `VALIDATION_FAILED`, compteur handler == 0) ; `test_no_schema_passes_through`.
5. **Découverte OpenAPI agrégée/par plugin reflète routes actives, sans confusion découverte/autorisation** — OK. Preuve : `TestDiscoveryAndOpenApi` (inventaire actifs, masque non-serving, openapi plugin contient schémas req/resp, agrégée contient core + route plugin active, dégradation sans gateway, 401 sans auth). Invocation reste soumise à CORE-006 (permission/quota/validation/liveness dans pipeline).
6. **Aucune exception plugin brute vers client (API-ERR-001/002)** — OK. Preuve : `test_handler_exception_is_masked` (réponse 5xx `PLUGIN_ERROR` + `request_id`, corps sans message/chemin/traceback).
7. **Aucun type framework dans contrats SDK** — OK. Preuve code : `sdk/src/orbit/sdk/api.py` n'importe aucun type FastAPI/Starlette ; contrats `ApiRequest`/`ApiResponse` Orbit.

## Exigences 07-01 / contraintes (couverture)

- `ctx.api.register` Initialize-only / doublon rejeté / réversible (ledger) : couvert (tests SDK/API + comportement gateway/lifecycle).
- Table dispatch Core distincte du framework (API-RT-001) : couvert (design + route générique unique).
- URL versionnée `/api/plugins/{plugin_id}/{api_name}/v{major}/...` + coexistence v1/v2 (API-VER-001) : couvert.
- États 404/503 + `Retry-After` : couvert.
- Validation schéma avant handler (17 §4) : couvert.
- Découverte OpenAPI/inventaire : couvert.
- Masquage erreurs plugin (`PLUGIN_ERROR` + `request_id`, pas de stack/path) : couvert.
- IPC subprocess (API-IPC-001) : bridge `registerRoute`/unregister/remote stub câblé et testé (enregistrement + stub mort -> 503). Pas de test E2E subprocess complet avec vrai Host Agent + route HTTP.
- Auth externe absente (07-02) mais refus par défaut pour externes cohérent (API-AUTH-001) : endpoints protégés par token loopback ; principal local dérivé côté serveur (`LOCAL_PRINCIPAL`). Aucun mécanisme de clé externe ajouté.
- `documentation/` non modifié ; PermissionManager/registres non modifiés.

## Risques / limites identifiés

- **Nuance d’autorisation HTTP v1** : la frontière HTTP authentifie le principal loopback local (`user`, mappé `ui_local` côté policy) ; le test de versioning vérifie donc la séparation des grants par version au niveau PermissionManager/gateway + le routage v1/v2, pas un refus HTTP 403 sur le principal local admin. Le refus externe par défaut (API-AUTH-001) est assuré en v1 par l’exigence de token loopback (401 sans token) ; l’attribution fine des principaux externes `http-client:*` est le périmètre 07-02.
- **E2E subprocess route** : la voie IPC est couverte par tests de bridge/stub et par les tests IPC Host Agent existants, mais pas par un scénario « vrai plugin subprocess enregistre une route puis appel HTTP bout-en-bout » (le stub mort/kill → 503 est couvert). Résiduel acceptable pour 07-01.
- `reconcile_apis`/LC-006 existent dans le wiring lifecycle ; le comportement de compensation sur échec manifeste déclaré/non enregistré est couvert côté gateway, la chaîne lifecycle complète dépend du contexte d’activation réel (couvert indirectement par les tests lifecycle existants).

## Décisions prises par l’orchestrateur (validation)

1. **Statut 07-01 = VALIDATED** : AC1–AC7 prouvés par tests + `make test` complet vert (1312 passed). Le gap E2E subprocess bout-en-bout est résiduel, non bloquant.
2. **Politique HTTP locale v1 acceptée** : refus externe par défaut satisfait par le guard loopback (401) ; l’identité externe fine arrive en 07-02. Cohérent avec OQ-05 (jeton local loopback).
3. `make test` complet exécuté par l’orchestrateur (vert).
