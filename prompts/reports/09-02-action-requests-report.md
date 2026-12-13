# Rapport 09-02 — Demandes d'action (notifications interactives)

| | |
|---|---|
| **Prompt** | 09-02 — Demandes d'action (notifications interactives) |
| **Phase** | 09 — Notifications |
| **Statut proposé** | **VALIDATED** (2026-12-11, décision orchestrateur) |
| **Date** | 2026-12-12 |
| **Aucun commit** | oui (tout reste non commité) |
| **`documentation/`** | intacte (aucune modification) |

> **Revue orchestrateur (2026-12-11)** : `ruff`/`format`/`mypy` projet verts (rejoués, 286 fichiers / 162 sources),
> tests ciblés `test_action_requests` + `test_action_requests_flow` **28 passed** (rejoués),
> `make test` complet **1476 passed** (rejoué). Points acceptés : relais par événement seul avec file
> persistante et rejeu (au-plus-une-fois documenté), pas d'annulation HTTP admin (CUI-1310 la réserve
> à l'émetteur vérifié), IPC/subprocess non couvert (comme `notify`), expiration à granularité 1 s
> (compte à rebours = UI 09-03).

## 1. Résumé

Implémentation complète du cycle de vie des demandes d'action côté Core et SDK :

- `ctx.ui.notify.request({ title, actions, body?, priority?, expires_at?, context?, level? }) → request_id`
  et `ctx.ui.notify.cancel(request_id)` (SDK 1.8.0, ajout MINOR rétrocompatible).
- Machine à états `pending → accepted | rejected | expired | cancelled` (ui 13 §5),
  transitions réservées (CUI-1310), réponse unique et idempotente côté Core
  (CUI-1309), expiration Core (CUI-1312), annulation par l'émetteur seulement.
- Le Core n'exécute jamais l'action (CUI-1308) : il relaie `request_id`,
  `action_id`, état final et horodatage au plugin émetteur par événement
  `event.<plugin_id>.notification.request.resolved` sur son propre espace
  d'événements (PERM-001), avec **file persistante** et rejeu à l'activation :
  une réponse vers un plugin arrêté n'est jamais perdue.
- Persistance dans `orbit.db` (migration 9, table `action_requests`), historique
  `answered_at`/`answered_by`/action conservé (CUI-1311/1315).
- Validation des cibles de navigation (CUI-1317/1318) contre le registre de
  vues (03-02) et `ui.notifications[].targets` (UI-EVOL-03), avec application
  du champ `permission` des vues.
- Événement `core.notification.request.resolved` et API d'administration
  (réponse accept/reject idempotente, liste par état, détail, audit PERM-007).

## 2. Fichiers

### Créés

| Fichier | Rôle |
|---|---|
| `core/src/orbit/core/notifications/requests.py` | Machine à états, store `action_requests`, expiration, relais persistant, validation des cibles, audit |
| `tests/unit/test_action_requests.py` | 24 tests unitaires (cycle, idempotence, expiration, annulation, relais, cibles, redémarrage, audit) |
| `tests/integration/test_action_requests_flow.py` | 4 tests d'intégration SDK → API admin → relais |
| `prompts/reports/09-02-action-requests-report.md` | ce rapport |

### Modifiés

