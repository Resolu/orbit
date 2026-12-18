# COMPTE RENDU — PROMPT 05-02 : PermissionManager, moteur d'autorisation et proxys SDK

| | |
|---|---|
| **Prompt** | 05-02 — PermissionManager : moteur d'autorisation et proxys SDK |
| **Statut proposé** | **VALIDATED** |
| **Prérequis vérifiés** | 05-01 VALIDATED · 00-03 VALIDATED · 03-01 VALIDATED (prompts/README.md §7) ; `decisions-journal.md` n'amende pas PERM-001 (politique appliquée telle quelle) |
| **make test** | ✅ pytest **1035 passed** (0failed) · ✅ `ruff check core/src sdk/src tests` · ✅ `ruff format --check core/src sdk/src tests` (198 fichiers) · ✅ `mypy` (120 fichiers, 0 erreur) |

---

## 1. Résumé des changements

### 1.1 Le moteur d'autorisation (`PermissionManager`) — tâche 1 & 2

`orbit.core.permissions.manager` (nouveau) : `PermissionManager(Service)`, composant Core
(`permission-manager`, dépendances `capability-registry` / `authorization-registry` / `audit-log`),
enregistré par le bootstrap (`app.py`) juste après l'`AuthorizationRegistry`.

- `check(consumer, capability, *, invocation_id, request_id) -> PermissionDecision` : réévalué
  **à chaque appel, sans aucun cache** (PERM-003, CAP-005, DEC-V12) ; consulte l'AuthorizationRegistry
  (grants re-lues à chaque fois), l'espace d'événements et les options de politique.
- Décision **explicite, jamais un booléen** : `PermissionDecision` (dataclass gelée) avec
  `allowed`, `cause` (`DecisionCause` : `granted`, `self_event_space`, `self_capability`,
  `safe_native_tool`, `pre_authorized`, `ui_local`, `no_grant_default_deny`, `grant_revoked`,
  `grant_suspended`, `invalid_reference`), `consumer`, `capability`, `grant_id`, `reason`.
- Politique par défaut de 12 §3 appliquée telle quelle : **refus par défaut** inter-principaux ;
  exceptions documentées câblées — espace d'événements propre (`event.<son-id>.*` en publication
  **et** abonnement dans son propre espace, jamais chez autrui), liste d'outils natifs « sûrs »
  (`PermissionOptions.safe_native_tools`, **vide** par défaut), pré-autorisation par politique
  (`pre_authorized_prefixes`, **vide** par défaut), principal UI locale (`user`) en lecture large.
  Une référence malformée est une décision `denied` auditées (jamais une exception).
- **Audit de chaque décision** (PERM-007) : entrée append-only `AuditLog`
  (`access.granted` / `access.denied`) avec principal, objet, résultat, `invocation_id`/`request_id`.
- Threading : évaluation **thread-agnostique** (voir §3.3 — connexion Core DB ouverte cross-thread,
  SQLite sérialisé) : un même chemin d'évaluation unique sert la boucle Core, les hooks sync
  (`asyncio.to_thread`), le thread IPC et l'exécuteur SDK, sans saut de boucle (pas de deadlock).

### 1.2 La séquence CORE-006 des proxys SDK — tâche 3

`orbit.core.sdkhost.invocation` (nouveau) : `CapabilityInvocationPipeline` applique, **dans l'ordre** :

1. **identification** — le principal est l'identité vérifiée injectée par le proxy
   (`plugin:<id>` dérivé du contexte Core ; PERM-004, SDK-001) : aucun champ du payload n'y contribue ;
2. **autorisation** — `PermissionManager.check` à chaque invocation, sans cache ; refus →
   `PermissionDenied` (causale explicite) ;
3. **vivacité** — `CapabilityRegistry.ensure_invokable` **après** la décision d'autorisation (un refus
   ne fuite pas l'état du fournisseur) : absent → `CapabilityNotFound`, pause/stop →
   `CapabilityUnavailable` (arch. 11 §6, arch. 12 §6) ;
4. **encadrement** — quota de fréquence par (consommateur, capacité), quota de taille de payload par
   kind, validation du payload contre le schéma d'entrée déclaré (draft 2020-12) **avant** le handler,
   exécution du handler sous timeout (`OperationTimeout`), validation du résultat contre le schéma de
   sortie + JSON-ready (les deux côtés, 11 §5) ;
5. **audit** — chaque décision (le manager) et chaque refus de quota (`quota.exceeded`) dans
   l'AuditLog ; toute failure handler sort en erreur SDK canonique (`SdkError`), jamais brute (GLOB-003).

Surfaces branchées :

