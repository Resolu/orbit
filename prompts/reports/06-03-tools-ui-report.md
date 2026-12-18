# Rapport — 06-03 UI des outils

## Statut

**VALIDATED (2026-12-11)** — revue orchestrateur : vérifications rejouées
indépendamment (ruff/format/mypy verts, 69 tests backend ciblés verts,
Vitest **315/315**, E2E **8/8**, `make test` complet **1288 passed** —
l'unique échec de l'exécution de l'agent était le flaky subprocess connu,
passé dans la revue). Décisions tranchées : les **cinq retouches
correctives validées** après relecture des diffs (whitelist WS — bug réel,
le « live » de 05-04 était inopérant ; `Content-Type` dans `send()` —
stamp conditionnel propre ; pass-through `dangerousConfirmed` — la garde
serveur reste l'autorité ; lien plugin→outil 04-06 ; deux correctifs du
partiel) ; **Consumer Access List locale validée** comme repli UI-EVOL-04
conforme au prompt §5.3 — composant partagé `components/shared/`, à
réutiliser tel quel par 07/08 (SHARED-002) ; **CUI-602 validé** dans son
interprétation honnête (marquage UI depuis l'événement + réconciliation
GET, jamais un fantôme actif) — divergence doc consignée
`documentation-corrections.md` §G5 ; **palette « Écosystème » (CUI-307)
différée** en passe transverse (outils + capacités) à la prochaine étape
UI concernée ; garde serveur `dangerous` (422 typé + audit
`grant.refused`, UI contournée) validée telle quelle.

Exécution particulière : comme pour 06-01, ce prompt avait déjà été
**partiellement implémenté par une exécution interrompue**. Le travail
partiel présent dans l'arbre (modèles + service + routes du catalogue
outils, garde dangerous, `dangerous_confirmed` sur les requêtes de
grant) a été **audité ligne à ligne** contre le prompt et les docs,
corrigé où nécessaire (deux bugs réels trouvés, voir §Correctifs), puis
complété (tests backend 06-03, toute l'UI, les E2E). Le reste de l'arbre
(phases 04-09..04-11, 05-04, 06-01, 06-02) est intact.

## Résumé

- **Page `/tools`** (`ui/src/components/tools/`) : deux onglets (CUI-306 —
  deux sous-vues → Tabs sous le header, onglet actif deep-linkable
  `?tab=` restauré au retour, UX-004/CUI-314) :
  - **Catalogue** : table des outils (ref mono copiable CUI-107 via
    `DsRefDisplay`, fournisseur avec badge `core` distinct DEC-P12 sinon
    lien vers le détail plugin, version, **risque** rendu par Badge de la
    triade feedback + tooltip descriptif + icône `triangle-alert`
    uniquement pour `dangerous` (CUI-601, jamais la couleur seule),
    **état** Status Indicator + tooltip). Filtres fournisseur/risque/état
    + recherche (COMP-SEARCH-001). Un outil retiré rend `withdrawn`
    (offline + « Provider stopped ») puis disparaît après réconciliation
    (CUI-602, détails au §Décisions). Colonne secondaire masquée en
    compact (TABLE-*/LAYOUT-BP-002).
  - **Accès par plugin** : vue inversée par consommateur — outils activés
    (grants actives de kind `tool`) + recommandés non activés
    (`recommends.tools` via l'API 06-01, CUI-506 — jamais un droit),
    activation = grant en un écran (CUI-803/506), retrait = révocation
    (CUI-802), lien croisé vers le détail plugin (CUI-106). Même fond de
    vérité que `/permissions` (AuthorizationRegistry), vue groupée
    différente — aucune duplication d'état.
- **Détail d'outil** (side panel, CUI-312 deep-linkable
  `/tools/{provider}/{name}`) : état/risque/`audited`/timeout/version,
  description en **texte pur échappé** (CUI-1705/TYPO-007 — interpolation
  Vue, jamais de HTML), schéma d'entrée/sortie en Code Block replié
  (CAP-002/CUI-904), fournisseur (lien plugin ou badge `core`), section
  « Accès par consommateur » (CUI-603) rendue par la **Consumer Access
  List** partagée, lien vers l'historique d'audit en lecture seule
  (CUI-805 — navigation vers `/permissions?tab=audit`, aucune donnée
  recopiée).
- **Confirmations** : accorder un `safe`/`effectful` = confirmation avec
  conséquences en langage domaine (CUI-803) ; accorder un `dangerous` =
  **confirmation renforcée** CONFIRM-002 (saisie de la référence exacte +
  rappel explicite « Tool is marked dangerous — invocations are always
  audited ») — la confirmation simple n'existe pas dans ce cas (bouton
  désactivé, preuve E2E) ; révoquer = confirmation simple nommant
  consommateur + référence canonique + « Takes effect immediately — next
  invocation will be denied » (CUI-802/PERM-005).
