# Rapport 12-01 — Plugin complet d'exemple

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)**. Le plugin de référence et son consommateur
s'installent, s'activent et déroulent le scénario 11 §8 de bout en bout sur un vrai Core,
sans aucune modification du Core, du SDK, de l'UI Host ni des plugins existants. Deux
points de friction SDK sont signalés (section 7) et contournés dans le code du plugin ;
aucun n'est indispensable au scénario vert. Les frictions restent des **propositions non
appliquées** (contrat dans `CapabilityDefinition`, publication du descriptif `orbit.view/1`
via `ctx.ui`), à trancher dans une évolution SDK ultérieure.

Revue orchestrateur : `ruff`/`format`/`mypy` verts (309 fichiers, 169 sources), 11 tests
ciblés **11 passed** (rejoués), `documentation/` intacte, aucun commit. Le bogue Core latent
signalé (notification de santé émise avec la source `core.health`, refusée par le
NotificationCenter) a été **corrigé par l'orchestrateur** : source canonique `core` dans
`HealthMonitor._notify` + assertion de test ; 47 tests santé/notifications verts. Le
`CapabilityUnavailable` en E2E reste PARTIAL (couvert à la frontière SDK en unitaire).

---

## 1. Résumé des changements

- Création du dossier standard `plugins/` (04 §2) avec deux plugins complets :
  - **`github-connector`** (profil « connecteur », 04 §8) : expose les cinq familles
    (API, outils, MCP, vue UI, événements) plus une capacité `generic` `pr-feed@2`,
    consomme la configuration, le stockage et l'outil natif `tool:core:time.now@1` ;
  - **`ci-monitor`** (consommateur) : découvre `pr-feed`, demande l'accès de façon non
    bloquante, fonctionne en mode dégradé, invoque après accord, retombe proprement en
    dégradé après révocation (`PermissionDenied` = état normal), sans boucle de retry.
- Création des tests E2E du scénario (vrai processus Core), d'un test du mode
  `CapabilityUnavailable` (frontière SDK, contexte factice) et des tests statiques de
  conformité ARCH-002/ARCH-003.
- Aucun fichier existant modifié : `git status` ne montre que des ajouts (`plugins/`,
  trois fichiers de tests).

## 2. Description des plugins

### 2.1 `github-connector` (fournisseur de référence)

Sujet métier simple et autoportant : un connecteur GitHub **simulé** (aucun réseau réel),
données locales dans `ctx.storage` (`pulls/snapshot`), trois PR de démonstration.

| Élément | Réalisation |
|---|---|
| Routes API (`kind: api`) | Surface `pulls@1` : `GET /pulls` et `POST /sync`, avec schémas de requête/réponse |
| Outils (`kind: tool`) | `github.list-prs` (lecture) et `github.sync` (effectif), schémas d'entrée/sortie |
| MCP (`kind: mcp`) | Outil MCP `list-prs` via `ctx.mcp.register_tool` (nom de capacité `tool.list-prs`) |
| Vue UI | `ctx.ui.register_view(id="pulls")` conforme `orbit.ui`, déclaration `ui.navigation` (`github-connector.pulls`), icône `git-pull-request` du dictionnaire Lucide, texte via `ctx.resources.i18n` |
| Événement | `event.github-connector.synced` publié dans son propre espace (PERM-001) |
| Capacité générique | `generic:github-connector:pr-feed@2` (`pr-feed@2`, contrat `schemas/capabilities/pr-feed.v2.schema.json`) |
| Consommations | `ctx.config` (défauts du manifeste), `ctx.storage`, outil natif `tool:core:time.now@1`, `ctx.resources`, `ctx.events`, `ctx.lifecycle` |
| Cycle de vie | `on_initialize` = enregistrements seuls ; `on_start` = config, restauration, une synchro, tâche inventoriée `sync-loop` ; `on_stop` idempotent borné (annule et attend la tâche) ; `health_check` utile |

### 2.2 `ci-monitor` (partenaire de consommation)

Consommateur du contrat `pr-feed` (ARCH-003 : il ne nomme jamais le fournisseur).

- `on_start` : lecture de la configuration, restauration de l'état stocké, un cycle de
  rafraîchissement, puis tâche inventoriée `feed-watch` (`ctx.lifecycle.create_task`).
- Cycle complet : `discover(kind="generic")` → état `not_authorized` → `request_access`
  avec raison (non bloquant) → mode dégradé `awaiting_grant` → après grant, invocation
  autorisée → après révocation, `PermissionDenied` capturé, mode dégradé
  `permission_denied`, aucun retry serré.
- Expose une surface API `feed@1` (`GET /status`, `POST /sync`) pour observer l'état.
- `on_stop` idempotent : annule la tâche, vide la référence de contexte.

## 3. Fichiers créés

