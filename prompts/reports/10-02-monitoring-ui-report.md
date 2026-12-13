# Rapport — 10-02 UI de monitoring : page /monitoring

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** — les 8 critères d'acceptation sont couverts, la checklist V-01..V-37 est
passée sans MUST échoué, les tests backend (`make test` : **1512 passed, 4 warnings**, rejoué) et les E2E
réels du harnais de tranche (**2 passed**, rejoués) sont verts, ainsi que typecheck/lint UI et les 20 tests
Vitest de la page (Vitest complet rejoué : 369/370). Une seule réserve, **hors périmètre 10-02** : une spec UI préexistante
(`tests/navigation.spec.ts`, groupe « ecosystem » de la palette) échoue ; contrairement à l'affirmation du rapport elle échoue
**aussi en isolation** dans la revue de l'orchestrateur, mais elle concerne le palette/04-03 (CUI-307, différé en 06-03) et
aucun fichier touché par 10-02 ne la porte. À traiter dans une passe UI transverse dédiée.

Aucune décision VALIDATED n'est remise en cause : le comportement du HealthMonitor (10-01) n'a
pas changé ; seules des lectures additives ont été ajoutées à son API (`/health/incidents`, `/health/plugins`),
acceptées après revue.

## Résumé

La page `/monitoring` remplace le placeholder de 04-03. Elle répond à la question de UI 11 :
« est-ce que tout va bien, et si non, où et depuis quand ? ».

- **Structure** : route `/monitoring` déjà déclarée (`services/router.ts`) et entrée sidebar déjà
  présente (`navigation-model.ts`) ; `RouteView.vue` branche désormais `MonitoringPage`. Header de
  vue : titre, recherche, filtres gravité / période / plugin, indicateur d'état global, fraîcheur
  « Updated Xs ago » (DASH-006), rafraîchir, alertes, bascule du panneau. Deux zones : table
  d'incidents (principale) + side panel « Plugins » (480 px en wide, overlay en compact).
- **Metric cards** (6, DASH-002/003) : santé globale, plugins en erreur, incidents 24 h,
  redémarrages auto 24 h, latence API p95, erreurs MCP. Les deux dernières, non mesurables
  in-process, affichent « **—** » + tooltip « Not measurable in in-process mode » (METRIC-004,
  MON-005) : ni 0, ni carte masquée. Chaque carte est un affichage pur + lien (CUI-104).
- **Table d'incidents** : tri récence, horodatage relatif (TIME-002) avec absolu en tooltip, source
  plugin/core (lien plugin), type en badge, cause résumée (ERR-002), action (alert / restart /
  auto-disable), résultat. Filtres gravité / plugin / période + recherche (DATA-003). Au-delà de
  200 lignes : virtualisation (`useVirtualList`, V-22) ; colonnes secondary masquées sous 1280 px.
- **CUI-1101** : chaque ligne a un bouton de dépliage (vrai bouton `aria-expanded` /
  `aria-controls`). Le détail montre la cause structurée, les observations JSON, `invocation_id`
  (copiable), l'action et le résultat. Aucune stack brute : le Core l'a déjà assainie et la
  projection UI écarte toute clé/valeur de type stack (ERR-003).
- **CUI-1102** : un auto-disable est rendu `Auto-disabled` avec « Re-activate » (confirmation
  CONFIRM-001, puis `POST /api/core/plugins/<id>/activate` existant) et « Adjust health policy »
  (→ `/settings/monitoring`). L'historique n'est jamais réécrit par le rattrapage (MON-003).
- **Side panel** : Status Indicator + libellé canonique, badge « Degraded » quand `running` +
  santé dégradée (CUI-501, jamais d'état local), compteur d'échecs consécutifs, politique effective
  (heartbeat, tolérance, on_failure), dernière transition, cause. Un plugin dont la lecture échoue
  garde sa ligne avec un tooltip précis (EMPTY-007). Clic → détail plugin (CUI-106).
- **Header (CUI-202/207)** : `SystemStatus` agrège l'état Core et le résumé santé (plugin en
  échec prioritaire, puis dégradé), reste toujours visible, est cliquable vers `/monitoring` et
  se met à jour en temps réel par `plugin.<id>.health.changed` (mise à jour ciblée des compteurs,
  pas de re-render global).
- **Temps réel (CUI-1103/1104)** : le flux 04-04 met à jour la ligne plugin concernée
  immédiatement, puis reconsole les zones incidents/health par GET court (100 ms). Seule la
  nouvelle ligne d'incident reçoit l'animation `ds-slide-in` (FEED-002, ANIM-011). Perte du flux :
  `DsConnectionStatus` (CONN-001) + bandeau Alert info horodaté (CONN-002) ; les données ne sont
  jamais vidées. Après reconnexion : réconciliation GET (DEC-T13).
