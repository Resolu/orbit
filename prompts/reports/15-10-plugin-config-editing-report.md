# 15-10 — Configuration éditable des plugins : rapport

| | |
|---|---|
| **Prompt** | 15-10 (phase 15) |
| **Statut proposé** | **VALIDATED** |
| **Date** | 2026-12-19 |
| **Branche** | `plugin-ui` (aucun commit effectué) |
| **Prérequis** | 15-09, 01-04, 04-11, 05-02 VALIDATED (vérifiés dans `prompts/README.md`) |

## 1. Résumé

La configuration d'un plugin est désormais **éditable** par deux chemins qui partagent la même
implémentation Core :

- **route d'administration** `GET/PUT /api/core/plugins/{plugin_id}/config` ;
- **SDK** `ctx.config.save(patch, if_revision=...)` / `ctx.config.revision()`, en in-process et en
  subprocess (`orbit.ipc/1` : `sdk/config.save`, `sdk/config.revision`).

L'écriture est **validée avant écriture** (JSON Schema du manifeste, `additionalProperties: false`),
**atomique** (fichier temporaire même répertoire, `fsync`, `os.replace`, `fsync` du répertoire),
**révisionnée** (SHA-256 hex 64 du contenu effectif ; `if_revision` périmé → conflit 409), **auditée**
(principal, plugin, clés modifiées, résultat) et **rechargée à chaud** (`on_change`) avec l'événement
`plugin.<id>.config.changed`. Les secrets sont masqués récursivement (`***`, jamais la valeur ni sa
longueur) dans toutes les réponses. L'onglet Configuration du détail plugin affiche un formulaire
généré depuis le schéma.

## 2. Fichiers

### Core

- `core/src/orbit/core/config/manager.py` — `save_plugin_config`, `effective_plugin_config`,
  `plugin_config_revision`, `subscribe_plugin_config`, masquage/projection, validation du patch,
  écriture atomique, verrou d'écriture.
- `core/src/orbit/core/config/errors.py` — `ConfigurationConflictError`, `ConfigurationWriteError`.
- `core/src/orbit/core/api/service.py` — `get_plugin_config`, `update_plugin_config`, extension de
  `create_grant` au service object `config:write:<plugin-id>`.
- `core/src/orbit/core/api/routes.py` — routes GET/PUT sous `/api/core/plugins/{id}/config`.
- `core/src/orbit/core/api/models.py` — `PluginConfigSnapshotResponse`,
  `PluginConfigUpdateRequest`, `PluginConfigUpdateResponse`.
- `core/src/orbit/core/sdkhost/providers.py` — `SdkConfigProvider.save/revision`, notification de
  hot reload unique.
- `core/src/orbit/core/sdkhost/factory.py` — injection du `PermissionManager`.
- `core/src/orbit/core/plugins/manager/manager.py` + `results.py` — `config_declaration`
  (schéma JSON et défauts du manifeste depuis le dossier réel).
- `core/src/orbit/core/permissions/refs.py` + `manager.py` + `authorization.py` — évaluation du
  service object `config:write:<plugin-id>` sur le **même** registre de grants (défaut refus),
  création du grant par décision humaine.
- `core/src/orbit/core/events/model.py` — `PluginConfigChangedData`, catalogue
  `plugin.*.config.changed`.
- `core/src/orbit/core/runtime/ipc_bridge.py` — `sdk/config.save`, `sdk/config.revision`.
- `core/src/orbit/core/app.py` + `core/src/orbit/core/version.py`.

### SDK

- `sdk/src/orbit/sdk/config.py` — `save`, `save_async`, `revision`, garde d'état actif.
- `sdk/src/orbit/sdk/_host.py` — `ConfigProvider.save/revision` (défauts fermés
  `CapabilityUnavailable`).
- `sdk/src/orbit/sdk/host/providers.py` + `sdk/src/orbit/ipc/schema.py` — relais subprocess.
- `sdk/src/orbit/sdk/version.py`, `sdk/pyproject.toml`, `uv.lock` — SDK **1.13.0**
  (ajout rétrocompatible).

### UI

- `ui/src/components/plugins/PluginConfigForm.vue` (nouveau) — formulaire généré.
- `ui/src/components/plugins/PluginDetailPage.vue` — onglet Configuration.
- `ui/src/components/plugin-view/PluginWebViewHost.vue` — branchement de la couture
  `config.get`/`config.save` du pont sur la route livrée.
- `ui/src/services/core-api.ts`, `ui/src/types/core-api.ts`,
  `ui/src/composables/usePluginDetail.ts`, `ui/src/i18n/en.ts`.

### Tests

- `tests/unit/test_config_manager.py` (9 tests 15-10 ajoutés)
- `tests/unit/test_admin_api_plugin_config.py` (nouveau, 8 tests)
- `tests/integration/test_config_hot_reload.py` (nouveau, 6 tests)
- `tests/unit/test_sdk_config.py` (7 tests ajoutés)
- `tests/unit/test_permission_manager.py` (3 tests ajoutés)
- `tests/integration/test_host_agent_ipc.py`, `tests/fixtures/ipc_hello/plugin.py`,
  `tests/fixtures/ipc_core.py` (save subprocess réel)
- `ui/tests/plugin-config-form.spec.ts` (nouveau, 7 tests),
  `ui/tests/web-bridge-methods.spec.ts`, `ui/tests/plugin-detail.spec.ts`

## 3. Décisions

1. **Ordre de fusion inchangé** : le patch est fusionné dans le **fichier du plugin** seulement
   (`defaults < fichier < overrides`). Un override global continue donc de gagner ; ce choix est
   documenté dans le code et n'écrit jamais dans `orbit.toml`.
