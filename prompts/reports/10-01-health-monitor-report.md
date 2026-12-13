# Rapport — Prompt 10-01 (HealthMonitor)

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** — les critères AC1–AC8 sont couverts et
prouvés par des tests réels : `ruff check`, `ruff format --check` et `mypy` verts ;
`make test` complet **1507 passed, 4 warnings** (rejoué par l'orchestrateur ; un premier run de
suites impactées avait montré le flake connu `test_runtime_manager_subprocess`, repassé isolément).

Limites assumées et documentées (MON-005/ARCH-007), pas des critères manquants :
la supervision in-process reste **best-effort** ; le `health_check()` IPC et l'état de santé
déclaré d'un plugin **subprocess** ne sont pas encore relayés par `orbit.ipc/1` (seul l'exit
process est détecté, via `plugin.<id>.process_killed` du RuntimeManager). Aucune UI (10-02).

Décisions acceptées : défauts de politiques arch. 16 §3, `history_limit=1000`, plafond de backoff
60 s, tests dans `tests/unit` + `tests/integration` (structure existante plutôt que `tests/health/`).

## Résumé des changements

- Nouveau composant Core `HealthMonitor` (`IHealthMonitor`), enregistré au bootstrap sous le nom
  `health-monitor`, avec planificateur interne (tick configurable), état par plugin
  `healthy`/`degraded`/`failed` (+ cause) et politique de santé par plugin.
- La santé **déclarée** (`ctx.lifecycle.set_health`) est **ajoutée** à l'observée, jamais
  remplacée : elle est lue dans l'inventaire d'activation (16 §3), stockée et exposée telle quelle.
- `HealthPolicy` complète de 16 §3 (`heartbeat_interval`, `check_interval`, `miss_tolerance`,
  `on_degraded`, `on_failure`, `restart_backoff`, plafond de backoff, `max_consecutive_failures`),
  résolue en cascade défauts → `[health.defaults]` → `[health.overrides.<id>]` et consultable.
- Détections : échec/timeout de handler (garde-fou des proxys, GLOB-003) ; heartbeat manquant ;
  `health_check()` en erreur ou en timeout ; lag de boucle asyncio avec **suspect corrélé** et
  cause libellée « suspect » ; exit de sous-processus (`process_killed`) ; `set_health` volontaire ;
  thread sync abandonné après timeout (MON-006).
- Machine d'incidents (16 §4) : incident persisté + événement `plugin.<id>.health.changed` +
  notification (NotificationCenter 09-01) ; `alert` ou `restart` ; **restart = stop forcé + start
  via le LifecycleManager** (MON-001), **différé si une transition est en cours** (MON-002) ;
  **backoff exponentiel plafonné** puis alerte (MON-004) ; après `max_consecutive_failures`,
  **auto-disable** en `Disabled` (MON-003), notifié, visible et **réversible**.
- Historique persistant dans `orbit.db` (migration 10, reconstruction en place de la table
  `health_history` jamais consommée), **borné FIFO** par `[health] history_limit` (défaut 1000).
- API : `GET /api/core/health` enrichi d'un résumé santé ; `GET /api/core/plugins/<id>/health`
  enrichi (politique effective, incidents, limites). 404 propre inchangé, aucune stack ni chemin.
- Configuration additive `[health]` (rétrocompatible), limites in-process exposées dans l'API.

## Fichiers créés / modifiés

**Créés**