- **Garde serveur `dangerous` (§12, CUI-604/1701)** : dans
  `CoreAdminApi` (jamais dans le ToolManager, 06-01 consommé tel quel) :
  `_enforce_dangerous_confirmation` — la création (modal spontanée) et la
  décision de demande d'accès d'une grant sur un outil `risk:
  dangerous` exigent `dangerous_confirmed=true`, sinon **422 typé**
  (`details.dangerous_confirmation_required=true`) + entrée
  `grant.refused` dans l'audit append-only. L'UI contournée (appel HTTP
  direct sans le flag) est refusée et journalisée — prouvé par E2E.
- **Temps réel (04-04 consommé)** : nouveau service
  `tools-events.ts` (même seam que `permission-events.ts`) sur le WS
  unique : `plugin.*.capability.withdrawn`/`registered`, cycle de vie
  fournisseur, `core.grant.changed`, `core.access.request.*`,
  `core.tool.recommended` → marquage withdrawn + réconciliation GET
  coalescée (DEC-T13, jamais de replay).
- **Tests** : 18 nouveaux tests backend (catalogue/détail/garde), 12
  nouveaux tests Vitest (page), 8 tests E2E réels (harnais
  `SliceEnvironment` : Core sous-processus + Vite + Chromium) dont
  révocation à effet réel vérifiée Core-side, refus serveur typé audité,
  withdrawn jamais fantôme actif, et liens croisés
  plugin ↔ outil ↔ audit.

## Sort réservé au travail partiel (audit)

Le code partiel (`models.py` outils, `service.py` outils, `routes.py`
outils, `dangerous_confirmed` sur `GrantCreateRequest`/
`GrantDecisionRequest`, `tool_registry` câblé dans `app.py`) était
**présent mais jamais testé** (les 6 tests existants de
`test_admin_api_tools.py` ne couvraient que 06-01) et contenait **deux
bugs réels** :

1. **`_provider_state("core")` → `absent`** : le fournisseur virtuel
   n'est pas un plugin (DEC-P12) → `_tool_availability` rendait les 17
   outils natifs `withdrawn` (« Withdrawn — provider absent ») — la page
   aurait été fausse dès le boot. Correctif : branche `core` → `active`
   (toujours actif tant que le Core tourne, cohérent avec
   `test_the_core_provider_is_not_a_plugin` de 06-02).
2. **`_major_less_tool_ref` construisait un `CapabilityRef` sans
   major** — rejeté par le validateur (`major is None` interdit hors
   `event`) → toute référence de route CUI-312 (`tool:provider:name`,
   sans `@major`) levait une **500**. Correctif : résolution directe sur
   l'inventaire actif (CAP-006 : au plus un major actif par identité),
   jamais de ref sans major ; ambiguïté/inconnu → `NOT_FOUND`.

Le reste du partiel (projection catalogue/filtres, union consommateurs
CUI-603 avec « consommateurs actifs connus », stamps d'audit « dernier
usage », garde dangerous avec audit `grant.refused`, ordre des routes
avec `/tools/recommendations` avant `/tools/{ref:path}`) a été relu,
jugé sain et **gardé**, puis couvert par les tests listés ci-dessous.

## Fichiers créés / modifiés

### Créés — UI

- `ui/src/components/tools/ToolsPage.vue` — la page (onglets, filtres,
  états CUI-1703 : skeletons / empty + renvoi configuration si outils
  natifs absents / partial « n of m tools resolved » (EMPTY-007) /
  error + retry ; toast + état explicite CUI-1703).
- `ui/src/components/tools/ToolDetailPanel.vue` — le side panel de
  détail (contrat replié, fournisseur, accès par consommateur, lien
  audit).
- `ui/src/components/tools/ToolGrantDialog.vue` — la confirmation de
  grant (CUI-803 ; variante renforcée CUI-604/CONFIRM-002 avec saisie
  de la référence + focus trap CONFIRM-003 + focus initial sur Annuler
  CONFIRM-004).
- `ui/src/components/tools/ToolRiskBadge.vue` — le badge de risque
  (CUI-601 : triade feedback + tooltip + `triangle-alert` pour
  dangerous seulement).
- `ui/src/components/shared/DsConsumerAccessList.vue` — **Consumer
  Access List** (voir §Décisions).
- `ui/src/services/tools.ts` — projections pures (filtres, états UI,
  vue inversée par plugin, marquage withdrawn, construction de ref de
  route).
- `ui/src/services/tools-events.ts` — source WS étroite (parsers
  stricts, drop silencieux des frames malformées CUI-202).
- `ui/src/composables/useTools.ts` — contrôleur de page (chargements,
  décisions relayées au Core, événements live, réconciliation).
- `ui/tests/tools-page.spec.ts` — **12 tests** Vitest.

### Créés — tests / fixtures

