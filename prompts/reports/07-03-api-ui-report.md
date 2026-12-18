# Rapport — 07-03 UI de l'API Gateway

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** avec les points d'interprétation
tranchés ci-dessous :

1. l'inventaire `GET /api/plugins` de 07-01 n'expose que les plugins **servants**
   (`active`/`degraded`) ; les lignes `down` sont donc **retenues** à l'écran tant
   que le plugin reste installé, leur **état étant toujours recalculé** depuis
   l'état Core du plugin (CUI-901). **Accepté** : l'état n'est jamais mémorisé,
   la ligne disparaît avec le plugin, et une route non servie reste visible comme
   `down` (503) plutôt que de disparaître silencieusement ;
2. l'onglet « Erreurs récentes » projette le **domaine API des logs Core**
   (source commune de Monitoring, non encore livrée) et dérive le code canonique
   des messages/erreurs typées du pipeline. **Accepté comme limite documentée** :
   pas de duplication de logique Monitoring, la projection vit dans
   `ui/src/services/api-gateway.ts` et sera branchée sur l'endpoint dédié quand
   Monitoring (phase 10) le livrera ;
3. la section clés est placée dans l'onglet Découverte (ui 09 §6 l'autorise).
   **Accepté.**

Revue orchestrateur : typecheck/lint verts (rejoués), Vitest **322/322** (rejoués),
E2E `/api` **6/6** (rejoués), `make test` **1338 passed + 1 échec flaky connu**
(`test_runtime_manager_subprocess::test_memory_rlimit_kill_is_detected`) **repassé
isolément (11 passed)**, `documentation/` intacte, aucun commit.

Aucune documentation n'a été modifiée, aucun commit n'a été créé.

## Résumé

- **Page `/api`** (`ui/src/components/api/`) : trois onglets CUI-306
  deep-linkables (`?tab=`) :
  - **Routes** : table des routes de l'inventaire 07-01 (méthode en Badge mono,
    chemin complet mono à troncature **centrale** + copie TYPO-007/CUI-107,
    version, état, erreurs 24 h, fournisseur lié, latence « — » avec tooltip
    EMPTY-007). L'état est **dérivé** de l'état du plugin fournisseur
    (CUI-901) : `active`, `down` (`PLUGIN_INACTIVE`, 503) ou `error`
    (`PLUGIN_ERROR`) avec tooltip citant le code canonique. Mise à jour temps
    réel par le WebSocket 04-04 puis réconciliation GET (DEC-T13), jamais
    d'état stocké localement.
  - **Bandeau d'incohérence** (CUI-902) : pour les plugins en échec, le détail
    07-01 est rapproché (capacités `api` déclarées vs `active_registrations`) ;
    un écart MANIFEST-001 affiche un bandeau erreur avec plugin, surface en
    cause et lien vers le détail du plugin. Une collision refusée par le Core
    n'est jamais une ligne de table (aucune route enregistrée).
  - **Erreurs récentes** (CUI-903) : lignes agrégées (horodatage, route,
    code canonique, `request_id` copiable, plugin), filtres code/plugin, liens
    plugin et logs ; le message est exploitable, l'exception technique n'est
    **pas rendue dans le DOM** avant expansion explicite (ERR-003).
  - **Découverte** : liens `/api/core/openapi.json`, `/api/plugins`,
    `/api/plugins/<id>/openapi.json` + rappel exact « The inventory is public
    — invocation is still authorized by a grant. » (ARCH-004).
  - **Principaux `http-client:*` et clés nommées** (OQ-05(b)/DEC-V23) :
    rappel du refus par défaut (API-AUTH-001), liste (nom, principal, créé le,
    dernier usage, état, révocation), grants associés par principal, création
    avec **révélation unique** du secret puis disparition définitive de
    l'affichage, révocation confirmée nommant clé + principal.
- **Détail de route** (side panel, route CUI-312 `/api/:pluginId/:apiName/v:version`
  existante câblée) : chemin complet + relatif copiables (KV-002), identité
  (méthode, version, état, surface, fournisseur lié), lien permissions, schémas
  requête/réponse **déclarés** en Code Block replié (CUI-904), dernières erreurs
  avec `request_id` copiable et lien logs. Lecture seule (CUI-905).
