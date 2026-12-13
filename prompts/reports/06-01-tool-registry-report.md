# Rapport — 06-01 ToolRegistry et ToolManager

## Statut

**VALIDATED (2026-12-11)** — revue orchestrateur : vérifications rejouées
indépendamment (ruff/format/mypy verts, 85 tests ciblés verts, `make test`
complet **1191 passed**) et diffs relus sur les points sensibles (pipeline,
factory, lifecycle, audit, événements, `invoke_tool`). Décisions tranchées :
extensions additives au socle 05 **validées** ; **`ORBIT_SDK_VERSION` aligné
sur 1.3.0 par l'orchestrateur** (le loader refusait un manifeste
`sdk.min > 1.0.0` alors que le Core embarque le SDK 1.3.0 — bug réel de
production, correctif de cohérence du bump, test épinglé mis à jour) ;
calibration conservée (quotas 100/min par défaut, liste `safe_native_tools`
vide — à calibrer en 06-02 avec les outils natifs réels) ; `tool.invoked`
non publié sur le bus : **accepté** (l'AuditLog exigé par le prompt est
fait ; la publication relève du monitoring, phase 10) ; les deux
divergences doc (arch. 14 §2 signature du handler, arch. 05 §2 forme de
référence) sont consignées dans
`prompts/reports/documentation-corrections.md` §G — en attente de feu vert
du commanditaire.

Exécution particulière : ce prompt avait déjà été **partiellement implémenté par
une exécution interrompue** (limite d'usage du modèle, non technique). Le travail
partiel présent dans l'arbre a été **audité ligne à ligne** contre le prompt et
les docs, corrigé où nécessaire, puis complété (câblage factory/bootstrap, API
de recommandations, événements, tests, rapport). Détail au §« Sort réservé au
travail partiel ».

## Résumé

- **ToolRegistry** (`orbit.core.tools.registry`) : inventaire persistant des
  champs spécifiques des outils (risk, audit forcé, timeout par défaut), table
  `tool_registry` (migration v6, `capability_ref` en clé primaire, index
  provider), réconciliée à vide à chaque démarrage du Core (rien n'est actif
  avant les fournisseurs). Il **n'autorise jamais** (CORE-003 : storage seul).
- **ToolManager** (`orbit.core.tools.manager`) : le moteur d'accès —
  enregistrement pour le compte du fournisseur **vérifié** (PERM-004),
  découverte large avec l'état d'autorisation de l'appelant (ARCH-004),
  invocation **déléguée** au `CapabilityInvocationPipeline` de 05-02 (CORE-006
  identique aux capacités, jamais réimplémentée), suggestions
  `recommends.tools` (jamais de droit), réconciliation MANIFEST-001 côté
  outils. Il implémente le protocole SDK `ToolsProvider` et est remis à chaque
  activation par la `SdkContextFactory`.
- **Un outil = une capacité `kind: tool`** : la vérité déclarative et la
  disponibilité restent dans le `CapabilityRegistry` (une seule vérité pour un
  cycle de vie) ; l'enregistrement traverse `expose_capability` (tampon
  PERM-004, retrait LC-006 via le `registration_recorder` → ledger, undo à la
  compensation), la réconciliation générique voit donc les outils comme les
  autres capacités — mécanisme identique, voulu.
- **Chaîne d'invocation** (14 §7) : check (PermissionManager, no-cache) →
  vivacité (CapabilityRegistry : retiré → `CapabilityNotFound`, paused →
  `CapabilityUnavailable`) → quotas (un seul compteur par (consommateur,
  capacité), **partagé** avec `ctx.capabilities`) → validation du schéma
  **avant** le handler (TOOL-001 → `ValidationFailed`) → timeout (défaut de
  l'outil ou borne de l'appel) → exécution → audit (`TOOL_INVOKED` avec durée
  et tailles pour tout outil `audited`, refus inclus, `dangerous` forcé).