| Fichier | Changement |
|---|---|
| `core/src/orbit/core/storage/core_db.py` | Migration 9 `action-request-lifecycle` : reconstruction en place de `action_requests` (placeholder de la migration 1), index |
| `core/src/orbit/core/notifications/store.py` | `NotificationStore.update_request_state(...)` (projection de la décision) |
| `core/src/orbit/core/notifications/center.py` | `NotificationCenter.resolve_request(...)` : persiste l'état final et publie `core.notification.request.resolved` |
| `core/src/orbit/core/notifications/__init__.py` | Exports 09-02 |
| `core/src/orbit/core/ui/bridge.py` | `UiBridge.notification_targets(plugin_id)` (lecture additive de `ui.notifications[].targets`) |
| `core/src/orbit/core/events/model.py` | `NotificationRequestResolvedData` + enregistrement au catalogue |
| `core/src/orbit/core/api/events_ws.py` | `core.notification.request.resolved` dans la liste blanche UI |
| `core/src/orbit/core/api/models.py` | `ActionRequestModel`, `ActionRequestListResponse`, `ActionRequestResponse`, `ActionRequestRespondBody` |
| `core/src/orbit/core/api/service.py` | Endpoints de service réponse/liste/détail, dépendance `action_request_manager` |
| `core/src/orbit/core/api/routes.py` | Routes `/api/core/notifications/requests[…]` déclarées avant `/{notification_id}` |
| `core/src/orbit/core/sdkhost/providers.py` | `SdkUiProvider.notify_request` / `cancel_request` (identité vérifiée) |
| `core/src/orbit/core/sdkhost/factory.py` | Injection du gestionnaire dans le provider UI |
| `core/src/orbit/core/app.py` | Instanciation/enregistrement de `ActionRequestManager`, `UiBridge` partagé, câblage admin/SDK |
| `core/src/orbit/core/defaults.py` | `DEFAULT_ACTION_REQUEST_EXPIRATION_INTERVAL_SECONDS = 1.0` |
| `core/src/orbit/core/permissions/audit.py` | Actions d'audit `notification.request.resolved/cancelled/expired` |
| `core/src/orbit/core/version.py` | `ORBIT_SDK_VERSION = "1.8.0"` |
| `sdk/src/orbit/sdk/ui.py` | `notify.request`, `notify.cancel`, `ACTION_STYLES` |
| `sdk/src/orbit/sdk/_host.py` | Méthodes par défaut `notify_request`/`cancel_request` du `UiProvider` |
| `sdk/src/orbit/sdk/__init__.py` | Export `ACTION_STYLES` |
| `sdk/src/orbit/sdk/version.py`, `sdk/pyproject.toml`, `sdk/CHANGELOG.md` | SDK 1.8.0 |
| `tests/unit/test_sdk_context.py`, `tests/unit/test_admin_api_settings.py` | Version SDK épinglée 1.8.0 |
| `tests/integration/test_event_bus_wiring.py` | Ordre d'arrêt attendu avec `action-requests` |

## 3. Architecture

### Machine à états et idempotence

- États : `pending`, `accepted`, `rejected`, `expired`, `cancelled`
  (`NotificationRequestState`, déjà livré en 09-01).
- La transition est un `UPDATE … WHERE request_id = ? AND state = 'pending'`
  atomique (`ActionRequestStore.transition`) sous verrou du gestionnaire.
  Un second clic, une seconde vue ou une requête dupliquée trouvent
  `rowcount = 0` : l'état enregistré est renvoyé (`changed=False`), sans
  seconde transition ni second événement (CUI-1309). Le Core est la barrière,
  pas seulement l'UI.
- Acteurs : la réponse humaine via l'API admin, l'expiration par le Core,
  l'annulation par le plugin émetteur uniquement (CUI-1310). Toute autre
  annulation est refusée (`ActionRequestForbiddenError`), journalisée
  (logging) et auditée (`result=denied`).

### Relais

- À la résolution, le Core publie `event.<plugin_id>.notification.request.resolved`
  avec `{request_id, notification_id, source, state, action_id, answered_at,
  answered_by, resolved_at}`. Le plugin s'y abonne via
  `ctx.events.subscribe("event.<plugin_id>.notification.request.resolved", …)`
  sans grant (espace d'événements propre, PERM-001).
- Le relais est enregistré dans `action_requests.relay_state`
  (`pending`/`delivered`) : si le plugin n'est pas actif, la ligne reste
  `pending` et est rejouée à la prochaine activation (`plugin.*.state.changed`
  → `active`/`degraded`) ou au démarrage du Core (`flush_relays`).
- Le Core ne fait qu'un relais : il n'interprète jamais `action_id` et
  n'exécute aucune action (CUI-1308, ARCH-001).

### Expiration

- Balayage Core toutes les secondes (`DEFAULT_ACTION_REQUEST_EXPIRATION_INTERVAL_SECONDS`)
  + `expire_due()` immédiat au démarrage : les `expires_at` persistés sont
  réévalués après redémarrage (pas de minuterie par demande, pas de perte).
- Comparaison des horodatages parsés (UTC, gère `Z` et offset), pas une
  comparaison de chaînes.
- À l'échéance : état `expired`, notification projetée `expired` (boutons
  invalides côté données), badge recalculé (`pending_critical_requests`),
  plugin émetteur notifié par le relais (CUI-1312). Le compte à rebours
  (< 1 min) reste un rendu UI (09-03, CUI-1313).

### Validation des cibles