- `ctx.capabilities.invoke` / `invoke_async` (SDK, nouveau dans `sdk/capabilities.py`) →
  `SdkCapabilitiesProvider.invoke_capability` → pipeline. La séquence est **identique in-process et
  subprocess** : le chemin IPC (`sdk/capabilities.invoke` dans `runtime/ipc_bridge.py`) answered by the
  same provider — un appel proxifié ne court-circuite jamais le check.
- `ctx.events.publish` / `subscribe` (`SdkEventProvider`) : vérification par type/pattern
  (`event:publish:<type>` / `event:subscribe:<pattern>`) **à chaque appel**, décision auditée ;
  le périmètre TEMPORAIRE de 03-01 est retiré (voir §1.4).
- Sans PermissionManager câblé, la surface d'invocation **reste fermée** (`CapabilityUnavailable`) :
  elle ne contourne jamais l'autorisation ; de même la factory ne livre pas de surface events sans
  moteur d'autorisation.

### 1.3 Quotas (12 §8) — tâche 5

`orbit.core.permissions.quotas` (nouveau) : `QuotaEnforcer` + `QuotaOptions`.

- Quota de **fréquence** par `(consommateur, capacité)` : défaut **100 invocations/min** (exemple
  « généreux » de 12 §8) ; fenêtre glissante en mémoire, par paire — un consommateur saturé ne
  pénalise jamais les autres.
- Quota de **taille de payload** par kind : `generic`/`tool`/`mcp` 1 Mio, `api` 64 Kio, défaut 1 Mio
  (la documentation ne fixe pas de nombre : défauts conservateurs, à calibrer en 06-01).
- Dépassement → erreur typée Core convertie en **`QuotaExceeded`** canonique + entrée d'audit
  `quota.exceeded`. Documenté dans l'interface : les quotas sont un mécanisme de **stabilité**, pas de
  sécurité ; un compteur de quota n'est jamais un état d'autorisation (CAP-005 intact).
- Nouveau code d'erreur IPC `QuotaExceeded` (-32109) et `SdkError` (-32110) dans `orbit.ipc.messages`.

### 1.4 Remplacement du mécanisme temporaire de 03-01 — tâche 4 (règle « modifications imprévues »)

Le mécanisme TEMPORAIRE de 03-01 (périmètre de nommage `event.<son-id>.*` codé en dur dans
`SdkEventProvider`) est **supprimé**. **Points d'appel migrés exactement** :

| Point d'appel 03-01 | Nouveau chemin |
|---|---|
| `SdkEventProvider.publish` (`core/src/orbit/core/sdkhost/providers.py`) | `PermissionManager.check(consumer, "event:publish:<type>")` |
| `SdkEventProvider.subscribe` (`core/src/orbit/core/sdkhost/providers.py`) | `PermissionManager.check(consumer, "event:subscribe:<pattern>")` |

Les refus observables restent les mêmes (`PermissionDenied`), mais la décision est désormais pilotée
par la politique 12 §3 + les grants, et auditée. Les tests de 03-01
(`tests/unit/test_sdk_events.py::TestTemporaryNamespacePerimeter`) sont migrés en
`TestEventsAuthorization` (mêmes scénarios, politique réelle).

**Décision de conception signalée à la validation humaine (voir §6)** : la doc (arch. 12 §3) décrit
l'espace propre comme `plugin.<son-id>.*` alors que le bus réel implémenté depuis 01-03/03-01
namespace les événements plugin sous `event.<id>.*` (catalogue `event.*.*`). La politique est
implémentée sur **l'espace réel** (`event.<son-id>.*` ; les types `plugin.<id>.*` restent des
événements Core/état réservés). Signal doc à traiter côté documentation (non modifiée, interdite).

### 1.5 Erreurs canoniques — tâche 6

`PermissionDenied` (grant absente/révoquée/suspendue, causale dans le message),
`CapabilityNotFound` (fournisseur absent/arrêté), `CapabilityUnavailable` (pause/stop ou surface non
câblée), `QuotaExceeded` (stabilité), `OperationTimeout` (encadrement), `SdkError` (failure interne
convertie). Ordre délibéré : l'autorisation précède la vivacité (arch. 12 §6) ; les traductions IPC
(`ipc_bridge._error`, `canonical_to_sdk_error`) couvrent les nouveaux codes.

### 1.6 Création de grants — tâche 7 (SDK-004)

Aucune mutation de grant dans le SDK : vérifié structurellement par tests (balayage des surfaces
`ctx`, `ctx.capabilities`, `ctx.events` — aucun callable de création/modification/révocation ; le
`PermissionManager` n'est jamais exposé au SDK) et fonctionnellement (la grant reste `active` après
des appels SDK). Les grants restent créées uniquement par décision humaine via l'API d'administration
de 05-01 (`AuthorizationRegistry.grant/revoke/suspend/restore`).