```text
plugins/github-connector/orbit.plugin.yaml
plugins/github-connector/plugin.py
plugins/github-connector/requirements.txt
plugins/github-connector/github_connector_plugin/__init__.py
plugins/github-connector/github_connector_plugin/plugin.py
plugins/github-connector/github_connector_plugin/api.py
plugins/github-connector/github_connector_plugin/tools.py
plugins/github-connector/github_connector_plugin/mcp.py
plugins/github-connector/github_connector_plugin/events.py
plugins/github-connector/assets/i18n/en.json
plugins/github-connector/assets/icons/git-pull-request.svg
plugins/github-connector/schemas/config.schema.json
plugins/github-connector/schemas/capabilities/github.list-prs.schema.json
plugins/github-connector/schemas/capabilities/github.sync.schema.json
plugins/github-connector/schemas/capabilities/pr-feed.v2.schema.json
plugins/ci-monitor/orbit.plugin.yaml
plugins/ci-monitor/plugin.py
plugins/ci-monitor/requirements.txt
plugins/ci-monitor/ci_monitor_plugin/__init__.py
plugins/ci-monitor/ci_monitor_plugin/plugin.py
plugins/ci-monitor/ci_monitor_plugin/api.py
plugins/ci-monitor/schemas/config.schema.json
tests/e2e/test_example_plugin.py
tests/unit/test_example_plugin_consumer.py
tests/unit/test_example_plugin_conformity.py
```

Modifiés : **aucun**. Supprimés : **aucun**.

## 4. Architecture / composants concernés

- Couche plugin uniquement (`plugins/`), via `orbit.sdk` : `PluginContext`, `ctx.api`,
  `ctx.tools`, `ctx.mcp`, `ctx.capabilities`, `ctx.events`, `ctx.ui`, `ctx.storage`,
  `ctx.config`, `ctx.resources`, `ctx.lifecycle`.
- Le Core, le SDK, l'UI Host et `examples/hello-world` ne sont pas touchés (ARCH-002/005).
- Communication inter-plugins : exclusivement le `CapabilityRegistry` (ARCH-003).

## 5. Tests exécutés et résultats

### 5.1 Nouveaux tests

| Suite | Commande | Résultat |
|---|---|---|
| E2E scénario | `uv run pytest tests/e2e/test_example_plugin.py -q --no-cov` | **5 passed** |
| Conformité statique | `uv run pytest tests/unit/test_example_plugin_conformity.py -q --no-cov` | **3 passed** |
| Modes dégradés (frontière SDK) | `uv run pytest tests/unit/test_example_plugin_consumer.py -q --no-cov` | **3 passed** |

Lint des plugins (hors périmètre du `Makefile`, voir §7) :
`uv run ruff check plugins` et `uv run ruff format --check plugins` → verts.

### 5.2 Suite complète

`make test` (ruff + mypy + pytest complet, y compris E2E UI) :

`make test` (ruff + mypy + pytest complet, y compris E2E UI) : **EXIT 0**,
`1596 passed, 4 warnings in 524.63s (0:08:44)`. Le lint (`ruff check`,
`ruff format --check`) et le typage (`mypy`, 169 sources) sont verts dans la même
commande. Aucun test flaky n'a échoué lors de cette exécution (les cas connus
`test_runtime_manager_subprocess.py` / `test_plugin_manager_integration` sont passés).

La suite complète a démarré avant les dernières retouches cosmétiques (i18n de la vue,
`@1` dans les recommandations, annotation `Mapping`) : les trois fichiers de tests
concernés ont été rejoués après ces retouches et donnent **11 passed in 21.42s**
(`ruff` vert sur `plugins/` et sur les tests).

## 6. Critères d'acceptation

| AC | Verdict | Preuve |
|---|---|---|
| AC1 — installation/activation standard sans modification Core/SDK | PASS | Fixtures E2E : `github-connector` et `ci-monitor` atteignent `active` via le pipeline ; `git status` ne montre aucune modification nouvelle sous `core/`, `sdk/`, `ui/` |
| AC2 — cinq expositions servies et visibles | PASS | `test_reference_plugin_exposes_the_five_capability_families` : inventaire capacités (`api`, `tool` ×2, `mcp`, `generic`), catalogue outils, exposition MCP, vue enregistrée, `GET /pulls`, `POST /sync` (`event_id` + `event_type` + `clock_source=native`), OpenAPI plugin |
| AC3 — cycle découverte → demande → accord → invocation → révocation avec audit | PASS | `test_full_capability_journey` (étapes 1, 2, 3, 6) ; `test_external_client_without_grant_is_refused_and_audited` vérifie l'entrée d'audit `access.denied` d'un principal externe |
| AC4 — manifeste complet, rapprochement MANIFEST-001 sans écart | PASS | Le manifeste complet s'active ; `test_manifest_reconciliation_gap_fails_the_activation` prouve qu'un écart déclaré/non enregistré échoue avec `MANIFEST-001 … ghost.tool` et compensation (aucune inscription résiduelle) |
| AC5 — cycle de vie correct (tâches tracées, Stop idempotent, pas de ressource résiduelle) | PASS | Tâches créées via `ctx.lifecycle.create_task` ; `on_stop` idempotent borné ; `test_full_capability_journey` étape 5 (redémarrage réel : état cohérent, tâche recréée — la révocation suivante est observée par la boucle) |
| AC6 — aucun import interne du Core, aucune communication directe | PASS | `tests/unit/test_example_plugin_conformity.py` (3 tests : imports `orbit.core.*`/`orbit._*`, références croisées Python, références croisées manifestes) |
| AC7 — mise à jour mineure du fournisseur sans action consommateur | PASS | `test_full_capability_journey` étape 4 : `1.0.0 → 1.0.1`, la capacité reste `generic:github-connector:pr-feed@2`, le consommateur invoque toujours sans modification |