- **Aucune écriture sur les routes** : seules les clés sont écrivables, via
  l'API admin 07-02, confirmées et auditées côté Core.

## Fichiers créés / modifiés

### Créés
- `ui/src/types/api-gateway.ts` — contrats typés (inventaire, clés, lignes de route, erreurs agrégées, incohérences).
- `ui/src/services/api-gateway.ts` — projections pures : état de route depuis l'état plugin (CUI-901), aplatissement de l'inventaire + rétention, projection des erreurs de logs, contrats OpenAPI déclarés, incohérences.
- `ui/src/services/api-gateway-events.ts` — seam étroit sur le WebSocket unique (état fournisseur, réconciliation API).
- `ui/src/composables/useApiGateway.ts` — contrôleur de la page (lectures, détail, clés, filtres, temps réel + GET coalescé).
- `ui/src/components/api/ApiPage.vue` — page et onglets.
- `ui/src/components/api/ApiRoutePath.vue` — chemin mono à troncature centrale + copie.
- `ui/src/components/api/ApiInconsistencyBanner.vue` — CUI-902.
- `ui/src/components/api/ApiRouteDetailPanel.vue` — side panel de route.
- `ui/src/components/api/ApiErrorsTab.vue` — CUI-903.
- `ui/src/components/api/ApiDiscoveryTab.vue` — liens OpenAPI + ARCH-004.
- `ui/src/components/api/ApiKeysSection.vue` — principaux et gestion des clés.
- `ui/tests/api-page.spec.ts` — 7 tests Vitest.
- `tests/fixtures/api_provider/{orbit.plugin.yaml,plugin.py}` — plugin de test enregistrant `report@1` (`GET /items`, `POST /boom`).
- `tests/fixtures/api_broken/{orbit.plugin.yaml,plugin.py}` — plugin déclarant une surface jamais enregistrée (CUI-902).
- `tests/e2e/test_api_page.py` — 6 tests E2E réels.
- `prompts/reports/07-03-api-ui-report.md` — ce rapport.

### Modifiés (extensions additives)
- `ui/src/services/core-api.ts` — méthodes ajoutées : `listPluginApis`, `getPluginOpenApi`, `listApiKeys`, `createApiKey`, `revokeApiKey` (consommation de 07-01/07-02, aucun changement Core).
- `ui/src/i18n/en.ts` — clés `api.*`.
- `ui/src/components/pages/RouteView.vue` — branchement de `ApiPage` sur `api` et `api-route`.

### Supprimés
- Aucun.

## Composants concernés

- Page native `/api` et son détail de route (CUI-312).
- Design system réutilisé tel quel : `DsTable`, `DsBadge`, `DsStatusIndicator`, `DsTooltip`,
  `DsRefDisplay`, `DsSidePanel`, `DsCodeBlock`, `DsAlert`, `DsConfirmationDialog`,
  `DsEmptyState`, `DsErrorState`, `DsSkeleton`, `DsSegmented`, `DsSelect`,
  `DsSearchInput`, `DsTextInput`, `DsButton`.
- Services : `core-api` (client typé), `api-gateway` (projections), `api-gateway-events`
  (temps réel), `clipboard`, `secrets-masking`, `time`.
- Core : **consommation seule** de 07-01 (`/api/plugins`, OpenAPI) et 07-02
  (`/api/core/api-keys`). Aucune modification d'ApiGateway, d'auth ni de registre.

## Tests exécutés et résultats

| Commande | Résultat |
|---|---|
| `cd ui && npm run typecheck` | **OK** (aucune erreur) |
| `cd ui && npm run lint` | **OK** (0 erreur, 0 warning) |
| `cd ui && npm run test` | **322 passed / 322** (33 fichiers) — dont **7 nouveaux** `tests/api-page.spec.ts` |
| `uv run pytest tests/e2e/test_api_page.py` | **6 passed** |
| `uv run ruff check tests/fixtures/api_provider tests/fixtures/api_broken tests/e2e/test_api_page.py` | **All checks passed** |
| `uv run ruff format --check …` | **OK** |
| `make test` (ruff + format + mypy + pytest complet) | **1339 passed, 4 warnings in 386.33 s** |

Aucun test flaky observé sur cette passe ; aucun échec n'a été relancé.

