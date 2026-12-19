# PROMPT 15-10 — Configuration éditable des plugins

| | |
|---|---|
| **Identifiant** | 15-10 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 67 / 68 |
| **Prérequis** | 15-09 VALIDATED · 01-04 VALIDATED · 04-11 VALIDATED · 05-02 VALIDATED |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : 84 tests backend et 90 Vitest rejoués, typecheck/lint verts ; grant `config:write:<plugin-id>`, écriture limitée au fichier plugin et SDK 1.13.0 confirmés) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; les plugins n'accèdent au Core que par le SDK (ARCH-002). La configuration d'un plugin est fusionnée puis validée par le Core (défauts du manifeste < `data/plugins/<id>/config.toml` < overrides globaux, CFG-001) et le rechargement à chaud est déjà notifié par `ctx.config.on_change` (CFG-002). En revanche, il n'existe **aucune écriture** : ni `ctx.config.save` côté SDK, ni route d'administration, et l'onglet Configuration du détail plugin affiche un Empty State. C'est le manque n°4 constaté par un plugin réel (`next_step.md` §3.4) : changer un prompt ou un modèle impose d'éditer le TOML à la main.

Ce prompt ajoute l'écriture de configuration, avec validation atomique, permissions, audit et formulaire généré dans l'UI. Il ne modifie pas l'ordre de fusion existant.

## 2. Objectif

Permettre au plugin (`ctx.config.save(patch)`) et à l'administrateur (route `/api/core/plugins/{id}/config`) de modifier la configuration d'un plugin, avec validation pydantic avant écriture, écriture atomique, rechargement à chaud effectif, audit, refus des clés inconnues ou réservées, et sans jamais exposer un secret.

## 3. Prérequis à vérifier