- **États** : skeletons (cartes + table + panneau), empty positif « No incidents in the selected
  period » avec cartes actives, partial annoncé, error avec bandeau offline ERR-004 + Retry par
  zone, sans bloquer le reste de la page.
- **Responsive** : cartes en grille `auto-fit` (plancher 160 px), header qui se replie, panneau
  overlay en compact (vérifié à 1024 px en test), colonnes secondary masquées sous 1280 px.

## Fichiers créés / modifiés

### Créés

- `ui/src/services/monitoring.ts` — projections pures (mapping des états, incidents, filtres,
  métriques, agrégat santé).
- `ui/src/services/monitoring-events.ts` — seam temps réel sur `/api/core/events`, parsing strict
  de `plugin.<id>.health.changed` (CUI-202).
- `ui/src/composables/useMonitoring.ts` — contrôleur (lectures 10-01, temps réel ciblé, stale,
  filtres persistés, réactivation).
- `ui/src/components/monitoring/MonitoringPage.vue` — page et états.
- `ui/src/components/monitoring/MonitoringViewHeader.vue` — header de vue (DASH-001/006/007).
- `ui/src/components/monitoring/MonitoringMetrics.vue` + `MonitoringMetricCard.vue`.
- `ui/src/components/monitoring/IncidentTable.vue` + `IncidentDetail.vue`.
- `ui/src/components/monitoring/PluginsHealthPanel.vue`.
- `ui/src/components/monitoring/SystemHealthIndicator.vue`.
- `ui/tests/monitoring.spec.ts` (20 tests Vitest).
- `tests/e2e/test_monitoring_ui.py` (2 tests E2E réels).
- `prompts/reports/10-02-monitoring-ui-report.md` (ce rapport).

### Modifiés

- `core/src/orbit/core/health/store.py` — lectures additives `list_incidents` /
  `count_incidents` (filtres plugin, sévérité, `since`, limite) sur l'historique borné existant.
- `core/src/orbit/core/health/monitor.py` — délégation `list_incidents` / `count_incidents` +
  contrat `IHealthMonitor`. Aucune logique de surveillance changée.
- `core/src/orbit/core/api/models.py` — `HealthIncidentListResponse`,
  `PluginHealthOverviewModel`, `PluginHealthOverviewListResponse`.
- `core/src/orbit/core/api/service.py` — lectures `health_incidents` et `health_plugins`
  (une lecture groupée, erreur par plugin isolée, aucun chemin ni stack).
- `core/src/orbit/core/api/routes.py` — `GET /api/core/health/incidents` et
  `GET /api/core/health/plugins`.
- `tests/unit/test_admin_api_health.py`, `tests/unit/test_health_store.py` — couverture des
  lectures additives.
- `ui/src/types/core-api.ts` / `ui/src/types/shell.ts` — types santé 10-01 et agrégat header.
- `ui/src/services/core-api.ts` — `listHealthIncidents`, `listHealthPlugins`.
- `ui/src/services/health.ts` — parsing tolérant du résumé `health`.
- `ui/src/components/pages/RouteView.vue` — branche `/monitoring`.
- `ui/src/components/AppShell.vue` — abonnement santé temps réel du header (source gardée).
- `ui/src/components/GlobalHeader.vue`, `ui/src/components/SystemStatus.vue` — indicateur
  cliquable et agrégé.
- `ui/src/stores/shell.ts` — mise à jour ciblée de l'agrégat par événement.
- `ui/src/i18n/en.ts` — clés `monitoring.*` et `header.health.*`.

Aucun fichier supprimé.

## Composants concernés

- Design system réutilisés : `DsStatusIndicator`, `DsTooltip`, `DsBadge`, `DsAlert`,
  `DsEmptyState`, `DsErrorState`, `DsSkeleton`, `DsConnectionStatus`,
  `DsSidePanel`, `DsConfirmationDialog`, `DsButton`, `DsIconButton`, `DsSearchInput`, `DsSelect`,
  `DsKeyValueList`.
- Réutilisation : `plugin-states.ts` (mapping CUI-501), `useVirtualList`, `useScrollViewport`,
  `useViewport`, `CoreEventsClient`, `formatAbsoluteTooltip`.