- `core/src/orbit/core/health/__init__.py`
- `core/src/orbit/core/health/model.py` (niveaux, types d'incident, incident, limites, snapshot)
- `core/src/orbit/core/health/policy.py` (`HealthPolicy`, `HealthAction`, résolution config)
- `core/src/orbit/core/health/store.py` (historique SQL borné sur `orbit.db`)
- `core/src/orbit/core/health/monitor.py` (`IHealthMonitor`, `HealthMonitor`)
- `tests/unit/test_health_policy.py`
- `tests/unit/test_health_store.py`
- `tests/unit/test_admin_api_health.py`
- `tests/integration/test_health_monitor.py`
- `prompts/reports/10-01-health-monitor-report.md`

**Modifiés**

- `core/src/orbit/core/storage/core_db.py` — migration 10 `health-monitor-history`.
- `core/src/orbit/core/events/model.py` — `PluginHealthChangedData`, `plugin.*.health.changed`.
- `core/src/orbit/core/config/schema.py`, `core/src/orbit/core/defaults.py` — section `[health]`.
- `core/src/orbit/core/app.py` — construction/enregistrement/câblage du HealthMonitor.
- `core/src/orbit/core/api/models.py`, `service.py`, `routes.py` — projection santé et endpoints.
- `core/src/orbit/core/plugins/lifecycle/manager.py` — accesseur lecture seule
  `health_inventory_snapshot` (consommation, aucune transition ajoutée).
- `core/src/orbit/core/sdkhost/invocation.py`, `capabilities.py`, `factory.py` — observateurs
  optionnels d'activité/échec de handler (additif, erreur canonique GLOB-003 inchangée).
- `tests/unit/test_config_schema.py`, `tests/integration/test_event_bus_wiring.py` — attentes
  additives (section de config, ordre d'arrêt du nouveau composant).

## Architecture

### Politiques

`HealthPolicy` est un dataclass gelé aux valeurs de référence de 16 §3. `HealthPolicyResolver`
fusionne les défauts du schéma, `[health.defaults]` puis `[health.overrides.<id>]` (partiel) via
le mécanisme de configuration de la phase 01 (CFG-001/CFG-002). La politique effective est
exposée par l'API (`policy`, `configured`) pour l'UI de 10-02. Le backoff est
`base × 2^tentatives`, plafonné ; au-delà du plafond `restart_delay` renvoie `None` → alerte.

### Détections

Les sources poussent des observations dans une file thread-safe, drainée par le tick :
garde-fou des proxys (exception/timeout de handler), heartbeat implicite (activité SDK) ou
explicite, `health_check()` périodique sous timeout (`asyncio.wait_for`, sync exécuté hors
boucle), lag mesuré entre l'échéance planifiée et l'exécution réelle (suspect = dernier handler
actif, cause « suspect »), exit de processus (événement RuntimeManager), `set_health` volontaire,
threads abandonnés. Un `health_check` qui lève devient un incident : il ne fait jamais tomber le
moniteur.

### Machine d'incidents

À chaque observation : compteur d'échecs consécutifs +1, niveau projeté, incident persisté,
`plugin.<id>.health.changed` publié, notification émise. Puis la politique s'applique :
`alert`, `restart` (stop forcé + start par le LifecycleManager, différé tant qu'une transition
tourne, backoff exponentiel plafonné) ou `disable`. Au seuil `max_consecutive_failures`,
l'auto-disable prime : transition vers `Disabled` par le LifecycleManager, cause conservée,
notification critique. Un succès (activation `Active`) remet les compteurs à zéro.

### Historique

Table `health_history` (migration 10) : horodatage, plugin, type, sévérité, message structuré,
détails JSON assainis (jamais de stack, ERR-003), `invocation_id`, action, résultat, compteur.
Chaque insertion purge les plus anciennes lignes au-delà de `history_limit` (FIFO). Il survit au
redémarrage du Core et alimente les compteurs et le diagnostic.

### Choix de conception notable

Le registre de plugins possède un état `Degraded`, mais la machine à états de 02-04 n'a
**aucune arête sortante** depuis `Degraded` (`machine.py`). Pour ne pas contourner LC-001/LC-002
ni modifier la machine validée, le HealthMonitor projette la dégradation dans **sa propre couche**
(`healthy`/`degraded`/`failed`), exposée par l'API, et ne pose jamais l'état registre `Degraded` ;
les transitions de restart/disable partent des états `Active`/`Paused`/`Failed`/`Installed`.

## Tests exécutés et résultats

- `uv run ruff check core/src sdk/src tests` → **All checks passed!**
- `uv run ruff format --check core/src sdk/src tests` → **296 files already formatted**.
- `uv run mypy` → **Success: no issues found in 167 source files**.
- Tests ciblés nouveaux :
  - `tests/integration/test_health_monitor.py` → **12 passed** (scénario de référence, MON-002,
    auto-disable/réversibilité, backoff plafonné, heartbeat, health_check en erreur, lag suspect,
    santé déclarée, process_killed, restart sur plugin arrêté, thread abandonné, historique borné).
  - `tests/unit/test_health_policy.py` + `test_health_store.py` + `test_admin_api_health.py`
    → **14 passed** (défauts 16 §3, backoff exponentiel/plafond, résolution config, purge FIFO,
    persistance après redémarrage, projection API, 404 propre, défaut sans politique).
- Suites impactées (lifecycle, runtime, notifications, admin API, storage core_db, sdkhost) →
  **175 passed, 1 failed** : `test_runtime_manager_subprocess.py::test_folder_removed_while_active_stops_satellite_and_keeps_data`,
  flake connu sous charge (IPC fermé) ; **relancé isolément → 1 passed**.
- `make test` complet → **1507 passed, 4 warnings** en 467 s. (Une première exécution avait
  révélé l'attente d'ordre d'arrêt de `test_event_bus_wiring` à mettre à jour pour le nouveau
  composant, corrigée, et le timing flake de `test_plugin_manager_integration`, repassé en
  isolé.)

## Mapping des critères d'acceptation

| AC | Statut | Preuve |
|---|---|---|
| AC1 timeout → alert → restart → auto-disable, transitions par le LifecycleManager | PASS | `test_timeout_restarts_then_respites`, `test_repeated_failures_disable_visibly_and_reversibly` : `plugin.<id>.state.changed` `stopping`→`installed`→`loading`→`starting`→`active` ; `Disabled` final via `request_transition`. |
| AC2 restart = stop forcé + start, aucun reset silencieux, aucune superposition | PASS | Séquence d'états ci-dessus ; `test_restart_is_deferred_during_a_transition` : pendant `Pausing`, aucun `stopping`/`starting` superposé, restart après la fin. |
| AC3 auto-disable visible et réversible | PASS | `Disabled` persisté, cause dans le snapshot, notification priorité `critical`, événement `health.changed` `failed` ; réactivation manuelle `Disabled → Active` testée. |
| AC4 six méthodes de détection | PASS (modes applicables) | heartbeat, `health_check` (erreur), lag suspect, `set_health`, `process_killed`, échec de handler ; timeouts MON-006 testés via handler/thread abandonné. `health_check` IPC subprocess non disponible (limite documentée). |
| AC5 `plugin.<id>.health.changed` à chaque changement | PASS | Événement collecté dans les tests de restart, auto-disable, lag, déclaré. |
| AC6 historique persistant, borné, sans stack, alimente les compteurs | PASS | `test_health_store.py` (FIFO + persistance après redémarrage) ; `test_history_is_bounded` ; détails JSON assainis ; compteurs d'incidents utilisés par la machine. |
| AC7 deux endpoints conformes, limites documentées | PASS | `test_admin_api_health.py` (projection, 404, défaut sans politique, résumé global) ; `limits` in-process exposées. |
| AC8 documentation intacte, aucun commit | PASS | `documentation/` non modifiée ; aucun commit/push/stash (tout reste non commité). |

## Risques et limites

- **Heartbeat** : un plugin in-process inactif n'est pas suspecté par défaut (pas de faux positifs) ;
  la surveillance ne s'arme qu'après un premier heartbeat observé ou via `health_check`. Le
  heartbeat implicite est branché sur le pipeline des capacités ; les pipelines tools/api/mcp
  ne sont pas encore observés.
- **Subprocess** : exit détecté (événement RuntimeManager) ; `health_check`, `set_health` et
  heartbeat via IPC ne sont pas relayés par `orbit.ipc/1` en v1.
- **Lag** : l'attribution est un **suspect par corrélation**, jamais une certitude (cause libellée).
- **Threads sync abandonnés** : comptés et journalisés, jamais récupérés in-process (MON-006).
- Aucune isolation : la supervision ne remplace pas la sandbox (ARCH-007).

## Décisions humaines à valider

- Valeurs par défaut des politiques (16 §3 conservées telles quelles).
- Taille de l'historique : `history_limit = 1000` (configurable).
- Plafond de backoff : `restart_backoff_max = 60 s` (configurable).
- Convention de tests : `tests/health/` du prompt non créé ; les tests vivent dans
  `tests/unit/` et `tests/integration/` pour respecter la structure existante du dépôt.

## Documentation

`documentation/` est intacte (aucune modification). Aucune correction documentaire n'est
proposée : les divergences rencontrées sont des limites d'implémentation attendues (IPC santé
subprocess, état `Degraded` sans arête sortante), consignées ici.

## Git

Aucun commit, push, stash, checkout ou reset. Les changements des phases précédentes sont
préservés ; l'ensemble des livrables 10-01 reste non commité.