- **Erreurs canoniques** (14 §8) : `CapabilityNotFound`,
  `PermissionDenied`, `ValidationFailed`, `OperationTimeout`, `ToolError`
  (message contenu, type seul), `QuotaExceeded` ; plus `CapabilityUnavailable`
  (pause / non câblé). L'ordre check-avant-vivacité est celui du pipeline
  (règle délibérée arch. 11 §5/§6 : l'autorisation ne fuite jamais la vivacité).
- **SDK 1.3.0** : `ctx.tools` (`register`/`discover`/`invoke`/`is_authorized`,
  variantes async), `ToolDefinition` (schéma obligatoire, `risk` ∈ safe/
  effectful/dangerous, `audited` forcé si dangerous, `provider` interdit),
  `ToolDescription`, `ToolResult`, `ToolsProvider`, erreurs `ValidationFailed`
  et `ToolError`. Bump 1.3.0 vérifié (`version.py`, `pyproject.toml`),
  CHANGELOG relu et **complété** (voir §Fichiers).
- **API d'administration** : `GET /api/core/tools/recommendations` (filtre
  `plugin_id`) projette les `recommends.tools` de chaque manifeste avec l'état
  d'enregistrement et l'état d'autorisation — sans créer de grant ; le marqueur
  `risk` promis par le code 05-04 (« phase 06 fills it ») est rempli pour les
  capacités `kind: tool` depuis le ToolRegistry. Événements `core.tool.
  recommended` (à l'activation d'un fournisseur qui recommande) et
  `core.tool.reconciliation` (écart déclaré/enregistré) déclarés dans le
  catalogue du bus — **le travail partiel les publiait sans les déclarer** :
  la publication échouait silencieusement (corrigé).

## Fichiers créés / modifiés

### Créés — Core

- `core/src/orbit/core/tools/__init__.py` — paquet explicite (convention du
  dépôt ; le partiel n'avait pas de `__init__.py`, l'import ne tenait qu'au
  namespace package).
- `core/src/orbit/core/tools/models.py` — *(partiel, audité et gardé)*
  `ToolMetadata`, `ToolRecord`, `ToolRisk`, `ToolRegistryError`.
- `core/src/orbit/core/tools/registry.py` — *(partiel, corrigé)* ToolRegistry :
  détection de doublon simplifiée (l'ancienne branche `except IntegrityError`
  était du code mort, `_execute` enveloppant déjà toute erreur sqlite) ;
  variable désempaquetée inutilisée renommée (RUF059).
- `core/src/orbit/core/tools/manager.py` — *(partiel, corrigé, étendu)*
  ToolManager : voir §« Sort réservé au travail partiel » ; ajout
  `risk_of(ref)` pour la projection admin.

### Créés — tests

- `tests/unit/test_tool_registry.py` — **11 tests** (enregistrement/doublon/
  retrait, TOOL-001 au stockage, référence non-tool refusée, réconciliation à
  vide au démarrage, alias du record).
- `tests/unit/test_sdk_tools.py` — **25 tests** (contrat du proxy : fenêtre
  Initialize, PERM-004, TOOL-001, TOOL-002 côté SDK, double enregistrement,
  réversibilité + compensation si le recorder refuse, provider absent →
  `CapabilityUnavailable`, contexte détruit, discover/invoke/is_authorized
  avec un fake, `ToolResult`).
- `tests/unit/test_admin_api_tools.py` — **6 tests** (projection des
  recommandations, filtre, 503 `CAPABILITY_UNAVAILABLE` si non câblé, 401 sans
  token loopback, remplissage du `risk` dans `/permissions/capabilities`).
- `tests/integration/test_tool_invocation.py` — **17 tests** (pile réelle :
  §8 tests 1, 2, 3, 5, 6, 7 + ordre des erreurs + wrapper `ToolResult`).
- `tests/integration/test_tool_lifecycle.py` — **8 tests** (factory réelle +
  LifecycleManager + bus : §8 tests 4 et 8, pause TOOL-006, annonce
  `core.tool.recommended`, projection admin).
- `prompts/reports/06-01-tool-registry-report.md` — ce rapport.

### Modifiés — Core (câblage manquant du partiel)

- `core/src/orbit/core/sdkhost/factory.py` — **câblage manquant n°1** :
  paramètres `tool_manager` et `quota_enforcer` ; le ToolManager est remis
  comme provider `tools` de chaque activation (`set_capabilities_provider`
  à la construction, `set_host_loop` à chaque assemblage) ; **un seul
  `QuotaEnforcer`** partagé pipeline capacités + pipeline outils ; nouvelles
  méthodes `reconcile_tools()` et `announce_tool_recommendations()`.
- `core/src/orbit/core/plugins/lifecycle/manager.py` — **2 appels × 2 chemins**
  (in-process et subprocess), additifs, sur le précédent exact de
  `reconcile_ui` : `reconcile_tools` après la réconciliation MANIFEST-001
  générique, `announce_tool_recommendations` après `plugin.<id>.started`.