---

## 2. Fichiers créés / modifiés / supprimés

**Créés (6)**
- `core/src/orbit/core/permissions/manager.py` — PermissionManager, décisions, politique 12 §3
- `core/src/orbit/core/permissions/quotas.py` — QuotaEnforcer, QuotaOptions, erreurs typées
- `core/src/orbit/core/sdkhost/invocation.py` — CapabilityInvocationPipeline (CORE-006)
- `tests/unit/test_permission_manager.py` — 17 tests unitaires du moteur
- `tests/unit/test_quota_enforcer.py` — 7 tests unitaires des quotas
- `tests/integration/test_permission_manager_integration.py` — 11 tests, scénarios 1-7 du prompt §8

**Modifiés (24)**
- Core : `core/src/orbit/core/app.py` (construction + enregistrement + câblage factory),
  `core/src/orbit/core/permissions/__init__.py` (exports), `core/src/orbit/core/permissions/audit.py`
  (action additive `quota.exceeded`), `core/src/orbit/core/permissions/capabilities.py` (export des
  erreurs), `core/src/orbit/core/permissions/refs.py` (export `CapabilityRefError`),
  `core/src/orbit/core/runtime/ipc_bridge.py` (méthode IPC `sdk/capabilities.invoke`, garde
  JSON-ready, codes d'erreur), `core/src/orbit/core/sdkhost/capabilities.py` (invoke_capability,
  pipeline, set_host_loop), `core/src/orbit/core/sdkhost/factory.py` (permission_manager/audit_log/
  quotas en options, pas de surface events sans moteur), `core/src/orbit/core/sdkhost/providers.py`
  (migration 03-01 → manager), `core/src/orbit/core/storage/core_db.py` (voir §3.3)
- SDK : `sdk/src/orbit/ipc/messages.py` (codes -32109/-32110), `sdk/src/orbit/sdk/_host.py`
  (protocole provider : `invoke_capability`), `sdk/src/orbit/sdk/capabilities.py`
  (`invoke`/`invoke_async`, SDK-004 doc), `sdk/src/orbit/sdk/context.py`, `sdk/src/orbit/sdk/errors.py`,
  `sdk/src/orbit/sdk/events.py` (docstrings : périmètre réel, plus de TEMPORARY),
  `sdk/src/orbit/sdk/host/providers.py` (IpcCapabilitiesProvider)