- `tests/e2e/test_tools_page.py` — **8 tests E2E réels** (voir mapping).
- `tests/fixtures/tool_provider/orbit.plugin.yaml` + `plugin.py` —
  plugin fixture exposant un outil `safe` (`report.gen`) et un outil
  `dangerous` (`sys.exec`, `audited` forcé TOOL-002) via la porte SDK
  standard, avec `recommends.tools` (`tool:core:time.now@1`,
  `tool:core:json.parse@1`).

### Modifiés — Core (API d'administration, additif/correctif)

- `core/src/orbit/core/api/service.py` — les deux correctifs du partiel
  (§Sort réservé) ; le reste de la surface outils (list_tools,
  get_tool_detail, _tool_consumers, _last_usage_by_consumer,
  _enforce_dangerous_confirmation) provient du partiel audité et gardé.
- `core/src/orbit/core/api/events_ws.py` — **whitelist WS étendue**
  (voir §Décisions n°3).
- `tests/unit/test_admin_api_events_ws.py` — assertions des nouvelles
  familles autorisées (le reste filtré : `tool.invoked` reste hors WS).
- `tests/unit/test_admin_api_tools.py` — le fake plugin manager gagne
  `get_state` ; fixture `requests_registry` ; **18 nouveaux tests**
  (catalogue contract/champ core/withdrawn/filtres/401, détail
  résolution sans @major/union consommateurs/stamp d'audit/404-422, garde
  dangerous : refus 422 audité sans flag, grant appliquée avec flag,
  safe sans garde, branche demande d'accès : refus sans consommer la
  demande puis décision confirmée).

### Modifiés — UI existant (extensions additives justifiées)

- `ui/src/types/core-api.ts` — types outils
  (`ToolProvider`/`ToolCatalogItem`/`ToolDetail`/`ToolConsumer`/
  `ToolInvocationStamp`/`ToolRecommendation*`) + `dangerous_confirmed?`
  sur `GrantCreateInput`.
- `ui/src/services/core-api.ts` — `listTools`/`getTool`/
  `listToolRecommendations`, `grantAccessRequest(requestId, options?)`,
  et **correctif Content-Type** (voir §Décisions n°4).
- `ui/src/components/pages/RouteView.vue` — branchement des routes
  `tools`/`tool-detail` (l'entrée sidebar et les `RouteName` existaient
  déjà — rien de dupliqué) ; la ref de détail est construite depuis les
  paramètres de route.
- `ui/src/i18n/en.ts` — clés `tools.*` (+ `ds.common.yes/no`
  réutilisables).
- `ui/src/components/permissions/GrantModal.vue` (05-04) — le payload
  `submit` émet désormais `dangerousConfirmed` (vrai uniquement quand la
  confirmation renforcée était requise **et** satisfaite) : sans cela, la
  garde serveur rendait la branche dangerous de la modale validée
  définitivement infructueuse (422 systématique).
- `ui/src/components/permissions/PermissionsPage.vue`,
  `ui/src/components/capabilities/CapabilitiesPage.vue`,
  `ui/src/composables/usePermissions.ts`,
  `ui/src/composables/useCapabilities.ts` — pass-through additif du flag
  (signatures étendues, aucun comportement modifié pour les outils non
  dangerous).
- `ui/src/components/plugins/PluginDetailPage.vue` (04-06) — les noms
  d'outils de l'onglet Tools deviennent des liens vers
  `/tools/{plugin}/{name}` (CUI-106, direction plugin → outil ; le
  prompt §7 anticipait la mise à jour des pages 04-06).
- `ui/tests/permissions.spec.ts` — assertions mises à jour pour la
  signature étendue + **assertion renforcée** : la modale dangerous
  émet bien `dangerousConfirmed: true` après saisie.
- `ui/tests/capabilities-page.spec.ts` — assertion mise à jour
  (`grantAccessRequest` appelé avec `{ dangerousConfirmed: false }` pour
  une capacité non dangerous).

### Non modifiés (contraintes respectées)

- `documentation/**` : **intacte** (vérifié : `git status documentation/`
  vide).
- ToolRegistry/ToolManager (06-01), outils natifs (06-02),
  PermissionManager/registres (05-01/05-02) : **consommation seule**
  (aucune ligne modifiée).
- `prompts/README.md` et fichiers de prompts : non touchés (seul ce
  rapport est créé).
