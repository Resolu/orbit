# Rapport 15-06 — Registre d'actions de vue et dispatch `invoke`

## 1. Statut proposé

**VALIDATED** (sous réserve de la revue humaine et du rejeu des tests d'invocation/erreur par l'orchestrateur).
Tous les critères d'acceptation sont couverts par un test exécuté ; aucune documentation n'a été modifiée et aucun commit n'a été fait.

## 2. Résumé

Le chaînon manquant entre un bouton `invoke` du descriptif et le code du plugin est livré :

- **SDK** : `ctx.ui.register_action(name, handler)` (Initialize seulement, nom validé, ledger réversible), `UiProvider.register_action/unregister_action` avec défauts fermés (`CapabilityUnavailable`), provider IPC côté plugin.
- **Core** : `ViewActionRegistry` (thread-safe, un handler par `(plugin_id, name)`, doublon refusé, retrait au cycle de vie), `SdkUiProvider` câblé au registre, `HostAgentBridge` qui enregistre un **stub distant** pour un plugin subprocess (le handler reste dans le processus du plugin).
- **Route** `POST /api/plugins/{plugin_id}/ui/invoke` : validation pydantic + UUID v4 + args bornés, permission de la vue CUI-317 évaluée **sans cache** à chaque appel, résolution `descriptif → registre`, timeout 30 s, une invocation par vue, idempotence par `invocation_id`, audit append-only, erreurs du plugin masquées.
- **IPC** : nouvelle opération `registry/registerAction` (`orbit.ipc/1`, famille `registry`), schéma typé et JSON Schema mis à jour ; l'invocation réutilise `invoke/call` avec `{args, invocation_id}` (l'`invocation_id` n'est jamais transmis au handler du plugin).
- **UI** : typage de la réponse d'invocation, exploitation du `payload` (conservé à travers le GET de rafraîchissement ciblé), toast localisé sur `status: failed`, état `loading`/désactivation du bouton et anti-double-clic.

## 3. Fichiers

### Créés

- `core/src/orbit/core/ui/view_actions.py` — `ViewActionRegistry`, `ViewActionDispatcher`, ledger d'idempotence, `ViewActionError`.
- `tests/unit/test_view_actions.py` — registre, proxy SDK, bridge IPC, dispatcher (20 tests).
- `tests/integration/test_view_action_dispatch.py` — activation réelle, dispatch, retrait au Stop, cycle de vie (2 tests).
- `tests/fixtures/ipc_action/orbit.plugin.yaml` et `plugin.py` — plugin subprocess enregistrant une action.
- `ui/tests/plugin-view-actions.spec.ts` — payload, échec, anti-double-clic (3 tests).

### Modifiés

- Core : `api/plugin_ui_routes.py`, `app.py`, `runtime/ipc_bridge.py`, `sdkhost/factory.py`, `sdkhost/providers.py`, `version.py`.
- SDK : `sdk/ui.py`, `sdk/_host.py`, `sdk/host/providers.py`, `sdk/host/agent.py`, `ipc/schema.py`, `sdk/version.py`, `sdk/pyproject.toml`.
- Schéma IPC : `schemas/ipc/orbit.ipc/1/families.schema.json`.
- UI : `services/view-descriptors.ts`, `components/plugin-view/PluginViewHost.vue`, `ViewNodeRenderer.vue`, `view-render-context.ts`.
- Tests : `tests/unit/test_plugin_ui_routes.py`, `tests/unit/test_ipc_schema.py`, `tests/unit/test_admin_api_settings.py`, `tests/unit/test_sdk_context.py`, `tests/integration/test_host_agent_ipc.py`, `tests/integration/test_plugin_view_contract.py`, `tests/integration/test_event_bus_wiring.py`, `tests/compatibility/test_version_matrix.py`.
- `uv.lock` (version SDK 1.11.0).

### Supprimés

Aucun.

## 4. Décisions d'implémentation