- `core/src/orbit/core/app.py` — **câblage manquant n°2** : construction et
  enregistrement de `ToolRegistry` (dépend `storage`) puis `ToolManager`
  (dépend `tool-registry`, `capability-registry`, `permission-manager`,
  `audit-log`), juste après la couche de vérité 05 et avant le PluginRegistry ;
  injection dans la factory (`tool_manager`, quota partagé) et dans
  `CoreAdminApi` ; propriétés `tool_registry`/`tool_manager`.
- `core/src/orbit/core/api/models.py` — `ToolRecommendationModel`,
  `ToolRecommendationGroupModel`, `ToolRecommendationsResponse` ; docstring du
  `risk` de `AdminCapabilityModel` mise à jour (rempli depuis 06-01).
- `core/src/orbit/core/api/service.py` — dépendance `tool_manager` (optionnelle
  → 503 `CAPABILITY_UNAVAILABLE`, cohérent avec les autres endpoints) ;
  `list_tool_recommendations()` ; remplissage du `risk` dans
  `list_admin_capabilities()`.
- `core/src/orbit/core/api/routes.py` — `GET /api/core/tools/recommendations`
  (auth loopback `Authorized`, format d'erreur commun inchangé).
- `core/src/orbit/core/events/model.py` — payloads `ToolRecommendedData` /
  `ToolReconciliationData` + déclaration de `core.tool.recommended` et
  `core.tool.reconciliation` dans le catalogue (**sans quoi les publications
  du partiel étaient avalées en `UnknownEventTypeError` loggé**).

### Modifiés — Core (extensions additives au socle 05, justifiées)

- `core/src/orbit/core/sdkhost/invocation.py` — *(partiel, vérifié et gardé)*
  trois paramètres optionnels au pipeline : `timeout` (borne par invocation),
  `invocation_id` (corrélation partagée avec l'entrée d'audit outil),
  `handler_error` (`ToolError` pour les outils, défaut `SdkError` inchangé pour
  les capacités) ; `ValueError` brute → `ValidationFailed` canonique.
- `core/src/orbit/core/sdkhost/capabilities.py` — *(partiel, vérifié et gardé)*
  `QuotaEnforcer` injectable : un seul compteur par (consommateur, référence)
  entre `ctx.capabilities` et `ctx.tools` (exigence explicite §12 du prompt).

### Modifiés — SDK

- `sdk/src/orbit/sdk/tools.py` — *(partiel, audité et gardé en l'état)* :
  `ToolAccess`, `ToolDefinition`, `ToolDescription`, `ToolResult`,
  `ToolHandler`, `TOOLS_VERSION` (519 lignes, docstrings vérifiées contre
  arch. 07 §3.5 / arch. 14).
- `sdk/src/orbit/sdk/errors.py` — *(partiel, gardé)* `ValidationFailed`,
  `ToolError` (docstrings conformes arch. 14 §8 / arch. 17 §4).
- `sdk/src/orbit/sdk/_host.py`, `context.py`, `__init__.py`, `version.py`,
  `sdk/pyproject.toml` — *(partiel, gardé)* protocole `ToolsProvider`, champ
  `tools` de `SdkProviders`, propriété `ctx.tools`, exports, version 1.3.0.
- `sdk/CHANGELOG.md` — *(partiel, relu et **complété**)* : chaque affirmation
  de l'entrée 1.3.0 a été vérifiée vraie (y compris « le pipeline lève
  désormais `ValidationFailed` au lieu d'un `ValueError` interne », confirmé par
  `git diff`) ; **ajout** des deux faits que l'entrée taisait : les trois
  paramètres optionnels du pipeline et le compteur de quota partagé.

### Modifiés — tests existants

- `tests/unit/test_sdk_context.py` — **échec connu corrigé** : `"tools"`
  retiré des surfaces absentes (le paramétrage datait d'avant la surface),
  `"tools"` ajouté à la liste des services exposés (commentaire SDK 1.3),
  cohérence des listes voisines vérifiée.
- `tests/integration/test_event_bus_wiring.py` — test d'ordre d'arrêt de 01-02
  (mis à jour par chaque phase, cf. commentaires « Since 05-02/05-03 ») :
  `tool-manager`/`tool-registry` insérés à leur place (arrêt juste après
  `plugin-registry`, avant `capability-availability`), commentaire « Since
  06-01 » ajouté.

### Non modifiés (conforme aux contraintes)

- `documentation/**` — intouché (`git status documentation/` vide).
- `prompts/README.md` et fichiers de prompts — non touchés par cette étape
  (les modifications visibles proviennent des validations antérieures ;
  la ligne 06-01 reste « À faire », l'orchestrateur la mettra à jour).
- PermissionManager 05-02, AuthorizationRegistry/AuditLog/CapabilityRegistry
  05-01 : **consommation uniquement** — voir §Extensions additives pour les
  trois retouches vérifiées.
- UI : aucun fichier `ui/` touché (06-03 s'en charge).

## Sort réservé au travail partiel

Garde-fort (audit complet, chaque module relu contre le prompt et les docs) :

- **Gardé tel quel** : `sdk/tools.py` (contrat conforme, docstrings exactes),
  `sdk/errors.py`, `_host.py`, `context.py`, `__init__.py`, `version.py`,
  `tools/models.py`, la migration v6, l'entrée CHANGELOG (vérifiée), le
  squelette de `registry.py`/`manager.py` (frontières de conception
  correctes : CapabilityRegistry = vérité déclarative + disponibilité,
  ToolRegistry = métadonnées spécifiques).
- **Bugs réels corrigés dans `manager.py`** :
  1. **`result=result`** : l'appel d'audit du succès passait la valeur résultat
     au paramètre positionnel `result` (le libellé d'issue) — `TypeError`
     runtime sur **chaque** invocation réussie d'un outil audité. Trouvé par
     `uv run mypy` (« gets multiple values for keyword argument ») ;
     corrigé en `result_value=result`.
  2. **Ordre check/vivacité inversé** : le manager refusait en
     `CapabilityNotFound` **avant** le check d'autorisation (lookup du registre
     d'outils en pré-check bloquant). La règle délibérée du pipeline
     (invocation.py : « a missing or revoked grant is PermissionDenied even if
     the provider is also stopped ») veut l'inverse, et le prompt exige « la
     même chaîne d'autorisation que toute capacité » ; un consommateur sans
     grant ne doit pas pouvoir sonder la vivacité. Corrigé : lookup **douced**
     (métadonnées pour timeout/audit seulement), le pipeline reste l'unique
     autorité de vivacité. Tests `test_a_withdrawn_tool_without_grant_...` et
     `test_a_withdrawn_tool_with_a_grant_...` verrouillent les deux issues.
  3. **Événements non déclarés** : `core.tool.recommended` /
     `core.tool.reconciliation` publiés sans déclaration dans le catalogue →
     `UnknownEventTypeError` capturé-loggé, publication muette. Déclarés.
  4. `ToolRisk(definition.risk)` : un `ValueError` brut pouvait franchir la
     frontière SDK (GLOB-003) → converti en `CapabilityExposeError` (défense
     en profondeur, le SDK valide déjà).
  5. Typage : `class ToolManager(Service, ToolsProvider)` (le protocole hôte
     est une classe abstraite, pas un `typing.Protocol` — même pattern que
     `SdkCapabilitiesProvider(CapabilitiesProvider)`).
- **Complété (manquant)** : câblage factory + bootstrap + hooks lifecycle,
  API de recommandations + remplissage `risk`, `tools/__init__.py`, la totalité
  des tests exigés (aucun `test_tool*` n'existait), ce rapport.

Aucune réécriture en bloc : les corrections sont ciblées et chacune est
démontrée par un test.

## Extensions additives au socle 05 (05-01/05-02) — justification

Le prompt autorise une modification d'un composant d'une phase précédente « si
une tâche l'exige », à condition de l'expliquer :

1. **Pipeline (`invocation.py`)** — `timeout`, `invocation_id`,
   `handler_error` en paramètres **optionnels** (défauts : comportement 05-02
   strictement identique). Pourquoi : le prompt exige de **réutiliser** le
   pipeline plutôt que de le réimplémenter, mais l'arch. 14 §7/§8 exige un
   timeout **par outil** (`timeout_default` + borne d'appel) et une erreur
   distincte du fournisseur (`ToolError` vs `SdkError`), plus le partage de
   l'`invocation_id` avec l'entrée d'audit. Sans ces trois paramètres, il
   fallait dupliquer la chaîne — exactement ce que le prompt interdit.
   Conséquences/compatibilité : aucun appelant 05-02 ne change (tous les tests
   05-02 restent verts, `make test` complet vert) ; l'IPC subprocess passe les
   mêmes défauts.
2. **`ValueError` → `ValidationFailed`** — le pipeline 05-02 levait une
   `ValueError` interne pour un payload non conforme au schéma, violation de
   GLOB-003 (jamais d'exception brute au plugin). L'arch. 14 §8 fait de
   `ValidationFailed` l'erreur canonique. Testée pour les deux surfaces.
3. **`QuotaEnforcer` injectable (`capabilities.py`)** — §12 du prompt :
   « s'assurer qu'ils ne comptent pas double avec ceux de 05-02 : un seul
   compteur par (consommateur, capacité `tool:...`) ». L'enforcer était construit
   en interne par le provider ; il est désormais injectable et le bootstrap en
   passe **un seul** aux deux pipelines. Test prouvé
   (`test_the_quota_counter_is_shared_with_ctx_capabilities`) : 3 appels mêlés
   `ctx.capabilities`/`ctx.tools` sur la même référence, le 4ᵉ refuse.
4. **Hooks lifecycle (`reconcile_tools` / `announce_tool_recommendations`) sur
   le précédent `reconcile_ui`** — la réconciliation MANIFEST-001 côté outils
   (écart signalé) et l'annonce des recommandations exigent le manifeste, qui
   n'existe qu'au bout de la séquence d'activation du LifecycleManager ; le
   précédent établi (factory + appel du lifecycle) est exactement celui de
   l'UI en 03-02/04-07. Deux appels additifs par chemin d'activation, gardés
   si la factory n'a pas de ToolManager.

## Mapping critères d'acceptation (AC1–AC7)

| AC | Statut | Preuve |
|---|---|---|
| AC1. Enregistrement pendant Initialize ; apparaît dans `discover()` avec le statut d'autorisation | **PASS** | Lifecycle : activation réelle via factory, ref `tool:tool-provider:list-repos@1` enregistré pendant `on_initialize` (`test_stop_withdraws_the_tools_before_on_stop`). Invocation : `test_discovery_lists_every_tool_with_the_caller_state` — `not_authorized` pour un consommateur, `authorized` pour un granté, filtrage par motif. SDK : 25 tests de contrat du proxy. |
| AC2. Sans activation → `PermissionDenied` audité ; activée → chaîne complète check→validation→timeout→exécution→audit | **PASS** | `test_unactivated_invocation_is_denied_before_the_handler` (handler jamais appelé, entrées ACCESS_DENIED + TOOL_INVOKED « denied ») ; `test_authorized_invocation_passes_and_is_audited` (durée, tailles args/résultat, invocation_id) ; `test_revocation_is_effective_at_the_next_invocation` (PERM-005, `is_authorized` suit). |
| AC3. Schéma invalide rejeté avant le handler | **PASS** | `test_invalid_args_are_rejected_before_the_handler_tool_001` : compteur d'appels vide après deux tentatives invalides (type faux, champ manquant), `ValidationFailed`, entrées « validation_failed ». Enregistrement sans schéma refusé (SDK + Core, TOOL-001 fermé au stockage : `test_a_tool_without_input_schema_is_refused_tool_001`). |
| AC4. Stop retire avant `on_stop` ; appelants voient `CapabilityNotFound` | **PASS** | `test_stop_withdraws_the_tools_before_on_stop` : le plugin **prouve l'ordre depuis son propre hook `on_stop`** (probe → `CapabilityNotFound` enregistré dans le log du hook), puis appelants extérieurs → `CapabilityNotFound`, registres vides, discovery vide. `test_the_tool_reappears_after_reactivation_with_its_grant` : réapparition + grant conservé (arch. 12 §6). |
| AC5. Outil de A activé pour B via la même chaîne | **PASS** | `test_plugin_b_consumes_the_tool_of_plugin_a` et `test_revoking_consumer_b_leaves_the_other_consumers_untouched` (révocation de B, C inchangé). |
| AC6. `recommends.tools` exposé comme suggestion sans créer de droit | **PASS** | `test_recommends_tools_are_announced_and_create_no_grant` (événement `core.tool.recommended`, aucune grant, `is_tool_authorized` faux) ; projection admin (`test_the_admin_projection_of_the_recommendations`, `test_admin_api_tools`) : `registered`, `risk`, `authorization_state` — jamais d'écriture dans l'AuthorizationRegistry. |
| AC7. `dangerous` systématiquement audité, sans opt-out | **PASS** | `test_a_dangerous_tool_cannot_opt_out_of_the_audit_tool_002` : déclaration `audited: false` + `risk: dangerous` → valeur **forcée** dans le registre Core (le SDK force déjà dans le dataclass, le Core re-force : défense en profondeur) et invocation journalisée avec `risk: dangerous`. |

## Mapping tests exigés (§8)

| # | Scénario | Tests |
|---|---|---|
| 1 | Invocation autorisée/refusée, audit, révocation immédiate | `test_authorized_invocation_passes_and_is_audited`, `test_unactivated_invocation_is_denied_before_the_handler`, `test_revocation_is_effective_at_the_next_invocation` |
| 2 | Schéma invalide → `ValidationFailed`, handler jamais appelé | `test_invalid_args_are_rejected_before_the_handler_tool_001` (compteur d'appels) |
| 3 | Timeout → `OperationTimeout`, handler annulé, audit d'échec | `test_a_slow_handler_times_out_and_the_failure_is_audited` (handler async **annulé prouvé**, entrée « timeout »), `test_the_caller_bound_overrides_the_declared_default`, `test_a_raising_handler_is_contained_as_tool_error` |
| 4 | Retrait avant `on_stop` → `CapabilityNotFound` ; réapparition | 3 tests du fichier lifecycle (preuve depuis le hook, appelants, réactivation + grant conservé) |
| 5 | Partage inter-plugins A→B ; révocation de B isolée | 2 tests du fichier invocation |
| 6 | `dangerous` forcément audité ; refus journalisés | `test_a_dangerous_tool_cannot_opt_out_of_the_audit_tool_002`, `test_a_non_audited_tool_journals_no_tool_entry` (négatif : pas d'entrée outil, la décision reste auditée ACCESS_GRANTED) |
| 7 | Quotas → `QuotaExceeded`, isolation des consommateurs | `test_quota_overrun_is_isolated_per_consumer`, `test_the_quota_counter_is_shared_with_ctx_capabilities` (pas de double comptage capacités/outils) |
| 8 | MANIFEST-001 : déclaré non enregistré → échec+compensation ; enregistré non déclaré → écart signalé | `test_a_declared_tool_never_registered_fails_the_activation`, `test_a_declared_tool_registered_under_another_name_is_compensated` (état `Failed`, registres vides) ; `test_a_registered_but_undeclared_tool_is_signalled` (activation maintenue + événement `core.tool.reconciliation` + warning) |

Plus : pause → `CapabilityUnavailable` inventorié (`test_a_paused_provider_...`,
TOOL-006), surface SDK (provider non câblé → `CapabilityUnavailable`, fenêtre
Initialize, erreurs canoniques), API admin (6 tests), registre (11).

## Commandes exécutées + résultats exacts

Qualité (après la dernière modification du code) :

- `uv run ruff check core/src sdk/src tests` → **All checks passed!**
- `uv run ruff format --check core/src sdk/src tests` → **224 files already
  formatted**
- `uv run mypy` → **Success: no issues found in 128 source files**

Suites ciblées 06-01 + fichiers corrigés :

- `uv run pytest tests/unit/test_tool_registry.py tests/unit/test_sdk_tools.py
  tests/unit/test_admin_api_tools.py tests/unit/test_sdk_context.py
  tests/integration/test_tool_invocation.py
  tests/integration/test_tool_lifecycle.py
  tests/integration/test_event_bus_wiring.py -q`
  → **85 passed** (11 + 25 + 6 + 14 + 17 + 8 + 4).

Régression ciblée (registres, SDK, pipeline, lifecycle, permissions, admin
API, storage, events) : **217 passed**.

Intégration complète `uv run pytest tests/integration` : **179 passed**, 2
échecs sous charge — `test_event_bus_wiring` (ordre d'arrêt, corrigé puis
**4 passed**) et `test_runtime_manager_subprocess` (**flaky connu** rlimit/
process group : **11 passed** isolément, sans lien 06-01, non modifié).

Suite complète :

- `make test` (ruff check + ruff format --check + mypy + pytest avec E2E)
  → **1191 passed, 3 warnings in 322.08s (0:05:22)**.
  Le `make test` a été lancé **avant** les deux derniers renforcements
  d'assertions d'audit (entrées « denied »/« quota_exceeded » — volonté de
  couvrir les issues refus/quota du §8 test 6) ; ces renforcements ne
  touchent que des fichiers de test, revalidés après coup :
  `tests/integration/test_tool_invocation.py` → **17 passed**, et les trois
  portes qualité re-passées vertes ci-dessus.

## Architecture retenue — décisions

1. **Un outil = une capacité `kind: tool`** (modèle à trois registres, DEC-V13)
   : le `CapabilityRegistry` garde le contrat déclaré et la disponibilité
   (available/paused/stopping via le `CapabilityAvailabilityWatcher` existant),
   le `ToolRegistry` n'ajoute que les champs spécifiques de l'arch. 14 §2.
   Conséquences voulues : retrait au stop, compensation, pause, réconciliation
   et grants suivent le mécanisme générique 05 — zéro duplication du cycle de
   vie, TOOL-006 gratuit.
2. **Le ToolManager est aussi le provider SDK** (`Service, ToolsProvider`) —
   pas de couche passe-plat supplémentaire : le pattern `SdkCapabilitiesProvider`
   est un provider parce que la 05 séparait exposition et couches de vérité ;
   ici la séparation existe déjà (registres ↔ pipeline) et le manager est
   l'unique point d'accès.
3. **Ordre des erreurs = celui du pipeline** (check avant vivacité) — cf.
   §« Sort réservé au travail partiel » point 2.
4. **Quotas partagés** par injection d'un `QuotaEnforcer` unique du bootstrap
   vers les deux pipelines (valeur par défaut documentée 100/min, arch. 12
   §8) — implémentés en **configuration**, pas en constantes locales.
5. **`PermissionOptions.safe_native_tools`** (hameçon posé en 05-02 « calibré à
   06-01 ») : laissé **vide** — le journal des décisions (§3) renvoie la
   calibration à l'usage réel, et le prompt exige de la configuration, pas d'un
   arbitrage local. Aucun outil natif n'existe avant 06-02 : la liste serait
   de toute façon sans effet.
6. **Suggestions ≠ droits** : l'API de recommandations est une pure projection
   (lecture des manifestes + `describe_recommendations` + consultation
   `evaluate`) ; elle n'écrit jamais dans l'AuthorizationRegistry ; l'événement
   `core.tool.recommended` est publié à l'activation (après `plugin.started`),
   pas en fin d'Initialize, pour ne pas suggérer des outils d'un fournisseur
   dont le `on_start` échouerait.
7. **Écart enregistré non déclaré** : signalé (warning + événement) sans bloquer
   — la règle générique MANIFEST-001 bloque déjà le sens déclaré→enregistré ;
   l'autre sens est une divergence d'inventaire à exposer (l'UI de 06-03 et la
   supervision peuvent le consommer), pas une raison de couper un fournisseur
   fonctionnel.
8. **Subprocess** : l'exposition d'outils par un plugin subprocess est refusée
   (`CapabilityUnavailable`), exactement comme `ctx.capabilities.expose` en v1
   (pas de contrepartie IPC au registre de handlers) ; les chemins lifecycle
   subprocess appellent pourtant les mêmes hooks factory (réconciliation/annonce
   opèrent sur le manifeste du Core).

## Écarts / limites

- **Règles encore PROPOSED** dans la doc (arch. 14 §9 : TOOL-001/002/005/006)
  — normal, la mise à jour des statuts appartient au commanditaire.
- **`core/src/orbit/core/version.py` garde `ORBIT_SDK_VERSION = "1.0.0"`**
  (incohérence **préexistante** avec le SDK 1.3.0) : non corrigée conformément
  à la consigne. Conséquences concrètes : le contrôle de compatibilité du
  loader refuse un manifeste `sdk.min > 1.0.0` alors que le SDK livré est
  1.3.0 ; `/api/core/system` affiche 1.0.0. **Décision demandée** (voir §
  suivant).
- **`tool.invoked` non publié sur le bus** : le type est déclaré au catalogue
  depuis 01-03 (payload `{tool_id, caller}`), mais le prompt §5 tâche 6 exige
  l'**AuditLog** append-only (fait) — la publication bus de chaque invocation
  relèverait du monitoring (phase 10) ; choix conscient de ne pas l'émettre
  ici.
- **Corrections de documentation proposées (non appliquées, doc intouchable)** :
  1. arch. 14 §2 montre `ToolHandler.__call__(args, call: ToolCallContext)` à
     deux arguments ; v1 implémente le handler à **un** argument (même forme que
     les capability handlers de 05-01) et `ToolCallContext` n'existe pas.
  2. arch. 05 §2 (exemple `recommends.tools: - tool:core.http-request`) :
     cette forme 2 segments passe la validation de manifeste (regex permissive)
     mais **ne se parse pas** avec la grammaire canonique `<kind>:<provider>:
     <name>@<major>` utilisée par le runtime — `describe_recommendations` la
     dégrade proprement (ligne `registered: false`, nom brut) mais ne peut pas
     la rapprocher d'un outil. Les tests 06-01 utilisent la forme canonique
     (`tool:core:http-request@1`). L'exemple doc gagnerait à être aligné.
- **Timeout d'un handler sync** : le thread continue après l'abandon (limite
  documentée du mode in-process, arch. 09 §2.2) ; le handler async est
  annulé (prouvé par test).
- **Le marqueur `risk` de `/permissions/capabilities`** n'est rempli que pour
  les capacités `tool` enregistrées via `ctx.tools` (le `kind: tool` exposé
  directement par `ctx.capabilities.expose` n'a pas de métadonnées outil →
  `risk: null`, défauts conservés en discovery).

## Risques

- **Partiel corrigé, pas réécrit** : le manager et le registry gardent la
  structure du partiel ; les bugs trouvés (audit du succès, ordre des erreurs,
  événements muets) sont tous couverts par des tests verrouillants — un
  regressé serait rouge immédiatement.
- **Deux retouches au LifecycleManager** (phase 02-04, « consommation » en
  principe) : additives, sur le précédent `reconcile_ui`, sans changement de
  signature ni de comportement existant (l'appel est gardé `if factory is not
  None`) ; `make test` complet vert. À valider comme les autres extensions.
- **Vivacité via le watcher** : Pause → `CapabilityUnavailable` suppose le
  `CapabilityAvailabilityWatcher` démarré (câblé au bootstrap comme en 05-01 ;
  le test l'assemble explicitement).
- **Charge des tests** : le flaky subprocess (rlimit/process group) est
  resté sans modification ; il a échoué une fois sous la charge de la suite
  intégrale puis repassé isolément — surveillance recommandée comme en
  04-11.
- **Périmètre strict** : aucun handler natif (06-02), aucune UI (06-03) ; le
  fournisseur virtuel `core` n'est que préparé (références `tool:core:...`
  acceptées par la grammaire et la projection de recommandations).

## Décisions demandées à l'orchestrateur

1. **Statut 06-01** : proposer VALIDATED au commanditaire.
2. **`ORBIT_SDK_VERSION` côté Core** (1.0.0 vs SDK réel 1.3.0) : aligner ou
   assumer ? Non corrigé ici (consigne) mais l'écart a des effets fonctionnels
   (refus de `sdk.min > 1.0.0`, `/api/core/system` trompeur).
3. **Calibration (valeurs, pas mécanisme)** : quotas par défaut (100/min,
   arch. 12 §8) et liste d'outils natifs « sûrs » (vide ; 12 §3 suggère
   horloge/JSON mais aucun outil natif n'existe avant 06-02) — à trancher,
   idéalement avec 06-02.
4. **Extensions additives au socle 05** : valider les trois retouches
   (paramètres optionnels du pipeline + `ValidationFailed` canonique ;
   `QuotaEnforcer` injectable/partagé ; hooks lifecycle `reconcile_tools`/
   `announce_tool_recommendations` sur le précédent `reconcile_ui`).
5. **Corrections doc proposées** (arch. 14 §2 signature du handler ;
   arch. 05 §2 forme de référence de l'exemple `recommends.tools`) : à
   instruire via le processus de correction, sans modification de ce côté.

## Confirmation contraintes

- Aucune modification dans `documentation/` (vérifié par `git status`).
- Aucun commit, push, stash, checkout ou reset effectué.
- `prompts/README.md` et les fichiers de prompts non modifiés par cette étape
  (seul `prompts/reports/06-01-tool-registry-report.md` a été créé).
- PermissionManager 05-02 et registres 05-01 : consommation uniquement (les
  trois extensions additives ci-dessus sont documentées, testées et
  rétrocompatibles).
- Aucun composant UI de la phase 04 touché ; aucun outil natif introduit.
- L'arbre contient par ailleurs ~76 fichiers non suivis/modifiés des phases
  04-09..05-04 : préservés, non nettoyés.