## Mapping critères d'acceptation (AC1–AC6) et tests §8

| AC / test §8 | Statut | Preuve |
|---|---|---|
| AC1 / §8.1 — routes listées, état aligné plugin, temps réel, tooltip canonique | PASS | E2E `test_routes_table_follows_the_provider_state_live` (désactivation → `down`, réactivation → `active`, sans rechargement) ; Vitest « lists the routes and follows the provider state live… » (tooltip `PLUGIN_INACTIVE`) |
| AC2 / §8.2 — incohérence en bandeau + lien, jamais en ligne | PASS | E2E `test_inconsistency_banner_and_no_inconsistent_line` ; Vitest homonyme |
| AC3 / §8.3 — erreurs exploitables, `request_id` copiable, pas de stack visible, filtres | PASS | E2E `test_errors_tab_shows_canonical_code_request_id_and_collapsed_stack` (502 `PLUGIN_ERROR`, `request_id` réel, « Traceback » absent avant expansion, filtre code) ; Vitest homonyme |
| AC4 / §8.4 — découverte, 3 liens répondent, rappel ARCH-004 | PASS | E2E `test_discovery_links_answer_and_reminder_is_shown` (les trois URL répondent 200) ; Vitest homonyme |
| AC5 / §8.5 — principaux/clés conformes OQ-05(b), révélation unique, révocation immédiate auditée | PASS | E2E `test_named_key_one_time_reveal_and_confirmed_revocation` (secret `orbit_…` utilisé → 200, absent de toute réponse ultérieure, révoqué depuis l'UI → requête suivante 401, `created_by`/`revoked_by` = `user`) ; Vitest homonyme |
| AC6 / §8.6-§8.7 — jamais de contenu de handler/payload brut, aucune écriture route, cas d'échec | PASS | E2E (codes canoniques seulement, détail technique replié) ; Vitest « Error State with Retry » et « drops the rows of a plugin removed from the registry » ; revue de code : aucun bouton d'écriture sur les routes |
| §8.7 — checklist V-01..V-37 | PASS | §Checklist ci-dessous |

## Checklist design system V-01..V-37

| # | Résultat | Justification |
|---|---|---|
| V-01 | PASS | CSS en `var(--orbit-*)` uniquement, aucune couleur littérale |
| V-02 | PASS | Tokens typographiques DS seulement |
| V-03 | PASS | Espacements en tokens `--orbit-space-*` |
| V-04 | PASS | Rayons en tokens `--orbit-radius-*` |
| V-05 | PASS | Composants du catalogue réutilisés ; composants propres = composition (chemins, bandeau) |
| V-06 | PASS | Un seul bouton primaire par onglet (« Create key » en Découverte), le reste secondaire/ghost |
| V-07 | PASS | Aucune ombre ajoutée |
| V-08 | PASS | Surfaces imbriquées ≤ 2 (page > carte de clé) |
| V-09 | PASS | Pas d'emoji ; glyphes texte ⧉/✓ cohérents avec `DsRefDisplay` existant ; icônes via le DS |
| V-10 | PASS | Un `h1` par page, `h2` par section, `h3` dans les panneaux |
| V-11 | PASS | Loading (skeletons), Empty (aucune route, filtre vide), Error (Error State + Retry), Partial (« — » + tooltip EMPTY-007), Read-only (CUI-905), Offline via indicateur Gateway |
| V-12 | PASS | Boutons désactivés pendant l'écriture ; révélation/raccourci immédiats ; rafraîchissement par état |
| V-13 | PASS | Révocation confirmée (nom de clé + principal), purge absente de la page |
| V-14 | PASS | Onglet dans l'URL (`?tab=`), détail deep-linkable CUI-312 |
| V-15 | PASS | Codes canoniques, messages exploitables, Error State avec Retry |
| V-16 | PASS | Aucune modale purement informative : la révocation est destructive, la création/révélation est inline |
| V-17 | PASS (hérité) | Raccourcis du shell (palette, Escape) ; aucune action fréquente propre à la page au-delà de la navigation |
| V-18 | PASS | Statistiques indisponibles affichées « — » avec tooltip, jamais masquées silencieusement |
| V-19 | PASS | Styles `scoped` uniquement |
| V-20 | PASS | Hauteurs/tailles via le DS, aucune dimension arbitraire |
| V-21 | PASS | Colonnes secondaires masquées en compact par `DsTable`, troncature centrale du chemin, panneau en overlay en compact (`DsSidePanel overlay`) |
| V-22 | PASS | Colonnes `primary`/`secondary`, `row-key`, virtualisation `DsTable` disponible au-delà du seuil |
| V-23 | PASS | Aucune animation propre ; seules les transitions DS |
| V-24 | PASS | Aucun z-index ajouté |
| V-25 | SHOULD justifié | Rafraîchissement par réconciliation GET ; aucune liste animée propre, donc pas d'animation de nouveaux éléments |
| V-26 | PASS | Couleurs/états issus des tokens DS |
| V-27 | PASS | Contrôles natifs, focus visible, dialogue à focus trap et Escape en cascade, panneau fermable |
| V-28 | PASS | `aria-label` sur copies/icônes, libellés de table, noms accessibles des indicateurs |
| V-29 | PASS | `DsStatusIndicator` `role=status`, `aria-busy` au chargement, aucun indicateur animé seul |
| V-30 | PASS | Aucun mouvement propre ; le DS respecte `prefers-reduced-motion` |
| V-31 | PASS | Labels visibles permanents ; descriptions liées aux dialogues |
| V-32..V-34, V-36, V-37 | N/A | Page native du Core, pas une interface de plugin |
| V-35 | PASS | États fonctionnels rendus par `DsStatusIndicator` |

## Risques et limites

- **Lignes `down` retenues** : l'inventaire 07-01 n'expose que les plugins servants.
  Pour afficher une route `down` (503) comme le wireframe ui 09 §2, l'identité de
  route déjà vue est conservée tant que le plugin reste installé ; l'**état** est
  recalculé à chaque fois depuis l'état Core du plugin, jamais mémorisé. Un plugin
  désinstallé/absent perd immédiatement ses lignes (test E2E).
- **Erreurs récentes** : pas d'endpoint d'erreurs API dédié en 07-01/07-02 ; la vue
  projette les logs Core du domaine API (même source que Monitoring, non livrée)
  et dérive le code canonique des champs explicites ou des messages du pipeline.
  C'est une projection d'affichage, jamais une décision ; les exceptions brutes
  restent hors du DOM jusqu'à expansion.
- **Latence moyenne non mesurée** en v1 : colonne « — » avec tooltip EMPTY-007
  (état Partial assumé, non bloquant).
- **Liens de découverte par plugin** : seules les surfaces servants figurent dans
  l'onglet Découverte (source = inventaire).
- **Lien permissions** : `/permissions?tab=grants` (la page ne filtre pas encore par
  capacité) ; le lien logs pointe `/logs` (la page ne lit pas encore de query).
  Liens croisés honnêtes CUI-106, sans recopie de données.
- **Route SPA `/api` en développement** : le proxy Vite possède le préfixe `/api`,
  donc un accès direct à `http://vite/api` est proxifié vers le Core. Les E2E
  naviguent depuis la sidebar (le comportement réel de l'utilisateur) ; ce point
  est préexistant (CUI-312 vs proxy) et non introduit par cette passe.

## Décisions humaines requises

1. **Valider la rétention d'affichage des routes `down`** (inventaire servants
   seulement) : état toujours dérivé du Core, identité conservée jusqu'à
   désinstallation. Alternative : n'afficher que les routes servants et perdre
   la ligne `down` du wireframe.
2. **Valider la projection des erreurs depuis les logs Core** (code canonique
   dérivé, pas d'endpoint dédié avant la phase Monitoring).
3. Confirmer que la section clés en onglet Découverte (ui 09 §6 l'autorise
   « side panel d'en-tête **ou** onglet Découverte ») convient.

## Divergences documentaires

Aucune divergence nouvelle constatée dans `documentation/` (intacte). Les points
ci-dessus relèvent de l'écart entre le wireframe (route `down`) et l'inventaire
implémenté en 07-01, déjà validé.

## Conformité des consignes

- `documentation/` : **intacte** (`git status documentation/` → 0 entrée).
- Aucun commit, push, stash, checkout ou reset.
- Aucun changement des phases précédentes en dehors des trois extensions additives
  listées ; les ~127 entrées non commitées préexistantes sont préservées.