1. **Version SDK** : `register_action` est un ajout public rétro-compatible → SDK **1.11.0** (`sdk/version.py`, `core/version.py`, `sdk/pyproject.toml`, `uv.lock`).
2. **Conflit typé** : le catalogue fermé `ErrorCode` (arch. 10 §9) n'a pas de `CONFLICT`. Un doublon d'enregistrement ou une invocation déjà en cours répond donc `VALIDATION_FAILED` + HTTP **409** + `details.reason` (`duplicate`, `conflict`, `busy`), comme le conflit de révision des descriptifs.
3. **Réponse d'échec d'exécution** : une exception du handler ou un timeout renvoie HTTP 200 avec `{invocation_id, status: "failed", error: {code, message, plugin_id, request_id}}`. Les refus de contrat (UUID invalide, args hors bornes, action/vue/handler inconnus, permission refusée, conflit) restent des erreurs HTTP canoniques au format commun.
4. **Idempotence** : mémoire bornée (`invocation_id` → réponse, TTL 300 s, 128 entrées/plugin) avec empreinte `(plugin, vue, action, args)`. Un même `invocation_id` réutilisé pour une autre requête est un conflit, jamais un rejeu d'une réponse étrangère. Conséquence assumée : un descriptif qui réutilise un `invocation_id` fixe rejoue la réponse mémorisée pendant le TTL ; le plugin doit publier un nouvel `invocation_id` pour ré-exécuter.
5. **Concurrence** : un verrou asyncio par `(plugin, vue)` (une invocation à la fois). Une seconde invocation concurrente d'une autre `invocation_id` répond 409 `busy` (pas de file d'attente).
6. **Handler synchrone** : exécuté via `asyncio.to_thread` ; un handler asynchrone est attendu directement. Le timeout borne la requête, pas un thread bloquant : l'annulation est coopérative, un thread récalcitrant peut finir en arrière-plan, son résultat tardif est jeté (documenté dans `_execute`).
7. **Subprocess** : le Core ne reçoit qu'un stub ; `invoke/call` revient au Host Agent, qui exécute le handler local. `invocation_id` voyage dans l'enveloppe IPC pour la corrélation mais `IpcUiProvider.action_invoker` ne transmet que `args` au handler.
8. **Pas d'injection du payload dans le descriptif** : le Core ne modifie jamais le document publié ; la réponse est mémorisée côté Host (`payloads[invocation_id]`) et le plugin reste propriétaire de son `state`/`payloads`.

## 5. Résultats exacts des tests

- `tests/unit/test_view_actions.py` : **20 passed**.
- `tests/unit/test_plugin_ui_routes.py` : **22 passed**.
- `tests/integration/test_view_action_dispatch.py` : **2 passed**.
- `tests/integration/test_host_agent_ipc.py::test_view_action_handler_runs_in_the_plugin_process` : **1 passed** (vrai sous-processus `python -m orbit.sdk.host`, le pid répondu est celui du Host Agent).
- Lot ciblé (view actions, routes UI, dispatch, IPC, contrat de vue, schéma IPC, descriptifs, UiBridge) : **83 passed**.
- `scripts/run-tests.sh lint` : ruff check **All checks passed**, ruff format **334 files already formatted**, mypy **Success: no issues found in 175 source files**.
- Suite complète finale `scripts/run-tests.sh` : **1825 passed, 4 warnings, 543.40 s**, couverture totale **88 %**.
- Suite UI `scripts/run-tests.sh ui` : **584 passed** sur **52 fichiers** (49.67 s).
- Instabilités :
  - `tests/e2e/test_settings_page.py::…test_network_failure_shows_the_error_state_and_retry_recovers[chromium]` a échoué une fois en suite complète (avant la dernière exécution verte) puis **1 passed** en isolation ; instabilité préexistante du scénario réseau, sans lien avec 15-06.
  - Tests subprocess réputés instables relancés isolément (`test_runtime_manager_subprocess.py`, `test_plugin_manager_integration.py`) : **24 passed**.

## 6. Critères d'acceptation

