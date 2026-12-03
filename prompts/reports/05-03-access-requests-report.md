# COMPTE RENDU — PROMPT 05-03 : Demandes d'accès (access requests) et `ctx.permissions`

| | |
|---|---|
| **Prompt** | 05-03 — Demandes d'accès : `request_access`, état dans la découverte, API d'administration, notification dégradée, `ctx.permissions` |
| **Statut proposé** | **PARTIAL** — cycle complet ✅ mais **variante de notification dégradée assumée et documentée** (le NotificationCenter de la phase 09, UI-EVOL-01, n'est pas livré ; transition vers le prompt 09-02 listée au §6.3) |
| **Prérequis vérifiés** | 05-02 VALIDATED · 00-03 VALIDATED (prompts/README.md §7). **Un écart de prérequis a été constaté et comblé** : `ctx.capabilities.discover` n'avait jamais été livré (03-01 n'expose pas de surface capabilities ; 05-01 ne livre que l'exposition `expose()`). La tâche 2 du prompt exigeant `discover()` avec état d'autorisation, la surface a été implémentée dans ce prompt — voir §5.1 |
| **make test** | ✅ pytest **1081 passed** (0 failed) · ✅ `ruff check core/src sdk/src tests` · ✅ `ruff format --check core/src sdk/src tests` (204 fichiers) · ✅ `mypy` (122 fichiers, 0 erreur) |

---

## 1. Résumé des changements

### 1.1 Le registre des demandes d'accès (`AccessRequestRegistry`) — tâche 1

`orbit.core.permissions.requests` (nouveau) : `AccessRequestRegistry(Service)` — composant Core
(`access-request-registry`, dépendances `storage` / `audit-log` / `capability-registry` /
`authorization-registry`), enregistré par le bootstrap juste après le `PermissionManager`.

- `create(consumer, capability, reason) -> AccessRequest` : **non bloquant** (CAP-003) — la demande
  est persistée en état `pending` et retournée immédiatement ; personne n'attend la décision
  (CAP-004, PERM-002). Le consommateur est le principal **vérifié** injecté par le Core
  (`plugin:<id>`, PERM-004) ; la capacité ciblée doit être **active** dans l'inventaire du
  `CapabilityRegistry` — une référence inconnue/malformée est l'erreur typée
  `CapabilityNotFoundError`/`CapabilityRefError`, **jamais une demande `pending`** (§8 test 4).
  Le manifeste du consommateur ne borne jamais la demande (12 §5, DEC-V11) : une capacité jamais
  déclarée par le demandeur est demandable (critère d'acceptation 6, testé).
- **Politique de doublon (choix documenté, §6.1)** : un second `create()` sur la même paire
  (consommateur, capacité) tant qu'une demande est `pending` **met à jour le `reason`** (+ `updated_at`)
  et retourne la demande existante — pas de duplication, pas de rejet ; le plugin qui reformule sa
  demande n'est pas puni, et l'UI de décision voit une seule demande à jour.
- `decide(request_id, *, granted, decided_by) -> AccessRequest` : la **décision humaine** (CUI-804).
  L'accord crée une grant `active` via `AuthorizationRegistry.grant` en nommant `granted_by` et en
  portant la raison de la demande (12 §6) ; le refus laisse la demande en état `rejected`
  **consultable, jamais supprimée** (CUI-804 : un refus est un état, pas une disparition).
  Une décision sur une demande non-`pending` lève `AccessRequestStateError` (rejet explicite du
  double choix, 409 côté API) ; une demande couverte par une grant existante → `DuplicateGrantError`
  (409, révocation d'abord). Les deux voies sont auditées et notifiées (`on_decided`).
- Requêtes : `get`, `list(consumer=, state=)`, `pending_request(consumer, capability)`,
  `latest_request(consumer, capability, state)`.
- **Découplage CORE-003** : le registre n'importe jamais l'EventBus ; les publications passent par
  les callbacks injectés `on_created` / `on_decided`, câblés par le bootstrap (`app.py`).

### 1.2 Persistance et migration — §7

`core_db.py` : **migration v5 `access-requests-table`** — table `access_requests` dans `orbit.db`
(`request_id` PK, `consumer`, `capability`, `reason`, `state` `pending|granted|rejected`,
`created_at`, `updated_at`, `decided_at`, `decided_by`, `grant_id`) + 3 index (par consumer+state,
par capability, par state). La demande vit **dans la base**, jamais dans le système de notification
(point de vigilance §12 du prompt respecté).

### 1.3 L'état d'autorisation dans la découverte — tâche 2

`orbit.core.sdkhost.capabilities` — **`SdkCapabilitiesProvider.discover_capabilities`** (nouveau ;
voir §5.1 sur l'écart de prérequis) :

- lecture **large** (CAP-001, wall-of-glass arch. 11 §7) : toutes les capacités actives, y compris
  celles que l'appelant ne peut pas invoquer — c'est ce qui permet de construire une demande ;
- chaque ligne porte le **contrat déclaré seul** (CAP-002) + l'**état d'autorisation** de l'appelant :
  `authorized` (grant active ou exception de politique documentée) / `pending_request` (CAP-003) /
  `rejected` (refus consultable, CUI-804) / `not_authorized` (refus par défaut, PERM-001) ;
- l'état est recalculé **à chaque appel, sans cache** (CAP-005), via la voie de **consultation non
  auditée** `PermissionManager.evaluate()` (voir §5.3) — une découverte n'est pas une tentative
  d'accès (12 §7) : elle ne produit aucune entrée d'audit (testé).

### 1.4 La surface SDK — tâches 1, 2 et 5

`sdk/src/orbit/sdk/capabilities.py` (SDK **1.2.0**, MINOR rétrocompatible, DEC-P10/SDK-005) :

- `ctx.capabilities.discover(kind=)` / `discover_async()` → `CapabilityDescription`
  (référence canonique, kind, provider, name, major, version, description, schémas déclarés,
  idempotent, statut de disponibilité, `authorization_state: AuthorizationState`) ;
- `ctx.capabilities.request_access(capability, reason)` / `request_access_async()` →
  `AccessRequest` (request_id, capability, reason, state, created_at) — retour **immédiat**,
  décision observée ensuite via `is_authorized` ou les événements (CAP-003/CAP-004) ;
- `ctx.capabilities.is_authorized(capability)` / `is_authorized_async()` : **consultation
  ponctuelle** — jamais un token, jamais un cache (CAP-005), nommée et documentée comme telle ;
  la révocation est visible à la consultation suivante ; l'appel ne crée ni ne modifie rien.

### 1.5 `ctx.permissions` réel (07 §3.9) — tâche 5

`sdk/src/orbit/sdk/permissions.py` (nouveau) : `PermissionAccess` — surface **strictement en
lecture** (SDK-004, DEC-V11) :

- `my_grants()` / `my_grants_async()` → `GrantView` : les grants **du plugin appelant**, le
  principal étant l'identité vérifiée (PERM-004 : aucun paramètre d'identité accepté) ; tous les
  états sont retournés (CUI-801 : une grant révoquée apparaît avec son état, rien ne disparaît) ;
- `is_authorized(capability)` : même consultation ponctuelle que ci-dessus (CAP-005) ;
- `request(capability, reason)` : **alias** de `ctx.capabilities.request_access` (07 §3.9) —
  même demande non bloquante, jamais une grant (PERM-002).
- **Aucune méthode de mutation n'existe** (test structurel `test_sdk_004_no_mutation_method_exists`
  et sweep d'intégration) ; fournisseur non câblé → `CapabilityUnavailable` (même motif que les
  autres surfaces).

### 1.6 API d'administration — tâche 3

`core/src/orbit/core/api/service.py` + `routes.py` + `models.py` :

- `GET /api/core/permissions/requests` (filtres `state`, `consumer`) — liste en lecture seule,
  projection pour l'UI de décision de 05-04 (ui 08 §2 « Demandes en attente », CUI-803) ;
- `POST /api/core/permissions/requests/{id}/grant` et `.../reject` — la **décision humaine** :
  `decided_by = LOCAL_PRINCIPAL` (`user`) ; 404 `NotFoundError` sur demande inconnue ; 409
  `ActionRefusedError` (code `VALIDATION_FAILED`) sur double décision ou grant existante (CUI-804) ;
  503 `CAPABILITY_UNAVAILABLE` si la vérité des permissions n'est pas câblée (déploiement réduit).
- L'accord passe par `AccessRequestRegistry.decide` → `AuthorizationRegistry.grant` (12 §6) —
  l'API d'administration ne crée jamais de grant par un autre chemin.

### 1.7 Notification — variante dégradée + notification du plugin — tâches 4 et 6

- **Variante dégradée assumée** (UI-EVOL-01/NotificationCenter non livré, reporté phase 09) :
  publication des événements Core **`core.access.request.created`** et
  **`core.access.request.decided`** (catalogue `events/model.py` : `AccessRequestCreatedData`,
  `AccessRequestDecidedData`) **et** persistance de la demande en base (`orbit.db`) pour
  consultation ultérieure. Le choix conditionnel est **explicité dans le code** (`app.py` et
  docstrings de `requests.py`/`model.py`) et dans ce compte rendu (§6.3).
- **Notification du plugin** (tâche 6, 11 §4) : l'accord publie en plus
  **`core.grant.changed`** (mécanisme 05-01 existant, déclenché par `AuthorizationRegistry.grant`) ;
  le refus est notifié par `core.access.request.decided` (`decision=rejected`). Testé en
  intégration : le plugin consommateur observe les trois événements.
- **Audit (CUI-804/PERM-007)** : nouvelles actions `AuditAction.ACCESS_REQUEST_CREATED` /
  `ACCESS_REQUEST_GRANTED` / `ACCESS_REQUEST_REJECTED` — création, accord **et** refus produisent
  chacun une entrée append-only (l'accord produit aussi `grant.created` via le registre d'autorisation).

### 1.8 Chemin IPC (subprocess) et factory

- `runtime/ipc_bridge.py` : six méthodes IPC `sdk/capabilities.discover|requestAccess|isAuthorized`
  et `sdk/permissions.myGrants|isAuthorized|request` — le chemin subprocess emprunte les mêmes
  providers Core que l'in-process (ARCH-002/ARCH-03 §4).
- `sdkhost/factory.py` : câblage `authorization_registry` + `access_request_registry` → provider
  capabilities ; nouveau `SdkPermissionsProvider` (propriété `permissions` du bundle `SdkProviders`).
- Sans la vérité d'autorisation câblée, la surface de lecture **reste fermée**
  (`CapabilityUnavailable`) : elle ne répond jamais sans les vérifications (ARCH-004).

---

## 2. Fichiers créés / modifiés

### Core

| Fichier | Changement |
|---|---|
| `core/src/orbit/core/permissions/requests.py` | **créé** — `AccessRequestState`, `AccessRequest`, `AccessRequestRegistry` (create/get/list/pending_request/latest_request/decide, callbacks `on_created`/`on_decided`) |
| `core/src/orbit/core/permissions/errors.py` | + `AccessRequestNotFoundError`, `AccessRequestStateError` |
| `core/src/orbit/core/permissions/audit.py` | + `ACCESS_REQUEST_CREATED/GRANTED/REJECTED` |
| `core/src/orbit/core/permissions/manager.py` | + `evaluate()` — consultation non auditée (§5.3) |
| `core/src/orbit/core/permissions/__init__.py` | + exports des nouveaux symboles |
| `core/src/orbit/core/storage/core_db.py` | **migration v5** `access-requests-table` |
| `core/src/orbit/core/events/model.py` | + `AccessRequestCreatedData`, `AccessRequestDecidedData`, catalogue `core.access.request.created/.decided` |
| `core/src/orbit/core/sdkhost/capabilities.py` | + `discover_capabilities`, `request_access`, `is_authorized`, `_authorization_state`, `_record_row` ; options `authorization_registry`/`request_registry` |
| `core/src/orbit/core/sdkhost/providers.py` | + `SdkPermissionsProvider` (lecture seule) |
| `core/src/orbit/core/sdkhost/factory.py` | câblage des registres d'autorisation/demandes ; `permissions_provider` dans `SdkProviders` |
| `core/src/orbit/core/runtime/ipc_bridge.py` | + 6 méthodes IPC (discover/requestAccess/isAuthorized, myGrants/isAuthorized/request) |
| `core/src/orbit/core/app.py` | construction de l'`AccessRequestRegistry` + producteur `core.access` + 2 publishers ; passage aux dépendances de la factory et de la `CoreAdminApi` |
| `core/src/orbit/core/api/models.py` | + `AccessRequestModel`, `AccessRequestListResponse`, `AccessRequestDecisionResponse` |
| `core/src/orbit/core/api/service.py` | + `list_access_requests`, `decide_access_request` (404/409/503) |
| `core/src/orbit/core/api/routes.py` | + 3 endpoints admin (GET liste, POST grant, POST reject) |

### SDK (1.1.0 → **1.2.0**, MINOR rétrocompatible)

| Fichier | Changement |
|---|---|
| `sdk/src/orbit/sdk/capabilities.py` | + `AuthorizationState`, `CapabilityDescription`, `AccessRequest`, `discover/_async`, `request_access/_async`, `is_authorized/_async` |
| `sdk/src/orbit/sdk/permissions.py` | **créé** — `PermissionAccess` (my_grants/is_authorized/request + variantes async), `GrantView`, `PERMISSIONS_VERSION` |
| `sdk/src/orbit/sdk/_host.py` | + protocole `PermissionsProvider` ; + 3 méthodes abstraites sur `CapabilitiesProvider` ; champ `permissions` dans `SdkProviders` |
| `sdk/src/orbit/sdk/context.py` | + slot `_permissions` et propriété `ctx.permissions` (refus à l'usage si non câblé, même motif que `ctx.capabilities`) |
| `sdk/src/orbit/sdk/host/providers.py` | + `IpcPermissionsProvider` ; `IpcCapabilitiesProvider` + 3 méthodes ; bundle/rebind mis à jour |
| `sdk/src/orbit/sdk/version.py`, `sdk/pyproject.toml`, `sdk/src/orbit/sdk/__init__.py` | version 1.2.0, exports |
| `sdk/CHANGELOG.md` | entrée **[1.2.0]** complète + ligne `ctx.permissions` du tableau des surfaces |

### Tests

| Fichier | Contenu | Résultat |
|---|---|---|
| `tests/unit/test_access_requests.py` | **créé** — 9 tests du registre (création/notifie, capacité inconnue, doublon, décision, double décision, refus consultable, 404, persistance) | 9 passed |
| `tests/unit/test_sdk_access_requests.py` | **créé** — 20 tests des proxys SDK (découverte/état, demande, consultation, cycle de vie SDK-002, unwired, ctx.permissions, alias, SDK-004, variantes async) | 20 passed |
| `tests/unit/test_admin_api_access_requests.py` | **créé** — 9 tests API admin (liste, filtre, 503 unwired, 401, grant+audit, 404, 409 double décision, refus consultable) | 9 passed |
| `tests/integration/test_access_requests_flow.py` | **créé** — 9 scénarios §8 (voir §3) | 9 passed |
| `tests/conftest.py` | `build_permission_stack(*, event_bus=None)` — câblage optionnel `core.grant.changed` (même motif que le bootstrap) | — |
| `tests/integration/test_event_bus_wiring.py` | ordre d'arrêt mis à jour (`access-request-registry` s'arrête juste avant `permission-manager`) | — |
| `tests/integration/test_permission_manager_integration.py` | sweep SDK-004 : `ctx.permissions` exempté (surface légitime en lecture livrée par 05-03 ; son propre sweep no-mutation vit dans `test_access_requests_flow.py`) | — |
| `tests/unit/test_sdk_context.py` | SDK 1.2.0 ; `permissions` déplacé des surfaces absentes vers les surfaces exposées (refus à l'usage) | — |

**Aucune modification** de `documentation/`, de `prompts/README.md`, des prompts, ni des interfaces
de 05-01/05-02 (ajouts uniquement ; `check()` et la politique de 05-02 consommés tels quels).
**Aucun commit ni push.**

---

## 3. Tests exécutés et résultats

- `make test` (= `ruff check` + `ruff format --check` + `pytest`) : ✅ **1081 passed**, 0 failed.
  (Une exécution antérieure a montré un échec isolé **flaky** de
  `test_runtime_manager_subprocess.py::test_transitions_are_identical_in_both_modes[subprocess]`
  (« IPC channel was closed » sous charge) ; le test passe seul et la suite complète repasse verte
  sans aucune modification — non lié à ce prompt.)
- `ruff check core/src sdk/src tests` : ✅ All checks passed.
- `ruff format --check core/src sdk/src tests` : ✅ 204 files already formatted.
- `mypy` (strict core/ et sdk/) : ✅ no issues found in 122 source files.

### Le scénario complet du §8 (validation humaine) — `tests/integration/test_access_requests_flow.py`

`test_full_flow_request_grant_invoke_revoke` : découverte (`not_authorized`) → demande
(`pending`, retour immédiat) → mode dégradé (invocation toujours refusée, `pending_request` en
découverte) → **accord humain** par la voie d'administration (`decide(granted=True,
decided_by="user")` → grant `active`) → `is_authorized == True` → **invocation réussie** →
**révocation** → invocation suivante **refusée** (`PermissionDenied`, PERM-005, sans redémarrage)
→ mode dégradé propre (la grant révoquée reste consultable via `my_grants()`, état `revoked`,
CUI-801) → audit de chaque étape. ✅ **Passe intégralement avec audit.**

Les 8 autres scénarios : non-blocage + rafraîchissement du motif sans duplication (CAP-003) ;
états de découverte `not_authorized → pending_request → authorized → not_authorized → rejected` ;
capacité inexistante/malformée → `CapabilityNotFound` (jamais `pending`) ; double décision →
`AccessRequestStateError` ; décision de demande inconnue → `AccessRequestNotFoundError` ; audit
(création + accord + refus, **consultations sans aucune entrée**) ; notification des deux décisions
(`core.access.request.created/.decided` + `core.grant.changed`) ; SDK-004 (aucune méthode de
mutation sur les deux surfaces, seule la décision humaine crée une grant).

---

## 4. Critères d'acceptation — preuves

| # | Critère | Preuve |
|---|---|---|
| 1 | Demande d'accès à une capacité active non autorisée, non bloquante | `test_request_is_non_blocking_and_degraded_mode_keeps_running` (retour immédiat, état `pending` persisté, invocations refusées pendant l'attente) |
| 2 | La découverte expose l'état d'autorisation du demandeur | `test_discovery_states_…` + `test_discover_returns_descriptions_with_authorization_state` (4 états, sans cache) |
| 3 | Accord/refus via l'API d'administration, les deux journalisés | `test_grant_creates_an_active_grant_and_audits`, `test_reject_leaves_the_request_consultable` (+ audit en intégration) |
| 4 | Plugin notifié de la décision ; mode dégradé propre après refus/révocation | `test_plugin_notified_of_request_and_decision_events` (3 types d'événements) ; `test_full_flow_…` étapes 6-7 |
| 5 | `ctx.permissions.my_grants()` / `is_authorized()` fonctionnels, strictement en lecture | `TestPermissionAccess` (20 tests SDK) + `test_sdk_surfaces_cannot_mutate_permissions` + `test_creation_grant_and_rejection_are_audited_consultations_are_not` |
| 6 | Une demande peut porter sur une capacité jamais déclarée par le consommateur | le manifeste n'intervient nulle part dans `create()` ; `test_full_flow_…` : `consumer` demande la capacité exposée par `provider` sans aucune déclaration préalable |

---

## 5. Écarts et corrections de composants de phases précédentes

### 5.1 `ctx.capabilities.discover` n'avait jamais été livré (écart de prérequis)

Le prompt suppose (§3 prérequis) une surface de découverte disponible. Vérification faite : 03-01
n'expose pas de surface capabilities dans le SDK ; 05-01 ne livre que l'**exposition** (`expose`)
; 05-02 l'**invocation**. La tâche 2 du présent prompt exigeant `discover()` avec état
d'autorisation, la surface a été **implémentée dans ce prompt** (provider Core + proxy SDK + IPC).
Ce n'est pas un cas BLOCKED (la condition BLOCKED du prompt vise des registres insuffisants — ils
étaient suffisants), mais un écart de prérequis comblé : **à valider par l'humain** (§7).

### 5.2 Two tests existants mis à jour (conséquences directes de 05-03)

- `test_event_bus_wiring.py` : le nouveau composant `access-request-registry` apparaît dans l'ordre
  d'arrêt (commentaire « Since 05-03 » ajouté) ;
- `test_permission_manager_integration.py` : le sweep SDK-004 balayait `dir(ctx)` en interdisant
  tout nom contenant « permission » ; `ctx.permissions` étant désormais une surface **légitime en
  lecture** livrée par ce prompt, il est exempté, et son propre sweep no-mutation a été ajouté.

### 5.3 `PermissionManager.evaluate()` ajouté (composant 05-02, ajout non breaking)

`discover()` et `is_authorized()` sont des **consultations** : les auditer comme des tentatives
d'accès polluerait l'AuditLog (arch. 12 §7). `check()` de 05-02 est conservé **tel quel** pour la
pipeline d'invocation (politique non redéfinie) ; `evaluate()` réutilise **exactement la même
logique de décision** sans l'écriture d'audit. Ajout purement additif à l'interface 05-02.

---

## 6. Risques et points d'attention

1. **Doublon de demande** : la politique retenue (rafraîchissement du `reason`, retour de la
   demande existante) est documentée dans le docstring du module ; si l'UI de 05-04 préfère un
   rejet explicite, `create()` est le seul point à changer.
2. **`is_authorized` sur une capacité inconnue mais bien formée** répond `False` (jamais
   d'exception) — cohérent avec la consultation large ; une référence **malformée** est
   `CapabilityNotFound` (testé).
3. **Flake observé** une fois sur `test_runtime_manager_subprocess` (« IPC channel was closed »
   sous charge complète) ; non lié à ce prompt, repasse vert. À surveiller hors périmètre.
4. **Quotas** : la demande d'accès n'est pas soumise aux quotas d'invocation (elle n'exécute pas de
   handler) ; une demande répétée est de toute façon idempotente (pas de duplication).
5. **Sous-déploiement réduit** (pas de vérité d'autorisation) : les surfaces de lecture restent
   fermées (`CapabilityUnavailable` / 503) plutôt que de répondre sans vérification (ARCH-004).

---

## 7. Décisions nécessitant une validation humaine

1. **Variante de notification retenue — dégradée** (choix conditionnel de la tâche 4) : le
   NotificationCenter de la phase 09 (UI-EVOL-01) n'est **pas** VALIDATED/livré à ce jour, donc la
   notification utilisateur est la publication `core.access.request.created` **+** la persistance
   de la demande dans `orbit.db`. L'état des demandes est porté par l'`AccessRequestRegistry`
   (jamais par le système de notification).
2. **Point de transition vers le NotificationCenter** : le **prompt 09-02** remplacera ce chemin
   provisoire (poussée des demandes en attente via le NotificationCenter, l'événement Core restant
   disponible) ; l'`AccessRequestRegistry` et les événements restent la source de vérité dans tous
   les cas.
3. **Écart de prérequis comblé** : implémentation de `ctx.capabilities.discover` (jamais livrée
   par 03-01/05-01) dans ce prompt — à confirmer.
4. **`PermissionManager.evaluate()`** (consultation non auditée) ajouté au composant 05-02 —
   ajout additif, `check()` inchangé.
5. **Politique de fournisseur (liste blanche d'éligibilité à la demande, 12 §5) : NON
   implémentable à ce stade** — aucun champ de manifeste ne correspond (seul
   `permissions.recommended`, une *suggestion* DEC-V11, existe) ; aucune liste d'éligibilité n'est
   définie nulle part dans le code ou la documentation. Elle restreindrait l'**éligibilité à la
   demande**, pas les droits existants. **Signalé explicitement** (conforme au point de vigilance
   §12 du prompt) : à trancher en 05-04/09 ou dans une évolution du format de manifeste.
6. **Version SDK 1.2.0** (MINOR rétrocompatible) pour l'ajout des surfaces.

---

## 8. Conclusion

Le cycle complet **découverte → demande (pending, non bloquant) → décision humaine (accord/refus
audités et notifiés) → invocation → révocation → mode dégradé propre** passe intégralement
(`make test` : 1081 passed ; lint + typage verts). Le statut proposé est **PARTIAL** au sens du
§10 du prompt : le cycle complet est vert, mais la notification utilisateur emprunte la **variante
dégradée assumée et documentée** (événement Core + persistance), le NotificationCenter de la phase
09 n'étant pas livré — transition vers le prompt 09-02 listée au §7.2.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur n'est exécuté sans
elle.**