- Forme canonique : `context = {"target": {"plugin_id", "view_id", "params"}}`.
  Une chaîne nue, une URL libre, un `view_id` contenant `/` ou `://`, un champ
  inconnu ou une cible d'un autre plugin sont invalides.
- `params` : au plus 16 clés `[a-z][a-z0-9_.-]*`, valeurs scalaires simples ou
  listes bornées (32 éléments, 256 caractères par chaîne), refus du markup,
  des caractères de contrôle et des séparateurs de commande (CUI-1318).
- Résolution : vue enregistrée dans `UiBridge` pour le plugin émetteur, route
  présente dans `ui.notifications[].targets` si un manifeste est attaché,
  plugin actif, puis `permission` de la vue évaluée pour le principal UI local
  `user` via le `PermissionManager` (aucun cache, CAP-005).
- Une cible invalide est marquée `target_valid=False` + `target_error`, la
  demande reste consultable, et `resolve_target` refuse toujours de la suivre.

### Persistance, historique et audit

- `action_requests` (migration 9) : `request_id` (= id de la notification),
  `source`, `state`, `action_id`, `context`, `target_valid`, `target_error`,
  `created_at`, `expires_at`, `answered_at`, `answered_by`, `resolved_at`,
  `relay_state`, `relayed_at`.
- `CUI-1315` : la purge des notifications informatives livrée en 09-01 ne
  touche jamais les demandes ; aucune purge des décisions humaines n'est
  exposée.
- Audit PERM-007 : réponse humaine, annulation (acceptée ou refusée) et
  expiration sont ajoutées à l'`AuditLog` append-only.

## 4. Tests exécutés et résultats exacts

```text
uv run pytest tests/unit/test_action_requests.py -q --no-cov
→ 24 passed in 0.42s

uv run pytest tests/integration/test_action_requests_flow.py -q --no-cov
→ 4 passed in 1.03s

uv run ruff check core/src sdk/src tests
→ All checks passed!

uv run ruff format --check core/src sdk/src tests
→ 286 files already formatted

uv run mypy
→ Success: no issues found in 162 source files

make test   (lint + typecheck + pytest complet)
→ 1476 passed, 4 warnings in 446.47s (0:07:26)
```

Aucun échec, aucun test flaky observé sur la dernière exécution complète.

## 5. Mapping des critères d'acceptation