- Tests : `tests/conftest.py` (helpers `build_permission_stack`/`stop_permission_stack`),
  `tests/integration/test_event_bus_wiring.py` (ordre d'arrêt + `permission-manager`),
  `tests/integration/test_hello_world_plugin.py`, `tests/integration/test_permissions_registries.py`,
  `tests/integration/test_runtime_manager_subprocess.py`, `tests/integration/test_sdk_contract.py`
  (câblage de la stack d'autorisation réelle), `tests/unit/test_sdk_events.py` (migration 03-01)

**Supprimés : aucun.** Aucun commit, aucun push. `documentation/` et `prompts/` intacts.

---

## 3. Découvertes et décisions hors périmètre strict (à valider)

1. **`CoreDatabase._connect` : `check_same_thread=False`** (`core/src/orbit/core/storage/core_db.py`).
   Pourquoi : les proxys SDK appellent le moteur depuis plusieurs threads internes (hooks sync via
   `asyncio.to_thread` — DEC-V20 « threads internes », thread IPC des subprocess, exécuteur SDK) ;
   la connexion unique du Core DB (STOR-002 intact : une connexion par fichier, un processus) était
   créée avec le verrou de thread SQLite par défaut, ce qui levait
   `SQLite objects created in a thread can only be used in that same thread` sur tout appel proxifié
   (découvert par `test_runtime_manager_subprocess`). Conséquences : SQLite tourne en mode sérialisé
   (`sqlite3.threadsafety == 3`, vérifié : 3.53.1), chaque statement reste en autocommit
   (`isolation_level=None`, déjà le cas) — pas d'entrelacement de transactions ; aucun schéma ni
   migration changé. **Une décision VALIDATED (01-06/STOR-002) n'est pas remise en cause** (le
   invariant « une seule connexion par fichier » est conservé) mais la modification touche un
   livrable antérieur : validation humaine demandée.
2. **Appel SDK sync fait SUR la boucle** (`sdk/capabilities.py::invoke`) : au lieu de déléguer puis
   bloquer la boucle (ce qui deadlockait avec tout marshal retour boucle), l'appel tourne
   directement ; l'encadrement reste garanti Core-side (timeout handler du pipeline). Comportement
   borné, documenté dans le code — surface nouvelle de 05-02, pas de régression 03-01.
3. **Révocation du système de « saut vers la boucle »** : une première implémentation marshalait
   l'évaluation sur la boucle Core ; elle deadlockait dès qu'un appel sync était fait sur la boucle
   (la boucle bloquée ne pouvait pas exécuter l'évaluation demandée). Modèle final : évaluation
   thread-agnostique (§1.1) + handler marshallé sur la boucle depuis un thread worker, ou exécuté
   dans un executor dédié quand l'appelant est la boucle. Documenté dans `manager.py`/`invocation.py`.

---

## 4. Tests exécutés et résultats

| Commande | Résultat |
|---|---|
| `uv run pytest tests` | **1035 passed**, 0 failed, 0 error (~4 min) |
| `uv run pytest tests/unit/test_permission_manager.py tests/unit/test_quota_enforcer.py` | 24 passed |
| `uv run pytest tests/integration/test_permission_manager_integration.py` | 11 passed |
| `uv run ruff check core/src sdk/src tests` | All checks passed |
| `uv run ruff format --check core/src sdk/src tests` | 198 files already formatted |
| `uv run mypy` | Success: no issues found in 120 source files |

Les 7 scénarios du prompt §8 sont couverts par
`tests/integration/test_permission_manager_integration.py` : refus par défaut + espace propre (1),
révocation à chaud sans redémarrage (2), quota de fréquence `QuotaExceeded` + audit et payload
surdimensionné rejeté **avant** le handler (3), audit des refus avec principal/objet/décision/contexte
(4), usurpation d'identité dans le payload ignorée et auditée sous l'identité vérifiée (5),
`OperationTimeout` + exception handler → erreur canonique (6), aucune mutation SDK de grant (7).

---

## 5. Critères d'acceptation (preuves)

1. **check() à chaque invocation, sans cache** — `test_revocation_is_effective_at_the_next_invocation`
   (intégration) + `test_revocation_is_effective_at_the_next_check_without_cache` (unitaire) : révocation
   → l'invocation/check suivant échoue, sans invalidation.
2. **Politique 12 §3 telle quelle** — tests unitaires du manager (refus par défaut, espace propre,
   safe-tools vide, pré-autorisation vide, UI locale) ; options configurables.
3. **CORE-006 complet** — `CapabilityInvocationPipeline` (ordre identification → autorisation →
   vivacité → encadrement → audit) testé via les proxys SDK réels ; même chemin pour subprocess
   (`test_subprocess_end_to_end_with_pipeline` passe avec le moteur câblé).
4. **03-01 remplacé et signalé** — §1.4 (liste exacte des points d'appel migrés) ;
   `TestTemporaryNamespacePerimeter` n'existe plus.
5. **Quota → `QuotaExceeded`, sans pénaliser les autres** — compteur par (consommateur, capacité)
   (`test_rate_quota...` + tests unitaires `QuotaEnforcer` par paire).
6. **Tous les refus et accès dans l'AuditLog** — le manager audite chaque décision ; les quotas
   auditent chaque dépassement ; vérifié par requêtes `AuditLog.query` dans les tests.
7. **Aucune mutation SDK de grant** — §1.6, tests dédiés (structurel + fonctionnel).

---

## 6. Risques et décisions nécessitant une intervention humaine

1. **Calibration des quotas (06-01)** : défauts 100 inv/min et tailles par kind (1 Mio / 64 Kio)
   appliqués conformément à 12 §8/l'esprit du journal ; à calibrer.
2. **Liste des outils natifs « sûrs »** : option câblée, **vide** par défaut (aucun outil natif
   autorisé tant que la Core ne livre pas sa liste).
3. **Divergence doc arch. 12 §3** : espace d'événements propre décrit comme `plugin.<son-id>.*`, bus
   réel = `event.<id>.*` — implémenté sur le réel ; **signal de correction documentaire à arbitrer**
   (`documentation/` intouchable dans ce prompt).
4. **Modification d'un livrable 01-06** (`CoreDatabase._connect`, `check_same_thread=False`) et
   politique d'appel sync-on-loop (§3) : validation humaine demandée (aucune décision VALIDATED
   contredite, mais composant antérieur touché).
5. **Multi-provider (DEC-V30)** : l'invocation adresse une référence canonique à fournisseur unique ;
   la résolution contract-level multi-fournisseurs reste à venir.

---

## 7. Conclusion

Le PermissionManager est en place : refus par défaut vérifié, révocation immédiate prouvée par test,
séquence CORE-006 complète sur `ctx.capabilities` et `ctx.events` (in-process **et** subprocess),
audit des refus en append-only, quotas de stabilité, erreurs canoniques, aucun chemin SDK de mutation
de grants. **Statut proposé : VALIDATED** — Vibe s'arrête ici et attend la validation humaine.