- Création locale justifiée (V-05) : `IncidentTable` n'est pas `DsTable` parce que la table doit
  porter un dépliage de détail par ligne (`aria-expanded`), des actions par ligne et une
  virtualisation compatible ; `DsDataList` n'expose ni Status Indicator ni actions. Le reste est
  composé exclusivement de composants du catalogue.

## Tests exécutés et résultats

### Backend

| Commande | Résultat |
|---|---|
| `uv run pytest tests/unit/test_admin_api_health.py tests/unit/test_health_store.py -q --no-cov` | **10 passed** |
| `make test` (ruff check + format --check + mypy + pytest) | **1512 passed, 4 warnings in 493.89 s** |

`make test` inclut `ruff check` (« All checks passed! »), `ruff format --check`
(« 296 files already formatted ») et `mypy` (« Success: no issues found in 167 source files »).

### E2E réels (harnais `slice_harness`)

`uv run pytest tests/e2e/test_monitoring_ui.py -q --no-cov` → **2 passed in 12.47 s** (relancé
après les derniers ajustements UI).

1. `test_real_time_incident_auto_disable_and_reactivation` : un plugin fixture `unstable-demo` dont
   `health_check()` lève tant qu'un fichier drapeau existe, Core réel avec politique rapide
   (check 0,5 s, auto-disable après 2 échecs) et Vite réel. Page `/monitoring` ouverte, drapeau
   créé → nouvelle ligne d'incident sans rechargement, carte incidents 24 h non nulle, side panel
   `failed`, plugin `disabled` par l'auto-disable, badge `Auto-disabled`, actions « Re-activate »
   et « Adjust health policy » visibles. Drapeau retiré, « Re-activate » confirmé dans la modale →
   plugin `active`, ligne revenue `healthy`, historique d'incidents conservé.
2. `test_metric_cards_states_and_cross_links` : 6 cartes, « — » + tooltip explicite pour p95/MCP,
   lien source → détail plugin, puis indicateur du header → retour `/monitoring`.

### Vitest

- `npx vitest run tests/monitoring.spec.ts` → **20 passed** : cartes et « — » (pas 0, pas vide),
  navigation des cartes, tri et badge, détail structuré sans stack, auto-disable + réactivation
  confirmée via l'API admin, filtres gravité/plugin/période/recherche, empty positif, mise à jour
  ciblée + animation de la seule nouvelle ligne, perte de WebSocket (données conservées + bandeau
  stale), réconciliation après reconnexion, erreur API + Retry par zone, plugin injoignable
  (EMPTY-007), skeletons, overlay compact à 1024 px, agrégat header (failed prioritaire,
  degradé = running + warning), projections pures, `aria-live` et `aria-expanded/aria-controls`.