2. **Révision** = SHA-256 du JSON canonique de la configuration **effective** validée. Le verrou
   d'écriture sérialise lecture → validation → comparaison de révision → écriture.
3. **Schéma** : le manifeste déclare un JSON Schema (mécanisme réel existant `SdkConfigProvider`),
   pas un modèle pydantic ; `additionalProperties: false` joue le rôle de `extra="forbid"`.
4. **Grant `config:write:<plugin-id>`** : c'est un *service object*, pas une capacité. Il est stocké
   dans l'`AuthorizationRegistry` existant (mêmes états, même audit) et évalué par le
   `PermissionManager`. `POST /api/core/permissions/grants` accepte désormais cet objet.
5. **Hot reload unique** : après une sauvegarde, le provider est notifié directement et met à jour
   son dernier état valide ; le watcher de fichier voit ensuite un diff vide, donc pas de double
   notification.
6. **Subprocess supporté** : deux méthodes ajoutées à la famille `sdk` d'`orbit.ipc/1` (extension
   rétrocompatible), relayées par l'identité vérifiée du plugin.
7. **Tableaux d'objets** refusés explicitement par le writer TOML déterministe existant (violation
   typée, aucune écriture) plutôt que sérialisés incorrectement.

## 4. Tests exécutés (résultats exacts)

| Commande | Résultat |
|---|---|
| `uv run pytest tests/unit/test_config_manager.py tests/unit/test_admin_api_plugin_config.py tests/integration/test_config_hot_reload.py tests/unit/test_sdk_config.py tests/unit/test_permission_manager.py tests/integration/test_host_agent_ipc.py -q --no-cov` | **90 passed** |
| `npx vitest run tests/plugin-config-form.spec.ts tests/web-bridge-methods.spec.ts tests/plugin-detail.spec.ts` | **90 passed** (3 fichiers) |
| `scripts/run-tests.sh lint` | **vert** (ruff check, ruff format --check, mypy : 175 fichiers) |
| `scripts/run-tests.sh` (suite complète) | **1906 passed**, 4 warnings, 574,80 s |
| `cd ui && npm run test` | **646 passed** (58 fichiers) |

Aucun test instable observé à cette exécution ; aucun test connu comme instable n'a eu besoin d'être
relancé isolément.

## 5. Critères d'acceptation

| # | Verdict | Preuve |
|---|---|---|
| 1 | **PASS** | `ctx.config.save` et `PUT /api/core/plugins/{id}/config` passent par `save_plugin_config` (validation puis écriture atomique) : `test_save_plugin_config_writes_and_notifies_hot_reload`, `test_update_writes_and_returns_masked`, `test_http_plugin_config_routes`. |
| 2 | **PASS** | Configuration invalide : fichier intact et ancienne config active (`test_save_plugin_config_refuses_unknown_key_and_keeps_the_file`, `test_invalid_save_keeps_the_file_and_does_not_notify`, `test_update_invalid_patch_is_422_and_writes_nothing`). |
| 3 | **PASS** | `on_change` reçu après un save réel (`test_valid_save_is_observed_by_on_change`). |
| 4 | **PASS** | Masquage `***` récursif, valeur et longueur absentes des réponses (`test_save_plugin_config_masks_secrets_and_restricts_permissions`, `test_get_masks_secrets_and_reports_the_revision`, `renders a control per schema type and never pre-fills a secret`). |
| 5 | **PASS** | Audit principal/plugin/clés/résultat (`test_update_writes_and_returns_masked` ; audit des refus dans `save_plugin_config`). |
| 6 | **PASS** | Formulaire généré, erreurs par champ, conflit, confirmation, état vide (`ui/tests/plugin-config-form.spec.ts`, 7 tests). |
| 7 | **PASS** | `documentation/` intacte, `next_step.md` non touché, aucun commit/push/stash/checkout/reset. |
| 8 | **PASS** | Suite complète 1906 passed, UI 646 passed, lint vert. |

## 6. Limites

- **Concurrence optimiste intra-processus** : le verrou protège les écritures du processus Core
  (admin, SDK in-process, IPC subprocess tous servis par ce processus). Une écriture manuelle
  concurrente dans le fichier par un opérateur hors Core n'est détectée qu'à la prochaine lecture
  (le watcher la prend en compte, mais une course exacte reste possible).
- **Overrides globaux prioritaires** : une clé surchargée globalement peut être « enregistrée » sans
  effet visible ; la révision effective le reflète (documenté, pas d'erreur).
- **Schéma JSON** : sans schéma déclaré, aucune vérification de clé inconnue n'est possible ; le
  formulaire UI affiche l'état vide honnête et l'écriture SDK reste bornée/JSON.
- **Writer TOML** : scalaires, tableaux de scalaires, tables imbriquées seulement ; les tableaux
  d'objets sont refusés explicitement.
- **Subprocess** : le support ajoute deux méthodes au protocole existant ; aucun changement de majeure
  (`orbit.ipc/1`).
- **Secrets** : un secret est écrit dans le fichier (nécessaire) mais jamais relu en clair par les
  API ; le fichier passe en mode 0600 dès qu'un secret est présent.

## 7. Points à décider

1. Confirmer l'usage du **service object** `config:write:<plugin-id>` dans l'`AuthorizationRegistry`
   (même registre, même audit) plutôt qu'une capacité `generic:*` : c'est le seul moyen de garder le
   refus par défaut sans l'exception « self capability ».
2. Confirmer que l'écriture continue de ne modifier **que** le fichier plugin, jamais les overrides
   globaux (comportement actuel, documenté).
3. Confirmer le passage du SDK à **1.13.0** et l'alignement des tests de version.

L'agent s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté
sans elle.