- Aucun commit, push, stash, checkout, reset ; le travail non commité
  des phases précédentes est préservé intégralement (108 entrées
  `git status`, comme à l'arrivée + les créations de cette étape).

## Décisions

1. **Consumer Access List — implémentée localement (repli UI-EVOL-04)**
   comme l'impose le prompt §5.3 : le composant partagé n'est pas livré
   (`DsRefDisplay` seul existe, 04-09). Implémentée **une seule fois**
   (SHARED-002) en composant réutilisable
   `ui/src/components/shared/DsConsumerAccessList.vue`, suivant
   `shared.md` §2 : colonnes consommateur (Ref Display) / capacité
   (optionnelle, pour les contextes multi-capacités de 08) / état
   (Status Indicator, COLOR-STATE-* uniquement) / dernier usage
   (optionnel, ui 06 §3) / actions à droite ; états loading (skeleton),
   empty (EMPTY-003 + action contextuelle « Grant access… »), variante
   lecture seule (UI-DEC-V05) ; responsive : état réduit au glyphe +
   tooltip (A11Y-003) ; lignes jamais masquées (UI-DEC-P04) ; le
   composant **émet seulement** — les confirmations restent à la page,
   les effets sont appliqués par le Core (CUI-1701). Emplacement
   `components/shared/` (pas sous `tools/`) : la spec la destine aussi à
   Capacités (07) et Permissions (08) ; l'import est prêt pour la phase
   08. **Signalé au rapport comme le prompt l'exige.**
2. **Garde serveur dangerous dans `CoreAdminApi`** (pas dans le
   ToolManager) — conformément au point de vigilance §12 : la
   création/révision d'une grant `dangerous` exige la confirmation
   explicite dans la requête (`dangerous_confirmed`), refus 422 typé +
   entrée d'audit `grant.refused` (marker tracé : la grant créée garde
   son entrée `grant.created` propre, PERM-007). Le SDK l'accepte
   (audited forcé TOOL-002) ; les tests utilisent le plugin fixture
   `tool_provider` (aucun outil natif n'est dangerous en v1, DEC-V27).
   Aucun problème de conception relevé : appliqué tel que spécifié.
3. **Whitelist WS `UI_EVENT_PATTERNS` étendue (additif)** : les familles
   `core.grant.changed`, `core.access.request.created/decided`,
   `plugin.*.capability.registered/withdrawn`, `core.tool.recommended`
   étaient **enregistrées au catalogue du bus depuis 05-01/05-03/06-01
   mais filtrées avant le fan-out** — les chemins WS de la page
   Permissions (05-04, validée : badge live CUI-304) et de CUI-602
   (événement `capability.withdrawn` exigé par le prompt) recevaient
   **silencieusement rien**. Écart latent hérité (les tests 05-04
   injectaient une source factice au niveau composant ; les E2E ne
   dépendaient que du GET). Corrigé ici parce que CUI-602 repose
   explicitement sur ces événements ; sans ce correctif la 05-04
   validée reste fonctionnelle (GET) mais son « live » documenté est
   inopérant. **À valider comme retouche corrective additive.**
4. **Correctif Content-Type JSON dans `CoreAdminApiClient.send()`** :
   aucun POST à corps JSON ne posait `Content-Type: application/json`
   → FastAPI refusait de parser le corps → **422 systématique**. Bug
   latent de 04-04/05-04 (jamais vu : aucun E2E n'avait posté un corps
   JSON via le vrai client ; les tests unitaires mockent l'API).
   Découvert par le premier E2E grant de cette étape. Corrigé une fois
   dans `send()` (stamped si corps présent, n'écrase jamais un
   Content-Type explicite — `sendArchive` garde `application/zip`).
   **À valider comme correctif.**
5. **CUI-602 — fenêtre « withdrawn » observable** : côté Core, le retrait
   LC-006 est quasi atomique (`_apply_state(STOPPING)` → `ledger.
   undo_all()` immédiat, avant `on_stop`) : la fenêtre serveur où
   l'enregistrement existe encore avec un fournisseur non actif est
   quasi nulle. L'état `withdrawn` visible (« reste listé… puis
   disparaît du catalogue actif ») est donc porté par l'UI : l'événement
   `capability.withdrawn` (ou `plugin.*.stopping`) marque la ligne
   `withdrawn` (offline + « Provider stopped ») et une réconciliation
   GET coalescée (~1,2 s) la retire. L'UI ne fait jamais autorité : le
   marquage ne peut que **baisser** la disponibilité affichée, jamais la
   remonter ; la vérité reste le GET (DEC-T13). Les cas serveur
   (`_tool_availability` : fournisseur absent/pausing…) restent en
   défense (une ligne résiduelle ne sera jamais rendue active). Testé
   E2E : la ligne rend withdrawn, disparaît, et n'est **jamais**
   re-rendue available pendant la transition.
6. **`request_pending` en E2E non semé** : aucune demande d'accès ne
   peut être créée via l'API d'administration (elles naissent du SDK
   `request_access`, 05-03) et les outils natifs s'enregistrent
   **après** `start_all` (06-02) — un plugin ne peut donc pas en
   demander un au boot. L'état `request_pending` est couvert par les
   tests unitaires (fixture) et le routage de décision (req_9 →
   `grantAccessRequest` avec le flag) est testé Vitest ; l'E2E couvre
   granted/not_authorized. Limite assumée, sans perte de couverture du
   mécanisme.
7. **Indexation palette « Écosystème » (CUI-307) non étendue** : le
   groupe prévoit « Outils du catalogue », mais **aucune page ne peuple
   aujourd'hui ce groupe** (04-09 Capacités ne l'a pas fait non plus ;
   la seam `registerSearchItems` existe). Décision : ne pas indexer les
   outils seuls dans cette étape — ce serait incohérent avec les pages
   sœurs et soulève des questions de rafraîchissement de l'index qui
   dépassent 06-03. **À trancher globalement** (une passe
   « Écosystème » pour outils + capacités).
