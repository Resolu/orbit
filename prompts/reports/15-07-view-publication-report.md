# Rapport 15-07 — Publication de vue par le SDK, payloads et reprise

## 1. Statut proposé

**VALIDATED** (sous réserve de la revue humaine et du rejeu par l'orchestrateur des tests de concurrence et du scénario de reprise).
Tous les critères d'acceptation sont couverts par un test réellement exécuté ; `documentation/` est intacte et aucun commit n'a été fait.

## 2. Résumé

Le plugin devient propriétaire de la publication de ses descriptifs déclaratifs :

- **Core** : `ViewDescriptorRegistry.publish_from_plugin(plugin_id, view_id, descriptor)` valide le document exactement comme le `PUT` opérateur (schéma fermé + contrôles sémantiques + vue enregistrée), refuse une `revision` fournie, qualifie le `view_id` local en `<plugin-id>.<view-id>` et alloue `previous + 1` (ou 1) **sous le verrou du registre**, puis publie `ui.view.changed`. Taille sérialisée bornée à 1 Mio. Le `PUT` opérateur garde sa sémantique de révision explicite et partage le même verrou.
- **SDK** : `ctx.ui.publish_view(view_id, descriptor)` disponible en Initialize **et** pendant toute la vie Active, `require_alive` vérifié, refus d'une `revision` fournie, d'un `view_id` déjà qualifié, d'un format non supporté, d'un descriptif non JSON ou de plus de 1 Mio. `UiProvider.publish_view` est fermé par défaut (`CapabilityUnavailable`).
- **Subprocess** : relais IPC `sdk/ui.publishView` (famille `sdk` existante), validation Core identique, erreurs canoniques reconstruites par le canal.
- **Payloads** : le ledger d'idempotence de 15-06 est borné en nombre (128), octets (4 Mio) et TTL (300 s), purgé au Stop du plugin ; côté Host, la mémoire des `payloads` est bornée (16 entrées, 1 Mio, TTL 5 min), **conservée à travers une révision** et détruite au démontage de la vue.
- **UI** : `ui.view.changed` (publication de la vue courante) déclenche un GET de réconciliation coalescé, sans double chargement ni perte des payloads ; le rafraîchissement après action fonctionne avec les révisions allouées par le Core.
- **Reprise** : test d'intégration réel sur deux `OrbitApp` successifs partageant le même `ORBIT_HOME` : après redémarrage du Core, le plugin actif republie à `on_start` et la vue est resservie sans intervention d'opérateur ; une fois le plugin désactivé, la vue répond 404.

## 3. Fichiers

### Créés

- `tests/fixtures/publishing_plugin/{orbit.plugin.yaml,plugin.py}` — plugin in-process qui publie à `on_start`.
- `tests/fixtures/ipc_publish/{orbit.plugin.yaml,plugin.py}` — plugin subprocess qui publie par IPC et tente un descriptif surdimensionné.
- `tests/integration/test_view_publication.py` — reprise après redémarrage réel + désactivation.
- `ui/src/services/view-payloads.ts` — mémoire bornée et volatile des résultats d'invocation.
- `ui/tests/view-payloads.spec.ts` — bornes, TTL, conservation à travers une révision.

### Modifiés

- Core : `core/src/orbit/core/ui/descriptors.py`, `ui/view_actions.py`, `sdkhost/providers.py`, `sdkhost/factory.py`, `runtime/ipc_bridge.py`, `app.py`, `version.py`.
- SDK : `sdk/src/orbit/sdk/ui.py`, `_host.py`, `host/providers.py`, `ipc/schema.py`, `version.py`, `sdk/pyproject.toml`.
- Schéma IPC : `schemas/ipc/orbit.ipc/1/families.schema.json`.
- UI : `ui/src/components/plugin-view/PluginViewHost.vue`.
- Tests : `tests/unit/test_view_descriptors.py`, `tests/unit/test_view_actions.py`, `tests/fixtures/ipc_core.py`, `tests/integration/test_host_agent_ipc.py`, `tests/compatibility/test_version_matrix.py`, `tests/unit/test_admin_api_settings.py`, `tests/unit/test_sdk_context.py`, `ui/tests/plugin-view.spec.ts`.
- `uv.lock` (version SDK 1.12.0).

### Supprimés

Aucun.

## 4. Décisions d'implémentation

1. **Révision Core-side** : `publish_from_plugin` refuse toute `revision` fournie, pose un `view_id` qualifié et valide le schéma avec une révision provisoire (`1`) puisque la révision est un champ requis ; la vraie révision (`previous + 1`) est écrite sous `threading.RLock`, dans la même section critique que le stockage et l'événement. Aucune révision n'est relâchée entre lecture et écriture.
2. **Taille** : constante unique `VIEW_DESCRIPTOR_MAX_BYTES = 1 Mio` dans `orbit.sdk.ui`, réutilisée par le Core. Le SDK refuse avant l'IPC, le Core re-borne à la réception (défense en profondeur).
3. **Formats** : `VIEW_DESCRIPTOR_FORMATS = {"orbit.view/1"}` dans le SDK, consommé par le Core ; `orbit.view/2` ne sera ajouté qu'en 15-08.
4. **Vues web** : toute opération de descriptif (GET, PUT opérateur, publication SDK) sur une vue `renderer: web` répond `VALIDATION_FAILED` avec `details.reason = "view-is-web"` (15-01 §3.7 / WEB-002). Le GET ne renvoie jamais un descriptif pour une vue web.
5. **GET sans effet de bord** : le comportement existant était déjà correct (lecture seule) ; il n'a pas été « corrigé », seulement couvert par un test de régression explicite (trois GET → même révision, même contenu) et documenté.
6. **Coexistence `PUT` opérateur** : même verrou, même registre ; l'opérateur doit fournir une révision supérieure à la dernière publiée par l'un ou l'autre chemin (documenté dans la docstring de `publish`).
7. **Payloads (règle retenue)** : un résultat d'invocation n'est **pas une donnée durable**.
   - Core : ledger d'idempotence borné 128 entrées / 4 Mio / TTL 300 s, purge au Stop du plugin via `ViewActionRegistry.on_drop_plugin → ViewActionDispatcher.purge_plugin`.
   - Host : `ViewPayloadStore` borné 16 entrées / 1 Mio / TTL 5 min, **conservé à travers un changement de révision** (corrige la plainte `next_step.md` §4), vidé au démontage.
8. **Pas de persistance disque du descriptif** : justifié par la fraîcheur (la source de vérité est le GET du plugin actif), l'absence de données périmées après Stop et l'absence de migration. Après redémarrage c'est le plugin actif qui republie.
9. **Réconciliation UI** : `ui.view.changed` avec `operation: published` et le `view_id` complet de la vue courante déclenche un GET `keepPhase/keepPayloads`, une réconciliation à la fois, les événements arrivant pendant le GET étant coalescés en un seul suivi. Les autres vues sont ignorées.
10. **Version SDK** : ajout public rétro-compatible → **1.12.0** (`sdk/version.py`, `core/version.py`, `sdk/pyproject.toml`, `uv.lock`, assertions de version des tests). Le test de politique de dépréciation (fenêtre `removed_in`) a été recalé sur `1.13.0` : il testait une API non encore retirée.

## 5. Résultats exacts des tests

- `tests/unit/test_view_descriptors.py` + `tests/unit/test_view_actions.py` : **53 passed**.
- `tests/integration/test_host_agent_ipc.py::test_view_publication_over_ipc` : **1 passed** (vrai sous-processus `python -m orbit.sdk.host`, publication relayée, descriptif surdimensionné refusé localement, un seul descriptif transmis).
- `tests/integration/test_view_publication.py` : **1 passed** (deux démarrages réels du Core, reprise puis désactivation).
- Lot ciblé (descriptifs, actions de vue, routes UI, UiBridge web, contexte SDK, paramètres admin, schéma IPC, Host Agent IPC, publication, contrat de vue, service web, dispatch d'action, matrice de versions) : **151 passed**.
- `scripts/run-tests.sh lint` : ruff check **All checks passed**, ruff format **337 files already formatted**, mypy **Success: no issues found in 175 source files**.
- Suite complète finale `scripts/run-tests.sh` : **1847 passed, 4 warnings, 573.41 s**, couverture totale **88 %**.
- Suite UI `scripts/run-tests.sh ui` : **591 passed** sur **53 fichiers** (56,26 s), dont `plugin-view.spec.ts` (16) et `view-payloads.spec.ts` (5).
- Instabilités : aucun test instable observé sur cette exécution. Le premier passage de la suite complète avait un échec déterministe (`test_deprecated_api_warns_and_stays_functional`, fenêtre de dépréciation `removed_in="1.12.0"` atteinte par le bump SDK) corrigé en recalant la fenêtre du test sur `1.13.0` ; la suite complète a ensuite été rejouée verte.

## 6. Critères d'acceptation

| # | Verdict | Preuve |
|---|---|---|
| 1. Un plugin publie via le SDK, sans jeton loopback, in-process et subprocess | **PASS** | `test_restart_resume_and_deactivation` (in-process, `OrbitApp` réel, aucun `PUT`) ; `test_view_publication_over_ipc` (vrai satellite) ; `test_view_publication_crosses_ipc_and_is_served` (pont Core réel + registre) |
| 2. Révision allouée par le Core, strictement croissante sous concurrence | **PASS** | `test_concurrent_publications_get_distinct_revisions` : 8 publications concurrentes → révisions 1..8 uniques, dernière servie = 8 |
| 3. Le GET ne modifie pas la révision | **PASS** | `test_get_never_mutates_revision_or_content` (3 GET identiques, révision 1) et double GET dans `test_restart_resume_and_deactivation` |
| 4. Payloads et descriptifs bornés, purgés au Stop | **PASS** | `test_oversized_descriptor_is_refused` (SDK et Core) ; `test_byte_bound_evicts_the_oldest_finished_answer`, `test_ttl_expires_a_memorized_answer`, `test_purge_plugin_drops_only_its_answers`, `test_registry_drop_purges_the_wired_memory` ; `view-payloads.spec.ts` (TTL, nombre, octets) |
| 5. Après redémarrage plugin actif → resservie ; désactivé → non | **PASS** | `test_restart_resume_and_deactivation` : second `OrbitApp`, GET 200 sans opérateur, puis désactivation → GET 404 |
| 6. `documentation/` intacte, aucun commit | **PASS** | `git status` : aucune modification sous `documentation/`, `next_step.md` non touché ; aucun commit/push/stash/checkout/reset |
| 7. Tous les tests passent, chiffres exacts au rapport | **PASS** | §5 : 1847 backend + 591 UI |

## 7. Divergences / adaptations signalées

- **Emplacement IPC** : le prompt nomme `ui/publishView`. `orbit.ipc/1` a **six familles fermées** et un nouveau préfixe de famille est une évolution MAJEURE du protocole (description de `families.schema.json`). La méthode est donc `sdk/ui.publishView`, dans la famille `sdk` existante, avec schéma typé et JSON Schema mis à jour. Aucun changement cassant.
- **« avant Start → erreur »** : le prompt exige à la fois « disponible en Initialize et en Active » et un refus « avant Start ». Choix retenu : publication autorisée en Initialize et pendant toute la vie Active/Paused, refusée après Stop (`stopped`) ou Destroy (`PluginUnloadedError`). Le cas « entre Initialize et Start » est donc autorisé, comme le demande la tâche 7 (« publier à on_start (ou Initialize) »).
- **Refus des vues web sur le `PUT`/`GET` opérateur** : la sémantique du `PUT` n'est pas changée (révision explicite) mais l'opération est refusée pour une vue web, conformément à 15-01 §3.7 ; c'était un manque préexistant du registre.

## 8. Limites

- Pas d'E2E subprocess complet à travers un `OrbitApp` réel : le test subprocess réel couvre la traversée IPC et le refus de taille avec un Core factice ; la partie « descriptif servi » est couverte par le test du pont Core avec le vrai registre et par l'intégration in-process. L'assemblage complet est indirectement couvert par les suites runtime existantes.
- L'UI est couverte en Vitest (pas de test Playwright dédié à la réconciliation de révision).
- Le TTL des payloads côté Host n'est évalué qu'à la fusion suivante : une vue inactive peut conserver en mémoire des entrées expirées jusqu'au prochain rafraîchissement (bornes de nombre et d'octets toujours appliquées).
- La reprise dépend du fait que le plugin republie à son démarrage : un plugin qui ne publie qu'à l'Initialize d'une activation antérieure ne resservira rien après un redémarrage du Core (la vue est du runtime, pas du disque).

## 9. Points à décider

1. **Nom IPC** : conserver `sdk/ui.publishView` (famille existante) ou ouvrir une famille `ui` en assumant une évolution majeure d'`orbit.ipc/1` ?
2. **Durée de vie des payloads** : la règle retenue (TTL + bornes, conservation à travers une révision) ou une purge systématique à chaque publication ? La conservation corrige la gêne signalée par le plugin Garmin.
3. **État durable `active` après arrêt du Core** : observé pendant l'écriture du test de reprise, l'état du plugin reste `active` en base après `OrbitApp.stop()`, et peut être lu `active` avant que l'activation fraîche n'ait republié. Le test attend donc le descriptif servi, pas l'état. Faut-il résoudre `active` en `installed` au démarrage (prompt de cycle de vie dédié) ?
4. **Publication entre Initialize et Start** : autorisée ici ; à confirmer si le contrat doit au contraire la refuser.