| AC | Statut | Preuve |
|---|---|---|
| AC1 `notify.request` crée une demande persistée avec `request_id` et source vérifiée | PASS | `test_request_is_persisted_pending_with_verified_source` ; `test_full_cycle_request_answer_relay_and_history` (source `plugin:demo-plugin`) ; `create_requires_source_and_actions` |
| AC2 Cycle de vie strict, transitions non autorisées refusées et journalisées | PASS | `test_foreign_plugin_cannot_cancel_and_is_logged`, `test_cancel_after_answer_is_refused`, `test_second_answer_is_idempotent_and_does_not_transition` |
| AC3 Une seule réponse valide, réponses ultérieures idempotentes | PASS | `test_second_answer_is_idempotent_and_does_not_transition`, `test_second_answer_is_idempotent` (intégration, HTTP) |
| AC4 Le Core n'exécute jamais l'action ; relais testé côté plugin | PASS | `test_full_cycle_request_answer_relay_and_history` (événement `event.demo-plugin.notification.request.resolved` reçu par l'abonné), `test_stopped_plugin_keeps_the_response_queued`, `test_plugin_activation_replays_the_queued_relay` |
| AC5 Expiration et annulation par seuls acteurs autorisés ; plugin notifié à l'expiration | PASS | `test_expiration_transitions_and_notifies_emitter`, `test_future_deadline_is_untouched`, `test_emitter_cancels_its_request`, `test_foreign_plugin_cannot_cancel_and_is_logged` |
| AC6 Demandes et historique survivent aux redémarrages Core/plugin | PASS | `test_pending_request_and_history_survive_a_restart` |
| AC7 Cibles validées contre le registre ; URL libre toujours rejetée | PASS | `test_valid_target_resolves_to_the_registered_route`, `test_invalid_targets_are_never_followed_but_stay_consultable` (vue inexistante, autre plugin, URL, params non bornés, markup, chemin), `test_undeclared_route_is_refused`, `test_view_permission_is_applied_at_resolution` |
| AC8 Aucune documentation modifiée ; aucun commit | PASS | `git status documentation/` vide ; aucun commit effectué |

### Couverture des cas §8

| Cas §8 | Test |
|---|---|
| Cycle complet émission → pending → réponse admin → accepted → événement → plugin → historique | `test_full_cycle_request_answer_relay_and_history` |
| Double réponse (deux vues/double-clic) | `test_second_answer_is_idempotent_and_does_not_transition`, `test_second_answer_is_idempotent` |
| Expiration | `test_expiration_transitions_and_notifies_emitter` |
| Annulation autre plugin / émetteur | `test_foreign_plugin_cannot_cancel_and_is_logged`, `test_emitter_cancels_its_request` |
| Cible invalide | `test_invalid_targets_are_never_followed_but_stay_consultable` (6 variantes paramétrées) |
| Survie aux redémarrages | `test_pending_request_and_history_survive_a_restart` |
| Réponse à un plugin arrêté | `test_stopped_plugin_keeps_the_response_queued`, `test_plugin_activation_replays_the_queued_relay` |

## 6. Écarts, limites et divergences

1. **Structure des tests** : le prompt cite `tests/notifications/action_requests/` ;
   le dépôt organise les tests par nature (`tests/unit/`, `tests/integration/`).
   J'ai suivi la structure existante : `tests/unit/test_action_requests.py` et
   `tests/integration/test_action_requests_flow.py`.
2. **Relais = événement seul** (pas de callback SDK) : conforme à la formulation
   « événement ou callback » d'UI-EVOL-02 et à la doc (« relayée … via
   l'EventBus »). L'événement dédié est `event.<plugin_id>.notification.request.resolved`.
3. **Subprocess/IPC** : `notify.request`/`cancel` ne sont pas disponibles via
   `orbit.ipc/1` (le provider IPC hérite du défaut `CapabilityUnavailable`),
   comme `notify` en 09-01 : aucun canal de notification n'existe dans le
   protocole IPC v1. Les plugins in-process sont couverts.
4. **Annulation côté API admin** : non exposée en HTTP. CUI-1310 réserve
   l'annulation au plugin émetteur ; une route admin acceptant un `plugin_id`
   fourni par l'appelant permettrait l'usurpation. L'annulation passe par le
   SDK (identité vérifiée). La liste, le détail et la réponse humaine sont,
   eux, exposés en HTTP.
5. **Granularité d'expiration** : balayage à 1 s (configurable par le
   constructeur, `None` pour les tests) ; l'évaluation au démarrage est
   immédiate. Le compte à rebours précis reste l'UI 09-03.
6. **Permission de vue** : évaluée pour le principal UI local `user`
   (arch. 12 §3, « wide reading ») au moment de la résolution ; une cible
   valide à l'émission peut devenir interdite plus tard, et
   `resolve_target` la refuse alors.
7. **Relais sans acquittement** : l'événement est marqué `delivered` à la
   publication réussie pendant que le plugin est actif. Un arrêt brutal juste
   après la publication n'est pas acquitté (au-plus-une fois), ce qui est le
   comportement documenté d'un bus d'événements ; aucune perte silencieuse
   avant publication.

## 7. Décisions nécessitant une validation humaine

1. **Mécanisme de relais** : événement `event.<plugin_id>.notification.request.resolved`
   (espace propre du plugin, sans grant) + file persistante/rejeu, plutôt qu'un
   callback SDK ou un événement `core.*` nécessitant une permission.
2. **Comportement vers un plugin arrêté** : file persistante en base, rejeu à
   l'activation et au démarrage ; jamais de suppression.
3. **Pas d'annulation HTTP admin** (réservée au SDK émetteur) — interprétation
   stricte de CUI-1310.
4. **SDK 1.8.0** : ajout MINOR rétrocompatible (`notify.request`, `notify.cancel`,
   `ACTION_STYLES`).
5. **Support IPC/subprocess** des demandes d'action : non couvert en v1
   (limitation du protocole `orbit.ipc/1`), à arbitrer si nécessaire.

## 8. Divers

- Aucune correction documentaire n'est proposée : la documentation lue
  (ui 13, arch. 05/07, component-api, journal des décisions) est cohérente avec
  l'implémentation.
- Aucun commit, push, stash, checkout ni reset n'a été exécuté.
- Les ~170 modifications non commitées des phases précédentes sont préservées.