8. **Ordre des tests E2E explicite** : le module E2E partage un
   environnement ; le test `withdrawn` **arrête** le plugin fixture et
   est donc défini en dernier (commentaire dans le fichier). Les autres
   tests utilisent des paires (consommateur, outil) distinctes pour
   rester indépendants.

## Mapping critères d'acceptation (AC1–AC6)

| AC | Statut | Preuve |
|---|---|---|
| AC1. La page `/tools` affiche le catalogue complet avec risque (CUI-601), états (CUI-602) et filtres conformes à ui 06 §2 | **PASS** | Vitest `renders the catalogue with the three risk badges…` (tooltips descriptifs par niveau, glyphe dangerous uniquement, badge `core` distinct, ligne withdrawn offline) ; E2E `test_catalogue_renders_the_three_risk_levels_and_the_core_badge` (tooltips au survol sur la pile réelle, badge core sans lien, lien plugin) ; backend `test_the_catalogue_projects_the_contract_fields`, `test_the_core_virtual_provider_is_active_never_withdrawn`, `test_the_risk_status_provider_and_query_filters_narrow_the_catalogue`. |
| AC2. Le détail expose le schéma déclaré, l'accès par consommateur (CUI-603) et les liens d'audit | **PASS** | Vitest `opens the detail panel with the consumer access union` (Granted / Not authorized / Request pending explicites, « Input schema » replié, « View audit history ») ; E2E `test_cross_links…` (route deep-linkable `/tools/core/time.now` ouvre le panel ; lien audit → `/permissions?tab=audit`) ; backend `test_the_detail_resolves_the_major_less_route_reference_and_unions_the_consumers` (union : grant active, demande pending, plugins actifs connus) + `test_the_last_usage_stamp_comes_from_the_read_only_audit`. |
| AC3. Aucun outil `dangerous` accordé sans confirmation renforcée (CUI-604) | **PASS** | Vitest `requires the reinforced confirmation…` (le bouton reste désactivé sans saisie, aucune appel API ; `dangerous_confirmed: true` émis après saisie exacte) + `shows the dangerous refusal toast…` ; E2E `test_a_dangerous_tool_requires_the_reinforced_confirmation` (rappel « invocations are always audited », bouton désactivé, grant appliquée après saisie, vérifiée Core-side) ; **serveur** : E2E `test_the_core_refuses_an_unconfirmed_dangerous_grant_and_journals_it` (POST direct sans flag → 422 typé + audit `grant.refused`, avec flag → 200 + `grant.created`) et unitaire `TestDangerousGrantGuard` (4 tests, dont la branche demande d'accès qui ne consomme pas la demande sur refus). |
| AC4. L'onglet « Accès par plugin » active les recommandés et retire des accès, chaque action créant/révokant une grant réelle | **PASS** | Vitest `shows the reverse per-plugin view…` (suggestions non activées visibles, non enregistrée désactivée avec explication, activation → `createGrant` avec le bon consommateur, retrait → `revokeGrant`, lien croisé) ; E2E `test_the_plugin_tab_lists_recommendations_and_activates_then_removes` (activation → grant active vérifiée par GET `/permissions/grants` ; retrait → révocation vérifiée ; cross-link → `/plugins/tool-provider`). |
| AC5. Une révocation depuis l'UI est effective à la prochaine invocation du consommateur | **PASS** | E2E `test_consumer_access_grant_and_revoke_with_real_effect` : avant `/permissions/check` denied → grant UI → allowed → **révocation UI** → `/permissions/check` denied immédiat (même évaluation sans cache que la chaîne d'invocation, PERM-003) + entrée `grant.revoked` dans l'audit. Le passage check→denied à l'invocation elle-même est déjà prouvé par les tests croisés 06-01/06-02 (pipeline identique CORE-006) ; l'E2E 05-04 a établi ce pattern de preuve. |
| AC6. Aucun contenu de plugin rendu interprété ; aucune écriture d'autorisation appliquée côté UI | **PASS** | Descriptions/noms en interpolation `{{ }}` (échappement natif Vue, CUI-1705) — aucun `v-html` dans les composants ajoutés (vérifié) ; toutes les écritures passent par `createGrant`/`revokeGrant`/`grantAccessRequest` (API admin journalisée) ; l'état UI n'est qu'un reflet (événements + GET, DEC-T13) ; la garde dangerous est serveur (AC3). |

## Mapping tests exigés (§8)