| # | Verdict | Preuve |
|---|---|---|
| 1. Plugin enregistre une action, un clic déclenche le handler avec payload | **PASS** | `test_valid_action_runs_the_handler_and_returns_the_payload` (route), `test_registered_action_dispatches_and_is_withdrawn_at_stop` (bootstrap réel), `stores the invoke payload…` (UI) |
| 2. Refus typés et testés (permission, handler inconnu, vue inconnue, timeout, double invocation) | **PASS** | `test_permission_denied_is_audited_and_never_executes`, `test_unknown_action_and_unknown_handler_are_not_found`, `test_timeout_is_typed_and_bounded`, `test_same_invocation_id_never_runs_twice_and_is_memoized`, `test_one_concurrent_action_per_view` |
| 3. Exception du plugin sans fuite de stack/chemin/secret | **PASS** | `test_plugin_exception_is_masked_with_request_id` (unitaire) et `test_plugin_exception_is_masked_with_request_id` (HTTP) : réponse `PLUGIN_ERROR` + `request_id`, aucun `RuntimeError`, `boom` ni chemin |
| 4. Audit de chaque invocation | **PASS** | entrée `action.invoke` vérifiée en unitaire, en HTTP et dans `test_registered_action_dispatches_and_is_withdrawn_at_stop` |
| 5. Subprocess : handler dans le processus du plugin, ou limite explicite testée | **PASS (contrat réel)** | sous-processus réel : `test_view_action_handler_runs_in_the_plugin_process` (pid identique au Host Agent) ; côté Core, `test_action_registration_stores_a_remote_stub` vérifie le stub et le retour `invoke/call`. Pas d'E2E complet `OrbitApp` subprocess pour la route `invoke` (voir §8). |
| 6. Registre nettoyé au Stop/désactivation | **PASS** | `actions.resolve(...) is None` après passage à `INSTALLED` ; `test_lifecycle_removes_handlers_outside_serving_states` ; retrait IPC après `lifecycle/stop` |
| 7. `documentation/` intacte, aucun commit | **PASS** | `git status` : aucune modification sous `documentation/`, `next_step.md` non touché, aucun commit/push/stash |
| 8. Tous les tests passent, chiffres exacts au rapport | **PASS** | §5 : 1825 passed + 584 UI passed |

## 7. Divergences / adaptations signalées

- **`CONFLICT`** demandé par le prompt mais absent du catalogue fermé d'erreurs : utilisé `VALIDATION_FAILED` + HTTP 409 + `details.reason` (§4.2).
- **`status: "failed"`** est renvoyé en HTTP 200 avec un objet `error` masqué (§4.3) ; les refus de contrat restent des erreurs HTTP canoniques.
- La spécification 15-01 §6.4 définit `action.invoke` côté pont avec `result.status: "ok"|"error"` ; le pont UI existant (15-05) mappait déjà `completed` → `ok`. Le HTTP expose `completed`/`failed`, le pont convertit, sans second système.

## 8. Limites

- Le timeout d'un handler synchrone ne peut pas interrompre un thread Python : la réponse est bornée, le thread peut continuer (annulation coopérative documentée).
- La mémoire d'idempotence (300 s / 128) rejoue volontairement une réponse déjà calculée pour un `invocation_id` identique ; c'est le contrat demandé, mais un descriptif à `invocation_id` fixe ne ré-exécute l'action qu'après le TTL.
- Pas d'E2E complet de la route `invoke` à travers un `OrbitApp` en mode subprocess : le test subprocess réel couvre l'enregistrement et l'exécution côté plugin, et le test unitaire couvre le pont Core. L'assemblage complet est couvert indirectement par la suite d'intégration du runtime.
- L'UI est couverte en Vitest (pas de test Playwright dédié aux actions).

## 9. Points à décider

1. **Permission de navigation du manifeste** : le motif `^[a-z][a-z0-9._@-]*$` n'accepte pas les `:` d'une référence de capacité canonique (`kind:provider:name@major`), alors que `PermissionManager.evaluate` attend cette forme. Une vue qui déclare une permission réelle peut donc être refusée `INVALID_REFERENCE`. Constat préexistant (aussi présent pour les sessions web), hors périmètre 15-06, non corrigé.
2. Faut-il préférer HTTP 502/504 à HTTP 200 `status: failed` pour les erreurs d'exécution ? Le choix actuel suit la forme de réponse du prompt.
3. TTL et taille de la mémoire d'idempotence à figer (actuellement 300 s / 128 par plugin).