## 7. Points restants / frictions SDK

1. **Identité de contrat absente du SDK (ARCH-009, CAP-007/008, DEC-P13).**
   `CapabilityDefinition` et `CapabilityDescription` n'exposent aucun champ `contract` :
   le consommateur n'a que le `name` de la capacité pour résoudre un contrat, alors que
   le manifeste sait déclarer `contract:` pour les capacités `generic`. Contournement :
   convention de nom (`feed_contract: pr-feed` en configuration). Proposition (non
   appliquée) : ajouter un champ optionnel `contract` à `CapabilityDefinition` /
   `CapabilityDescription` et un filtre `contract` à `discover` (MINOR rétrocompatible,
   SDK-005).
2. **Publication du descriptif de vue impossible côté plugin (DEC-T10, `orbit.view/1`).**
   `ctx.ui` n'expose que `register_view` (navigation) : le descriptif de la page est publié
   par l'API d'administration (`PUT /api/plugins/<id>/ui/views/<view>/descriptor`), étape
   opérateur du harnais de slice. Le plugin ne peut donc pas fournir lui-même le contenu de
   sa page. Proposition (non appliquée) : `ctx.ui.register_descriptor(view_id, descriptor)`
   en Initialize, validé contre le schéma `orbit.view/1` embarqué.
3. **`CapabilityUnavailable` non atteignable en E2E.** L'API d'administration n'offre pas
   de « pause » de plugin : un fournisseur arrêté voit ses capacités **retirées**
   (`CapabilityNotFound`, LC-006), et `CapabilityUnavailable` n'est observable que pendant
   la fenêtre `pausing/stopping` (arch. 11 §6). Le test E2E accepte donc
   `capability_not_found`/`capability_unavailable` ; le mapping `CapabilityUnavailable` est
   couvert à la frontière SDK par `tests/unit/test_example_plugin_consumer.py`.
4. **Ordre d'activation non garanti entre plugins.** Au `on_start` du consommateur, le
   fournisseur peut ne pas être encore actif : `request_access` échouerait alors en
   `CapabilityNotFound`. Le plugin traite ce cas (mode dégradé + nouvelle découverte dans
   la tâche de fond) ; à documenter dans le guide développeur (12-03).
5. **Événements plugin non observables en lecture.** Le WebSocket d'administration filtre
   les familles `event.*` (DEC-T05) et aucune API ne relit le bus : la publication est
   prouvée par l'`event_id`/`event_type` Core-stampés renvoyés par la route `POST /sync`
   (et par le succès de l'appel, qui lèverait `PermissionDenied` sinon), pas par une
   souscription externe.
6. **Lint des plugins hors du `Makefile`.** `make lint` cible `core/src sdk/src tests` ;
   `plugins/` n'est pas couvert (mypy non plus). Vérifié manuellement (ruff vert) ;
   proposition : ajouter `plugins` à la cible `lint` dans une étape dédiée.
7. **Observation hors périmètre : bogue Core préexistant.** Un plugin qui déclare une
   santé `degraded` déclenche une notification émise avec la source `core.health`, refusée
   par le `NotificationCenter` (`NotificationValidationError: Invalid notification
   source 'core.health'`) et journalisée en `ERROR` (`core/src/orbit/core/health/monitor.py`
   → `notifications/center.py`). Non modifié (hors périmètre) ; signalé pour correction.

## 8. Risques identifiés

- Les tests E2E démarrent de vrais processus Core : sensibles à la charge machine (les
  attentes sont bornées à 30–90 s et les sondes tolèrent la fenêtre de démarrage).
- Le test de mise à jour dépend du watcher d'installation (délai anti-rebond ~2 s) : borne
  60 s.
- Les frictions 1 et 2 disparaîtraient avec des ajouts SDK MINOR ; en attendant, le plugin
  reste fonctionnel mais dépend de conventions documentées.

## 9. Décisions nécessitant une intervention humaine

- Valider le statut proposé (PARTIAL) et l'opportunité des propositions MINOR ci-dessus
  (contrat dans `CapabilityDefinition`, publication du descriptif de vue).
- Trancher le signalement du bogue de source de notification `core.health`.

## 10. Confirmations

- `documentation/` : **intacte** (aucune modification).
- Aucun commit, push, stash, checkout ou reset ; tout est resté non commité ; les
  changements non commités des phases précédentes n'ont pas été touchés.
- Aucun composant du Core, du SDK, de l'UI Host ni des plugins existants n'a été modifié.