| # | Scénario | Tests |
|---|---|---|
| 1 | Catalogue : risque par Badge + tooltip trois niveaux ; icône `triangle-alert` sur dangerous ; badge `core` distinct | Vitest `renders the catalogue…` ; E2E `test_catalogue_renders_the_three_risk_levels_and_the_core_badge` (tooltip au survol inclus). |
| 2 | `withdrawn` : stop du fournisseur → état withdrawn (« Provider stopped ») → disparition ; jamais rendu actif | Vitest `marks a tool withdrawn from the live event then drops it after reconciliation` (marquage offline depuis l'événement, suppression après GET, jamais re-rendu running) ; E2E `test_a_stopping_provider_renders_withdrawn_then_leaves_the_catalogue` (stop réel du plugin, invariant « jamais Available » vérifié à chaque poll, disparition, catalogue Core sans les outils du fournisseur, outils natifs intacts) ; backend `test_a_tool_whose_provider_is_gone_renders_withdrawn`. |
| 3 | Accès par consommateur : granted/denied explicites ; accorder un safe = confirmation avec conséquences ; accorder un dangerous **exige** la renforcée (la simple est refusée/absente) | Vitest `opens the detail panel…`, `grants a safe tool through the consequences confirmation`, `requires the reinforced confirmation…` (clic sur bouton désactivé → aucun appel), `routes a request-pending consumer…` ; E2E `test_consumer_access_grant_and_revoke_with_real_effect` + `test_a_dangerous_tool_requires_the_reinforced_confirmation` (bouton désactivé = la confirmation simple est absente). |
| 4 | Révocation à effet réel (PERM-005) | E2E `test_consumer_access_grant_and_revoke_with_real_effect` (détail au §AC5) ; Vitest `revokes through the simple confirmation…` (dialogue nommant consommateur + « Takes effect immediately »). |
| 5 | Accès par plugin : recommandés non activés visibles ; activation crée une grant réelle ; retrait la révoque | Vitest `shows the reverse per-plugin view…` ; E2E `test_the_plugin_tab_lists_recommendations_and_activates_then_removes` (grants vérifiées par GET entre chaque étape). |
| 6 | Cas d'échec : rejet Core → toast + état explicite (CUI-1703) ; décision sur état périmé → jamais de double effet | Vitest `surfaces a Core refusal as an explicit state…` (échec réseau : dialogue reste ouvert, retry → un seul appel ; pas de double grant — le doublon est refusé 409 Core-side, arch. 12 §6) + `shows the dangerous refusal toast…` ; E2E `test_a_decision_on_stale_state_is_refused_and_never_doubles` (révocation derrière le dos de l'UI → 409 → toast dédié « The Core refused the revocation » → rafraîchissement véridique, grant unique à l'état révoqué). |
| 7 | Liens croisés et a11y : plugin ↔ outil ↔ audit (CUI-106) | E2E `test_cross_links_from_the_catalogue_to_the_plugin_and_the_audit` (catalogue → plugin, **plugin → outil** via l'onglet Tools du détail 04-06, route deep-linkable outil, outil → audit) ; checklist V-01..V-37 ci-dessous. |
| 8 | Garde serveur dangerous testée côté Core | E2E `test_the_core_refuses_an_unconfirmed_dangerous_grant_and_journals_it` (HTTP direct sans flag → 422 + `grant.refused` audité ; avec flag → grant + `grant.created`) ; unitaire `TestDangerousGrantGuard` (4 tests : refus audité sans grant créée, grant confirmée appliquée+auditée, safe sans garde, branche demande d'accès). |

## Checklist V-01..V-37 (revue)

- **V-01..V-09 (cohérence)** : PASS — tokens sémantiques uniquement
  (aucun hex/rgb hors tokens dans les styles ajoutés), composants du
  catalogue (Badge, Status, Table, Tabs/Segmented, Side panel, Code
  Block, KeyValueList, Empty/Error/Skeleton, Search, Select,
  ConfirmationDialog), compositions nouvelles justifiées (ToolGrantDialog
  calqué sur GrantModal 05-04 ; DsConsumerAccessList documentée
  shared.md §2) ; icônes Lucide uniquement (`warning` = TriangleAlert) ;
  un seul bouton primaire par vue/dialogue.
- **V-10..V-18 (UX)** : PASS — un titre par vue ; **V-11 les 8 états** :
  loading (skeletons), empty (« No tools available » + renvoi
  configuration si natifs absents), error (Error State + Retry), success
  (toast + ligne à jour, jamais de modale de succès), disabled (suggestion
  non enregistrée + bouton désactivé avec explication), read-only (audit
  via lien ; variante `readonly` du composant partagé), partial (« n of m
  tools resolved », EMPTY-007), offline (withdrawn) ; V-13 confirmations
  nommant l'objet (référence canonique exigée pour dangerous) ; V-15
  erreurs typées exploitables (CUI-1703, messages dédiés dont le refus
  dangerous et le refus de révocation) ; V-14 contexte : onglet actif
  deep-linkable/restauré (CUI-314), route de détail deep-linkable.
- **V-19..V-25 (technique)** : PASS — styles scoped ; dimensions
  tokenisées ; DsTable colonnes primary/secondary + virtualisation
  native ; z-index `--orbit-layout-z-modal` uniquement ; aucune animation
  ajoutée (celles du DS).
- **V-26..V-31 (a11y)** : PASS — contrastes par les états COLOR-STATE
  (tokens existants) ; **V-27** : focus trap CONFIRM-003 dans
  ToolGrantDialog (+ Escape via useEscapeLayer), DsConfirmationDialog
  existant pour la révocation, focus initial sur Annuler (CONFIRM-004) ;
  **V-28** : noms accessibles partout (bouton ↗ avec aria-label
  « Open the detail route of {name} », boutons textuels) ; V-29 :
  aria-live par les toasts (rôle alert pour les erreurs) ;
  V-31 : labels visibles (DsSelect/DsTextInput).
- **V-32..V-37 (plugins)** : sans objet pour les pages natives (les
  règles plugin s'appliquent aux vues plugin) ; V-33 : la Consumer
  Access List est **unique** (SHARED-002) et consommée par la page
  outils — les futures pages 07/08 devront la réutiliser, pas la
  réimplémenter.

## Résultat des commandes (exact)

UI (scripts exacts du `package.json`) :

- `npm run typecheck` → **succès** (vue-tsc, aucun diagnostic)
- `npm run lint` → **succès** (eslint, 0 warning/erreur)
- `npm run test` (Vitest complet) → **32 fichiers, 315 tests passed**
  (303 existants + 12 nouveaux ; 2 assertions existantes mises à jour
  pour la signature étendue, 1 renforcée).

Backend :

- `uv run pytest tests/unit/test_admin_api_tools.py
  tests/unit/test_admin_api_events_ws.py
  tests/unit/test_admin_api_permissions_ui.py
  tests/unit/test_admin_api_capabilities.py
  tests/unit/test_admin_api_logs.py
  tests/unit/test_admin_api_settings.py -q` → **69 passed**
  (18 nouveaux + 51 existants).
- `uv run ruff check core/src sdk/src tests` → **All checks passed!**
- `uv run ruff format --check core/src sdk/src tests` → **241 files
  already formatted**
- `uv run mypy` → **Success: no issues found in 139 source files**

E2E :

- `uv run pytest tests/e2e/test_tools_page.py -q` → **8 passed**
  ( pile réelle : Core sous-processus + Vite + Chromium ; ~25 s après
  boot du module).

Suite complète :

- `make test` (ruff check + format + mypy + pytest complet avec E2E) →
  voir §Résultat final ci-dessous.

## Résultat final

Exécutions de référence sur l'arbre final (après la dernière
modification de code) :

- `make test` (ruff check + ruff format --check + mypy + pytest complet
  avec E2E) → ruff check **All checks passed!**, ruff format **241 files
  already formatted**, mypy **Success: no issues found in 139 source
  files**, pytest complet (unit + integration + E2E) →
  **1 failed, 1287 passed in 357.80s (0:05:57)**. L'unique échec est la
  suite **flaky connue** `tests/integration/test_runtime_manager_
  subprocess.py::test_crash_is_confined_and_publishes_process_killed`
  (signalée par le brief et déjà documentée en 06-01/06-02) :
  **relancée isolément deux fois (avant et après l'exécution complète)
  → 11 passed** chacune, sans lien avec 06-03. Toutes les autres suites
  sont vertes dans l'exécution complète : **1287 passed** dont les 14
  nouveaux tests backend et les 8 E2E de cette étape (base de référence
  06-02 : 1266 → 1266 + 14 + 8 = 1288 collectés).
- Une première exécution complète (lancée avant les derniers
  micro-raffinements UI) avait donné le même tableau :
  **1287 passed + le même seul échec flaky, 395.21s**.

## Divergences de documentation relevées (non appliquées)

1. **CUI-602 vs LC-006 (fenêtre serveur)** : la doc ui 06 §2 décrit un
   outil retiré « rest[ant] listé en état withdrawn tant que sa
   désactivation pour les consommateurs est en cours » — or le retrait
   LC-006 du registre est quasi atomique au début de la transition Stop
   (state STOPPING puis `ledger.undo_all()` immédiat, avant `on_stop`).
   La fenêtre serveur est donc ~nulle ; l'état withdrawn visible est
   porté par l'UI (événement → marquage → réconciliation GET), ce qui
   respecte l'intention (jamais un fantôme actif) mais rend la phrase
   « tant que sa désactivation est en cours » un peu trompeuse. Aucune
   action requise — l'implémentation honnête de l'intention me semble
   correcte ; à consigner si le commanditaire veut préciser le doc.
2. **Wireframe ui 06 §2** : les refs d'exemple (`tool:core.http-request`,
   `shell-exec` natif) ne correspondent pas à l'inventaire validé 06-02
   (`http.fetch`, aucun dangerous natif — DEC-V27). Illustratif
   seulement ; signalé pour trace (le wireframe de détail montre aussi
   un `core` non-lié, cohérent avec l'implémentation).
3. **CUI-307 groupe « Écosystème »** : « Outils du catalogue » y est
   prévu mais aucune page ne peuple ce groupe à ce jour (écart
   transversal, pas propre à 06-03 — voir §Décisions n°7).

## Écarts / limites

- **`request_pending` non semé en E2E** (§Décisions n°6) — couvert en
  unitaire + routage de décision testé ; la vue E2E montre granted et
  not_authorized.
- **`mcp-client:*` en E2E** : aucun principal MCP n'existe en v1 avant
  la phase 08 — l'affichage est sans traitement spécial (unitaire : lien
  consommateur nul → RefDisplay sans lien ; l'union les liste dès qu'ils
  existent via grants/audit, code + tests).
- **Troncature des descriptions** : le panneau laisse la description
  s'étendre (pas de clamp) — cohérent avec le panneau Capacités 04-09
  validé ; TYPO-007 est appliqué aux références (DsRefDisplay).
- **Marquage withdrawn ~1,2 s** : délai de réconciliation constant
  (coalescé) ; un utilisateur très rapide verrait la ligne withdrawn
  environ une seconde — c'est le comportement demandé (« reste listé…
  puis disparaît »).
- **Suite flaky connue** : `tests/integration/test_runtime_manager_
  subprocess.py` (signalé 06-01/06-02) — à relancer isolément si échec
  sous charge.

## Risques

- **Retouches à valider** : (1) whitelist WS (correction d'un écart
  latent 05-04 — rend le « live » documenté réellement fonctionnel) ;
  (2) correctif Content-Type du client (bug latent 04-04/05-04,
  découvert par le premier E2E grant réel) ; (3) pass-through
  `dangerousConfirmed` dans la chaîne GrantModal/pages/composables (sans
  quoi la branche dangerous de la modale 05-04 validée échoue toujours
  en 422 face à la garde serveur) ; (4) lien plugin → outil dans le
  détail 04-06 ; (5) les deux correctifs du partiel (`_provider_state`
  core actif ; résolution sans `@major`).
- **Garde dangerous = refus 422 `VALIDATION_FAILED`** : un client tiers
  non adapté (CLI future, scripts) qui grant un dangerous sans le flag
  recevra 422 + audit `grant.refused` — comportement voulu (§12),
  signaler dans le CHANGELOG éventuel de l'API admin.
- **Charge des E2E** : la suite tools ajoute un module d'environnement
  (~40 s de boot) — le `make test` complet reste ~6 min.

## Décisions demandées à l'orchestrateur

1. **Statut 06-03** : proposer VALIDATED au commanditaire (PARTIAL
   résiduel uniquement si les retouches ci-dessous sont refusées).
2. **Consumer Access List** : valider l'implémentation locale
   (`components/shared/`) comme repli UI-EVOL-04 conforme au prompt §5.3
   — elle devra être réutilisée telle quelle par 07/08 (SHARED-002).
3. **Retouches correctives additives** : (a) whitelist WS, (b)
   Content-Type du client, (c) pass-through dangerousConfirmed dans la
   chaîne 05-04, (d) lien plugin→outil 04-06, (e) correctifs du partiel
   (`_provider_state` core, résolution sans `@major`).
4. **CUI-602 (fenêtre serveur)** : valider l'interprétation « marquage
   UI depuis l'événement + réconciliation GET » (§Décisions n°5) ou
   demander un mécanisme serveur dédié (délai de retrait configurable) —
   ce dernier serait un nouveau mécanisme Core non demandé par la doc.
5. **Groupe palette « Écosystème »** : décider d'une passe transverse
   (outils + capacités) plutôt qu'une indexation partielle ici.
6. **Divergences doc §G** (fenêtre LC-006, wireframes illustratifs) : à
   instruire via le canal DEC-J05 si souhaité.

## Confirmation contraintes

- Aucune modification dans `documentation/` (vérifié : `git status
  documentation/` vide de tout changement 06-03).
- Aucun commit, push, stash, checkout ou reset effectué ; HEAD inchangé
  (dernier commit : 05-03) ; l'arbre conserve l'intégralité du travail
  non commité des phases 04-09..04-11, 05-04, 06-01 et 06-02.
- `prompts/README.md` et les fichiers de prompts non modifiés (seul
  `prompts/reports/06-03-tools-ui-report.md` est créé).
- ToolRegistry/ToolManager (06-01), outils natifs (06-02),
  PermissionManager/registres (05-01/05-02) : consommation uniquement.
- SDK (`sdk/`) : aucun fichier modifié par cette étape.