- 15-09 VALIDATED.
- 01-04 VALIDATED : `ConfigurationManager`, fusion, hot reload.
- 04-11 VALIDATED : page Paramètres, writer TOML atomique existant (réutilisable).
- 05-02 VALIDATED : `PermissionManager` et audit.
- `prompts/reports/15-01-plugin-web-ui-spec.md` VALIDATED : contrat `config.get`/`config.save`.
- `next_step.md` §3.4 (lecture seule).
- Dépôt propre (hors `next_step.md`).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/15-configuration-and-storage.md` §2 (fusion, validation, hot reload).
- `documentation/architecture/07-plugin-sdk.md` §3.2 (`ctx.config`).
- `documentation/architecture/12-permissions-and-authorization.md` §3.
- `documentation/ui/14-settings.md`, `documentation/ui/05-plugins.md` §3.2 (onglet Configuration).
- `documentation/architecture/17-security.md` (masquage des secrets, validation d'entrée).
- Code : `core/src/orbit/core/config/manager.py`, `core/src/orbit/core/api/service.py` (writer de settings), `core/src/orbit/core/sdkhost/providers.py` (`SdkConfigProvider`), `sdk/src/orbit/sdk/config.py`, `sdk/src/orbit/sdk/_host.py`, `ui/src/components/settings/*`, `ui/src/components/plugins/PluginDetailPage.vue`, `ui/src/services/plugins-data.ts`.

## 5. Tâches à réaliser

### 5.1 Core : écriture validée et atomique

1. `ConfigurationManager.save_plugin_config(plugin_id, patch, *, principal) -> dict` :
   - lire la valeur fusionnée effective, appliquer le patch en profondeur (merge), valider contre le modèle/schéma pydantic du plugin (`extra="forbid"`), refuser les clés Core-réservées (`RESERVED_OVERRIDE_KEYS`) ;
   - en cas d'échec : aucune écriture (fichier inchangé), erreur typée avec violations ;
   - en cas de succès : sérialisation TOML déterministe, écriture dans un fichier temporaire même répertoire, `fsync` puis `os.replace`, permissions préservées (0600 si secrets) ;
   - vérifier la concurrence optimiste : `if_revision` doit correspondre à la révision courante (SHA-256 hex 64 du contenu effectif), sinon refus `VALIDATION_FAILED` avec `details.reason="conflict"` (mappé 409 côté HTTP) ;
   - mettre à jour l'état en mémoire, publier les changements (`_publish_changed`/`_notify_subscribers`) pour déclencher le hot reload de CFG-002 et émettre `plugin.<id>.config.changed` ;
   - audit : principal, plugin, clés modifiées (jamais les valeurs), succès/échec ;
   - taille du fichier résultant ≤ 1 Mio.
2. Ne jamais retourner ni journaliser un secret : utiliser les helpers de masquage existants ; une clé marquée secrète est écrite mais jamais relue en clair.

### 5.2 Routes d'administration

3. `GET /api/core/plugins/{plugin_id}/config` (jeton loopback) → `{ config (masquée), revision (sha256 hex 64), schema, defaults, source }` ; `keys?` optionnel (≤ 32 chemins pointés) ; réponse ≤ 64 Kio.
4. `PUT /api/core/plugins/{plugin_id}/config` (jeton loopback, corps `{ patch, if_revision }`) → `{ saved: true, revision, config (masquée) }`, 422 typé sur validation, 409 sur conflit de révision ou état du plugin incompatible, 404 plugin inconnu ; corps `patch` ≤ 32 Kio et ≤ 32 clés.
5. Masquage récursif : schéma `writeOnly`/`format=password` et clés `password|secret|token|api_key|private_key` (insensible à la casse) rendues `"***"`, jamais leur valeur ni sa longueur. Permission : garde d'administration pour la route ; pour `ctx.config.save` depuis un plugin/vue web, grant explicite `config:write:<plugin-id>` au principal `plugin:<id>`, accordé uniquement par décision humaine (PERM-002), refus par défaut ; audit par requête. Un plugin ne peut pas éditer la config d'un autre plugin.
6. Les routes sont dans `/api/core` (administration), jamais dans le namespace public des plugins.

### 5.3 SDK

7. `ConfigProvider.save(patch, if_revision)` / `revision(plugin_id)` (défauts fermés) et `PluginConfig.save(patch, *, if_revision)` / `save_async(...)` / `revision()` :
   - `require_alive` ;
   - refuse hors des états actifs ;
   - retourne `{revision, config}` (masquée) ou lève une erreur canonique (`ValidationFailed` avec `reason="conflict"` si révision périmée, `PermissionDenied`, `CapabilityUnavailable`) ;
   - le provider Core réutilise `save_plugin_config` avec l'identité vérifiée du plugin (PERM-004).
8. Mode subprocess : relayer par IPC (`config/save`) ou, si le protocole IPC ne le permet pas, refuser explicitement avec `CapabilityUnavailable` et le documenter/test (ne pas prétendre le support).

### 5.4 UI

9. Onglet Configuration du détail plugin (`PluginDetailPage.vue`) : si un schéma existe, afficher un formulaire généré (texte, textarea, select, toggle, nombre, selon les types JSON Schema), valeurs actuelles (masquées), aide/description, bouton Enregistrer (et Réinitialiser aux valeurs du fichier), indicateur de chargement, erreurs par champ, gestion du conflit de révision (409 : recharger et proposer de réappliquer), confirmation pour les changements sensibles (CONFIRM-001), état vide honnête si aucun schéma.
10. Après enregistrement : afficher le résultat et refléter le hot reload ; ne jamais afficher un secret (champ masqué, valeur vide si déjà défini, « laisser vide pour conserver »).
11. Dialogues/toasts/confirmations via les services natifs (PLUGIN-API-006 n'étant pas applicable ici, utiliser les composants DS de l'UI Host).
12. i18n (`ui/src/i18n/en.ts`).

## 6. Contraintes techniques

- Validation **avant** toute écriture ; écriture atomique ; jamais de fichier à moitié écrit.
- Aucune valeur secrète dans les logs, réponses, erreurs ou événements.
- Le patch vient d'un client : borner la taille, la profondeur et le nombre de clés ; refuser les types non JSON.
- Ne pas changer la priorité de fusion (défauts < fichier < overrides) : l'écriture modifie le fichier plugin, pas les overrides globaux (documenter ce choix).
- Hot reload : la modification doit être observée par les plugins via `on_change` (test réel).
- `documentation/` intouchable (DEC-J05).
- Code typé, testé, sans sur-ingénierie.

## 7. Fichiers et composants concernés

- Core : `core/src/orbit/core/config/manager.py`, `core/src/orbit/core/api/service.py`, `core/src/orbit/core/api/routes*.py` (selon l'organisation), `core/src/orbit/core/sdkhost/providers.py`, éventuel IPC.
- SDK : `sdk/src/orbit/sdk/config.py`, `_host.py`, `host/providers.py`, `version.py`.
- UI : `ui/src/components/plugins/PluginDetailPage.vue`, `ui/src/services/plugins-data.ts`, nouveaux composants de formulaire, i18n.
- Tests : `tests/unit/test_config_manager.py`, `tests/unit/test_admin_api_plugin_config.py`, `tests/integration/test_config_hot_reload.py`, `tests/unit/sdk/test_config.py`, `ui/tests/plugin-config-form.spec.ts`.

## 8. Tests attendus

Tests réels, exécutés :
- **Core** : patch valide écrit et rechargé ; clé inconnue refusée ; type invalide refusé ; clé réservée refusée ; fichier absent créé ; `if_revision` périmée → conflit 409 ; deux saves concurrents avec la même révision → un seul gagne, fichier valide ; échec d'écriture simulé → fichier d'origine intact ; secret masqué dans la réponse et les logs (`***`, jamais la valeur ni sa longueur) ; événement `plugin.<id>.config.changed` émis.
- **Hot reload** : un plugin abonné reçoit `on_change` après un save (intégration réelle) ; une config invalide ne déclenche pas `on_change` et conserve l'ancienne.
- **Route** : sans jeton → 401 ; plugin inconnu → 404 ; patch valide → 200 et valeurs masquées ; invalide → 422 ; audit ; un plugin ne peut pas toucher un autre plugin (par construction de la route admin et côté SDK).
- **SDK** : save en Active, refus après Stop, provider non câblé, subprocess (supporté ou refus explicite testé).
- **UI** : formulaire généré depuis un schéma, valeurs affichées, secret jamais pré-rempli, sauvegarde, erreurs par champ, annulation, état vide, confirmation.
- `scripts/run-tests.sh lint` vert ; suite complète à la fin.

## 9. Critères d'acceptation

1. `ctx.config.save(patch)` et `PUT /api/core/plugins/{id}/config` modifient la configuration avec validation préalable et écriture atomique.
2. Une configuration invalide ne modifie jamais le fichier ni la config active.
3. Le hot reload est observé par le plugin après un save.
4. Aucun secret n'est exposé en réponse, log ou événement ; les valeurs masquées sont testées.
5. Chaque écriture est auditée (principal, plugin, clés, résultat).
6. L'onglet Configuration de l'UI permet d'éditer et de sauvegarder, avec erreurs et état vide corrects.
7. `documentation/` est intacte ; aucun commit.
8. Tous les tests passent (résultats exacts dans le rapport).

## 10. Validation humaine

L'agent produit `prompts/reports/15-10-plugin-config-editing-report.md` (statut proposé, résumé, fichiers, décisions, tests exacts, AC PASS/FAIL/PARTIAL avec preuve, risques). L'orchestrateur rejoue les tests d'écriture atomique, de hot reload et de masquage avant validation. L'agent s'arrête : aucun prompt ultérieur sans validation.

## 11. Ne pas modifier

- `documentation/` (divergences → section H).
- `next_step.md`.
- `prompts/README.md`, prompts validés, `prompts/reports/decisions-journal.md`.
- L'ordre de fusion de la configuration et les overrides globaux.
- La page Paramètres (04-11) au-delà d'une factorisation sans changement.
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables : écriture Core atomique, routes admin, SDK save, formulaire UI, tests, rapport.

Pièges :
- Un patch partiel doit être fusionné avec la config effective **avant** validation, sinon un `extra="forbid"` validera un objet incomplet.
- Ne pas écrire dans le fichier global `orbit.toml` (overrides) sans décision explicite.
- Le watcher de fichiers peut réagir à notre propre écriture : éviter une double notification incohérente (écrire puis publier une seule fois).
- `os.replace` ne suffit pas sans `fsync` du fichier et du répertoire pour l'atomicité en cas de coupure.
- Ne jamais envoyer la valeur d'un secret au client, même masquée par `***` si cela laisse deviner sa longueur.
- Un formulaire généré depuis un schéma JSON doit rester borné (profondeur, nombre de champs).