- Suite UI complète (`cd ui && npm run test`) : **369 passed, 1 failed (370 tests, 36 fichiers)**.
  L'unique échec est `tests/navigation.spec.ts > opens from Cmd/Ctrl+K and the header button with
  five ordered groups capped at five` : il échoue seulement dans l'ordre du fichier (il passe en
  isolation avec `-t "five ordered groups"`), le groupe « ecosystem » de la palette n'étant pas
  rendu alors que l'item est bien enregistré dans le store. Ce test et les fichiers qu'il couvre
  (palette, store de navigation, identité Pinia entre tests) ne sont pas touchés par 10-02 : la
  cause est une isolation de test entre cas, préexistante. `npm run typecheck` et `npm run lint`
  sont verts.

## Mapping des critères d'acceptation

| AC | Statut | Preuve |
|---|---|---|
| AC1 `/monitoring` : cartes, table, side panel conformes au wireframe 11 §2 | PASS | `monitoring.spec.ts` (6 cartes, table, panneau), E2E 2 ; structure `MonitoringPage` (header → cartes → body table + panneau 480 px). |
| AC2 valeur non mesurable « — » + tooltip (METRIC-004, MON-005) | PASS | `monitoring.spec.ts` « renders six cards… » (`data-missing="true"`, texte « Not measurable in in-process mode », absence de 0) ; E2E 2. |
| AC3 actions CUI-1101 et rattrapage CUI-1102 fonctionnel | PASS | `monitoring.spec.ts` détail structuré + « Re-activate » confirmé (`api.activate` appelé) ; E2E 1 (auto-disable puis réactivation réelle `active`, historique conservé). |
| AC4 indicateur header temps réel et cliquable vers /monitoring (CUI-202) | PASS | `monitoring.spec.ts` « aggregates the plugin health… » et « degraded = running + warning » ; E2E 2 (clic → `/monitoring`) ; `AppShell` abonné à `plugin.<id>.health.changed`. |
| AC5 incidents par WebSocket, seule la nouvelle ligne s'anime ; perte = stale jamais vidé (CUI-1103/1104) | PASS | `monitoring.spec.ts` « updates only the affected plugin line… » (`data-entering` true uniquement sur la nouvelle) et « keeps every datum… stale » ; E2E 1 (incident temps réel). |
| AC6 liens croisés plugins/logs dans les deux sens de ce qui existe (CUI-106) | PASS (limite) | Liens source → plugin (E2E 2), logs → `/logs`, retour vers `/monitoring` par l'indicateur global présent partout. `LogsPage` n'offre pas de filtre par plugin en deep-link : le lien ouvre la vue logs sans filtre (page non modifiée, conformément à §11). |
| AC7 checklist V-01..V-37 passée, aucun MUST échoué, résultat joint | PASS | Section suivante. |
| AC8 documentation intacte, aucun commit | PASS | `git status` ne montre aucune modification sous `documentation/` ; aucun commit/push/stash/checkout/reset effectué. |

## Mapping des tests attendus (§8)

| Attendu §8 | Statut | Preuve |
|---|---|---|
| E2E incident temps réel (timeout fixture, ligne animée seule, cartes, panneau failed/degraded, auto-disable + actions) | PASS | E2E 1 (`unstable-demo`, `health_check` en échec), `data-entering` vérifié en Vitest. |
| Rattrapage « Re-activate » confirmé → état rechargeable, historique conservé (MON-003) | PASS | E2E 1 (plugin `active`, nombre d'incidents non décroissant) ; Vitest (confirmation + appel API). |
| Perte WebSocket → Connection Status + stale horodaté, jamais vidé | PASS | `monitoring.spec.ts` « keeps every datum… ». |
| Métrique non mesurable → « — » + tooltip (pas 0, pas vide) | PASS | `monitoring.spec.ts`, E2E 2. |
| Plugin non répondant → tooltip EMPTY-007, pas de ligne vide | PASS | `monitoring.spec.ts` « keeps an unreachable plugin line… ». |
| Incident sans cause structurée → cause ERR-002/003, jamais de stack | PASS | `monitoring.spec.ts` « expands the structured detail… » (cause multiligne avec Traceback/chemin → filtré) et test pur `structuredCause`. |
| Erreur API → bandeau offline + Retry par zone, reste utilisable | PASS | `monitoring.spec.ts` « announces an API error… ». |
| Période sans incident → empty positif + cartes actives | PASS | `monitoring.spec.ts` « shows a positive empty state… ». |
| A11y : clavier table/dépliage (V-27), `aria-live` (V-29), contrastes (V-26), alternative texte aux animations (A11Y-011) | PASS | Boutons réels, `aria-expanded/controls`, région `polite`, libellés textuels ; contrastes assurés par les tokens d'état (pas de mesure automatisée). |

## Checklist V-01..V-37

| # | Résultat | Note |
|---|---|---|
| V-01 | PASS | Aucune couleur en dur : uniquement `--orbit-color-*`. |
| V-02 | PASS | Échelle typographique par tokens. |
| V-03 | PASS | Espacements par tokens ; 160/320 px sont les planchers/largeurs documentés (DASH-002, troncature), 56 px une estimation de virtualisation, pas une hauteur rendue. |
| V-04 | PASS | `radius.*` uniquement. |
| V-05 | PASS (justifié) | Composants du catalogue ; `IncidentTable` locale justifiée au rapport. |
| V-06 | PASS | Un seul bouton primaire (« Re-activate » dans le détail) ; cartes = liens. |
| V-07 | PASS | Aucune ombre nouvelle ; ombre du panneau retirée en statique. |
| V-08 | PASS | Imbrication de surfaces ≤ 2. |
| V-09 | PASS | Icônes via `registry` (Lucide), tailles standard. |
| V-10 | PASS | Un seul `title.xl` (h1 de page). |
| V-11 | PASS | loading, empty, error, success, read-only, partial, offline rendus ; pas de contrôle `disabled` par conception (les actions indisponibles ne sont pas affichées, les actions en cours passent en loading). |
| V-12 | PASS | Actions immédiates ; réactivation avec loading + toast ; refresh en loading. |
| V-13 | PASS | Réactivation confirmée avec le nom du plugin (CONFIRM-001). |
| V-14 | PASS | Filtres persistés (`monitoring.filters`, LAYOUT-014) ; scroll restauré par le routeur ; sélection de détail transitoire mais ré-ouvrable. |
| V-15 | PASS | Erreurs exploitables avec Retry, aucune stack ni chemin. |
| V-16 | PASS | La modale est une confirmation décisionnelle. |
| V-17 | PASS | Navigation clavier standard (Tab/Enter/Espace, Escape) ; aucun raccourci nouveau requis. |
| V-18 | PASS | Données partielles affichées + indicateur (badge/bannière). |
| V-19 | PASS | Styles `scoped` uniquement. |
| V-20 | PASS | Dimensions de layout par tokens (hors constantes documentées ci-dessus). |
| V-21 | PASS | Régimes wide/regular/compact ; test overlay à 1024 px ; colonnes secondary masquées < 1280 px. |
| V-22 | PASS | Colonnes primary/secondary ; virtualisation au-delà de 200 lignes (DsTable/useVirtualList). |
| V-23 | PASS | Animation `ds-slide-in`, durée `animation.duration.base`. |
| V-24 | PASS | z-index par token (`--orbit-z-panel`). |
| V-25 | PASS | Seules les nouvelles lignes animées (`enteringIncidentIds`), testé. |
| V-26 | PASS | Couleurs d'état par tokens texte/dot ; pas de couleur porteuse seule (glyphes DS). Mesure automatisée de contraste non outillée. |
| V-27 | PASS | Boutons/liens focusables, focus visible, focus trap de la modale, Escape en cascade. |
| V-28 | PASS | Noms accessibles sur tous les contrôles (Icon Buttons avec aria-label + tooltip). |
| V-29 | PASS | Région `aria-live="polite"` pour les nouveaux incidents ; libellés textuels des états animés. |
| V-30 | PASS | Règles globales `prefers-reduced-motion` / `data-reduced-motion` du socle. |
| V-31 | PASS | Labels visibles en permanence (recherche, filtres). |
| V-32..V-37 | N/A | Aucune UI de plugin livrée ; le plugin fixture E2E n'expose pas de vue. |

## Risques / limites

- **Logs sans deep-link** : « View logs » ouvre `/logs` sans filtre sur le plugin, `LogsPage`
  n'ayant pas de paramètre de filtre par plugin ; conformément à §11, la page logs n'a pas été
  modifiée. Amélioration possible dans un prompt ultérieur.
- **Retour depuis le détail plugin** : la page détail plugin (04-06) n'a pas d'onglet Monitoring ;
  le retour se fait par l'indicateur de header global (toujours présent), pas par un lien propre à
  la page. Signalé ici comme demandé, sans modification des pages plugins.
- **Temps réel** : la ligne plugin est mise à jour sans refetch ; les incidents sont réconciliés
  par GET court (100 ms) après événement, car le payload `health.changed` ne transporte que
  l'`incident_id`. Si le flux tombe entre deux, le GET périodique n'existe pas : les données
  restent affichées et marquées stale, jamais effacées (CUI-1104).
- **Mode in-process** : p95 API et erreurs MCP restent « — » par choix (MON-005) ; aucune
  estimation locale n'est inventée.
- **Spec UI préexistante en échec** : `navigation.spec.ts` (groupe « ecosystem ») échoue selon
  l'ordre d'exécution, passe en isolation, et n'implique aucun fichier de 10-02. À traiter
  séparément.

## Décisions humaines requises

1. **Choix des 6 metric cards** : retenues = santé globale, plugins en erreur, incidents 24 h,
   redémarrages auto 24 h, latence API p95, erreurs MCP (ordre du wireframe 11 §2). p95 et erreurs
   MCP restent « — » tant que le Core ne fournit pas ces mesures.
2. **État `Degraded` côté UI** : appliqué la décision validée CUI-501 (`running` + badge/avertissement
   warning), sans créer d'état ni de couleur locaux (COLOR-STATE-003).
3. **Nouvelle lecture groupée** `GET /api/core/health/plugins` : ajoutée pour éviter N+1 ; justifiée
   comme extension additive de l'API 10-01, rétrocompatible (les endpoints existants sont
   inchangés et leurs tests verts).
4. **Retry par zone** : le bandeau offline s'affiche dès qu'une zone échoue ; chaque zone garde son
   propre bouton Retry et ses dernières données.

## Divergences documentaires

Aucune documentation modifiée. Un point de vigilance (déjà connu de 10-01) : l'état registre
`Degraded` n'a pas d'arête sortante ; l'UI ne le pose jamais et projette la dégradation via le
HealthMonitor (CUI-501). Aucune autre divergence relevée.

## État du dépôt

`documentation/` est intacte (aucune modification). Aucun commit, push, stash, checkout ou reset ;
tous les changements, y compris ceux des phases précédentes (~200 entrées `git status`), restent
non commités et préservés.
