# Rapport — 08-03 UI MCP : page /mcp

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** :
les critères 1–7 sont remplis, aucun MUST de la checklist V-01..V-37 n'échoue, `documentation/`
est intacte et aucun commit n'a été fait.

Revue orchestrateur : typecheck/lint verts, Vitest **333/333** (rejoués), E2E `/mcp` + tests admin
**12 passed** (rejoués), `make test` complet **1413 passed, 4 warnings** (rejoué).

Points d'interprétation tranchés :
1. **Onglet Clients** : en v1 (stdio, OQ-05) aucun jeton client n'existe ; l'onglet affiche son
   absence et la révocation porte sur les **grants** du client (seule autorisation réelle).
   **Accepté.**
2. **Rétention de la ligne arrêtée en `disconnected`** : conforme à CUI-1002 (données stale
   jamais effacées, states recalculés). **Accepté.**
3. **Extension additive de l'API admin MCP** (lecture + `stop`/`reconnect`/`revoke` confirmés et
   audités) : nécessaire à la page, additive, sans changement de comportement du gateway.
   **Acceptée.**
Limites suivies : CUI-1005 (débit) non exposé par le backend ; ressources/prompts externes non
exposés en v1 ; reconnect couvert en unitaire ; revue visuelle finale des quatre onglets à faire.

## Résumé

La page `/mcp` est implémentée dans l'UI Host (Vue 3 + TS) et branchée sur une extension
**additive** de l'API d'administration du Core :

- **Quatre onglets comptés** : Exposition, Serveurs externes, Clients, Erreurs. Les deux rôles MCP
  (Orbit serveur `orbit-mcp` / Orbit consommateur de serveurs tiers) sont rendus par des tables
  **séparées et étiquetées** (CUI-1001), jamais fusionnées.
- **Exposition** : table par fournisseur actif (interface, fournisseur lié, compteurs
  tools/resources/prompts, état) ; side panel avec les objets déclarés (nom + description, schémas
  repliés, CODE-001), les clients autorisés (grants) avec lien vers `/permissions`, les derniers
  appels audités, et le rappel MCP-AUTH-001 (« la surface visible dépend du client »).
- **Serveurs externes** : une ligne par session de plugin (serveur, consommateur, transport, état,
  outils, erreurs 24 h) ; side panel avec consommateur, commande déclarée, Connection Status +
  uptime + tentatives, permission `mcp:consume:*`, avertissement code tiers (MCP-CONS-004/SEC-006),
  outils dépliables, dernières erreurs mappées + lien logs, et les actions **Reconnect** /
  **Stop session** confirmées.
- **Clients** : principaux `mcp-client:<nom>`, transport, enveloppe de jeton (masque uniquement,
  jamais de valeur), grants, dernier usage, état, révocation confirmée ; rappel du refus par défaut.
- **Erreurs** : erreurs MCP agrégées avec le mapping arch. 13 §7 affiché en légende **et** sur
  chaque ligne (`MethodNotFound`→NOT_FOUND, `InvalidParams`→VALIDATION_FAILED, plugin arrêté→
  CAPABILITY_UNAVAILABLE, permission refusée→PERMISSION_DENIED), lien plugin et lien logs.
- **États** : loading (skeletons), empty (les deux rôles décrits + lien Plugins), partial
  (« n of m sessions responded », EMPTY-007), error (Error State + Retry, header en `failed`),
  stale (bandeau à la perte du WebSocket, données jamais effacées, CONN-002), offline.
- **Temps réel** : `core.mcp.session.state`, changements d'état de plugin et réconciliation MCP
  consommés sur `/api/core/events` ; toute écriture passe par `DsConfirmationDialog`
  (CONFIRM-001) et est journalisée Core-side (CUI-1006).

## Fichiers créés / modifiés

### Créés

- `ui/src/types/mcp.ts` — contrat TS de l'API MCP (miroir des modèles Core).
- `ui/src/services/mcp.ts` — projections pures (états CONN, uptime, fusion d'événement, mapping).
- `ui/src/services/mcp-events.ts` — seam étroit sur le WebSocket unique (`/api/core/events`).
- `ui/src/composables/useMcpGateway.ts` — contrôleur de page (lecture, stale, actions confirmées).
- `ui/src/components/mcp/McpPage.vue` — header, onglets, filtres, états, dialogues, panneaux.
- `ui/src/components/mcp/McpExposureTab.vue`
- `ui/src/components/mcp/McpServersTab.vue`
- `ui/src/components/mcp/McpClientsTab.vue`
- `ui/src/components/mcp/McpErrorsTab.vue`
- `ui/src/components/mcp/McpExposureDetailPanel.vue`
- `ui/src/components/mcp/McpServerDetailPanel.vue`
- `ui/tests/mcp-page.spec.ts` — 11 tests Vitest.
- `tests/unit/test_admin_api_mcp.py` — 6 tests de l'API d'administration MCP réelle.
- `tests/e2e/test_mcp_page.py` — 6 tests E2E réels (Core + Vite + Chromium).
- `tests/fixtures/mcp_provider/` (`orbit.plugin.yaml`, `plugin.py`, `fake_server.py`) — plugin de
  test qui expose un outil MCP et consomme deux serveurs stdio externes.
- `prompts/reports/08-03-mcp-ui-report.md` (ce rapport).

### Modifiés (extensions additives)

- `core/src/orbit/core/mcp/consumption.py` — **lecture seule** ajoutée : dataclass
  `ExternalSessionSnapshot`, compteurs d'administration (`started_at`, `last_error`,
  `last_tools`, `max_attempts`), `list_sessions` / `session_snapshot` / `reconnect`. Aucune
  modification des chemins `connect` / `call_tool` / `_reconnect_locked` (la reconnexion manuelle
  réutilise la politique bornée existante).
- `core/src/orbit/core/api/models.py` — modèles Pydantic MCP (projections, actions).
- `core/src/orbit/core/api/service.py` — projections MCP de `CoreAdminApi` et journalisation des
  actions ; dépendances injectables `mcp_gateway` / `mcp_consumption` (optionnelles → 503).
- `core/src/orbit/core/api/routes.py` — `GET /api/core/mcp`, `GET /api/core/mcp/exposure/{plugin}`,
  `POST …/mcp/sessions/{plugin}/{session}/stop|reconnect`, `POST …/mcp/clients/{name}/revoke`.
- `core/src/orbit/core/app.py` — câblage des deux dépendances.
- `ui/src/services/core-api.ts` — méthodes typées de l'API MCP.
- `ui/src/i18n/en.ts` — clés `mcp.*` (anglais, I18N-001).
- `ui/src/components/pages/RouteView.vue` — branche `mcp` de la page.

### Supprimés

Aucun.

## Composants concernés

Aucun composant du **catalogue** n'a été créé : la page compose exclusivement des composants
`ds/` existants (DsTable, DsSidePanel, DsSegmented, DsConnectionStatus, DsStatusIndicator,
DsConfirmationDialog, DsAlert, DsEmptyState, DsErrorState, DsSkeleton, DsBadge, DsTooltip,
DsCodeBlock, DsRefDisplay, DsSearchInput, DsSelect, DsButton). COMP-USE-001 (V-05) est respecté.

L'entrée de navigation « MCP » existait déjà dans la section Core (`navigation-model.ts`) et la
route `/mcp` était déjà résolue (`services/router.ts`) : seule la vue a été branchée.

## Tests exécutés et résultats

| Commande | Résultat |
|---|---|
| `cd ui && npm run typecheck` | **PASS** (vue-tsc, aucune erreur) |
| `cd ui && npm run lint` | **PASS** (eslint, 0 avertissement) |
| `cd ui && npm run test` | **PASS** — 333 tests, 34 fichiers |
| `uv run pytest tests/e2e/test_mcp_page.py -q --no-cov` | **PASS** — 6 tests |
| `uv run pytest tests/unit/test_admin_api_mcp.py -q --no-cov` | **PASS** — 6 tests |
| `uv run ruff check core/src sdk/src tests` | **PASS** |
| `uv run ruff format --check core/src sdk/src tests` | **PASS** |
| `uv run mypy` | **PASS** — 156 fichiers source |
| `make test` (pytest complet, couverture) | **PASS** — 1413 passed, 4 warnings (7 min) |

Aucun échec flaky observé sur cette exécution finale. Le test E2E de perte de WebSocket a été
stabilisé (fermeture du socket capturé puis coupure réseau avant reconnexion) après un échec
intermittent en charge.

## Mapping critères d'acceptation (AC1–AC7) et tests §8

| Critère | Résultat | Preuve |
|---|---|---|
| AC1 — quatre onglets, séparation exposition/consommation | **PASS** | `McpPage.vue` ; E2E `test_navigation_and_role_separation` (la table Exposition ne contient jamais `fake-alpha`) ; Vitest `keeps exposure and consumption separate…` |
| AC2 — états CONN-001..003, données stale jamais effacées | **PASS** | `useMcpGateway` (rétention des sessions arrêtées), `mergeSessionState` ; Vitest `renders CONN states…`, `keeps data visible… stale`, `updates a session… without removing it` ; E2E `test_websocket_loss_freezes_the_view` |
| AC3 — aucun secret affichable (CUI-1003) | **PASS** | L'API ne transporte que `env_keys` + date ; test unitaire backend : `"super-secret-value" not in response.text` ; Vitest `never exposes a secret value…` ; E2E : `SECRET_VALUE not in page.content()` |
| AC4 — Stop/Reconnect confirmés, audités, effet visible | **PASS** | Vitest `requires a confirmation before stopping…` (API non appelée avant confirmation) ; backend `test_stop_and_reconnect_are_audited` (entrées `mcp.session.stop` / `mcp.session.reconnect`) ; E2E `test_connection_states_and_stale_after_stop` |
| AC5 — onglet Erreurs : mapping + liens plugin/connexion/logs | **PASS** | `McpErrorsTab.vue` (légende + code par ligne + liens) ; Vitest `shows the arch. 13 §7 mapping on every error row` ; backend `test_errors_show_the_arch_13_mapping` |
| AC6 — checklist V-01..V-37, aucun MUST échoué | **PASS** | Table ci-dessous ; V-27/V-29 couverts par l'E2E `test_keyboard_navigation_and_live_regions` |
| AC7 — documentation intacte, aucun commit | **PASS** | `git status documentation/` vide ; aucun commit/push exécuté |

Tests §8 explicites :

| Test attendu | Résultat | Preuve |
|---|---|---|
| Navigation `/mcp` depuis la sidebar | **PASS** | E2E `test_navigation_and_role_separation` |
| Deux serveurs externes en états distincts | **PASS** | E2E `test_connection_states_and_stale_after_stop` (alpha `Disconnected` après Stop, beta `Connected`) |
| Stop → confirmation → `disconnected` + bandeau stale | **PASS** | Même test E2E + Vitest `requires a confirmation…` (ligne conservée) |
| Révocation d'un jeton client → révoqué | **PASS** | E2E `test_client_revocation_is_confirmed` ; backend `test_client_revocation_revokes_its_grants` |
| Page vide | **PASS** | E2E `test_empty_page_describes_both_roles` ; Vitest `shows the empty state…` |
| Erreur d'API (Error State + Retry, header `failed`) | **PASS** | Vitest `shows the Error State with Retry…` (+ `Failed` dans le header) |
| Partiel (« n of m sessions responded ») | **PASS** | Vitest `marks unread tool lists as partial…` (badge Partiel + tooltip EMPTY-007) |
| Déconnexion WebSocket → stale, jamais vidé | **PASS** | E2E `test_websocket_loss_freezes_the_view` ; Vitest `keeps data visible…` |
| Secret jamais affiché, même via « copier » | **PASS** | Aucune valeur dans le payload ; aucun bouton copier sur l'enveloppe de secret ; assertions backend/Vitest/E2E |
| Stop sans confirmation impossible | **PASS** | Vitest : `stopMcpSession` non appelé tant que le dialogue n'est pas confirmé |
| Fournisseur désactivé → écran de remplacement | **PARTIAL** | Comportement existant de 04-08 (`RouteView` : écran de remplacement pour une route directe de plugin inactif) réutilisé via le lien `/plugins/<id>` ; non re-testé ici. À vérifier en revue visuelle. |
| Chaque ligne d'erreur montre le mapping | **PASS** | Vitest + backend (trois codes distincts) |
| A11y : clavier (V-27), aria-live (V-29), contrastes (V-26) | **PASS** (V-26 sur tokens) | E2E `test_keyboard_navigation_and_live_regions` ; couleurs uniquement par tokens sémantiques |

## Checklist design system V-01..V-37

| # | Résultat | Note |
|---|---|---|
| V-01 | **PASS** | Aucune couleur littérale : uniquement `var(--orbit-color-*)`. |
| V-02 | **PASS** | Tailles/poids par tokens typographiques. |
| V-03 | **PASS** | Espacements `var(--orbit-space-*)`. |
| V-04 | **PASS** | Rayons par tokens (`--orbit-radius-sm`). |
| V-05 | **PASS** | Aucun composant hors catalogue ; aucune création DS. |
| V-06 | **PASS** | Un seul bouton primaire (Empty State) ; actions de détail secondaires/danger. |
| V-07 | **PASS** | Aucune ombre locale ; surfaces du DS. |
| V-08 | **PASS** | Pas de carte dans carte ; sections plates dans le side panel. |
| V-09 | **PASS** | Icônes du registre Lucide existant, aucun emoji. |
| V-10 | **PASS** | Un seul titre de vue (`h1`), titres de sections en `heading-sm`. |
| V-11 | **PASS** | Loading, empty, error, success, disabled, read-only, partial, offline couverts. |
| V-12 | **PASS** | Actions avec `busy` et retour immédiat ; réconciliation asynchrone par GET. |
| V-13 | **PASS** | Stop, Reconnect et Revoke confirmés avec l'objet nommé. |
| V-14 | **PASS** | Onglet, filtres et détail conservés pendant la session de page. |
| V-15 | **PASS** | `CoreApiError.message` uniquement ; Error State avec Retry. |
| V-16 | **PASS** | Les dialogues sont des confirmations d'action, jamais informatifs. |
| V-17 | **PASS** | Aucun raccourci fréquent nouveau au-delà des motifs standard des composants (segmented, tables, panneaux). |
| V-18 | **PASS** | Sessions non interrogées : badge Partiel + tooltip, ligne affichée. |
| V-19 | **PASS** | Styles `scoped` uniquement. |
| V-20 | **PASS** | Dimensions par tokens ; hauteurs gérées par le DS. |
| V-21 | **PASS** | Compact : onglets conservés, colonnes primary, détail en overlay (`useViewport` + `overlay`). Revue visuelle 1024 px à faire. |
| V-22 | **PASS** | Colonnes primary/secondary ; DsTable virtualise au-delà de 200 lignes. |
| V-23 | **PASS** | Aucune animation propre ; transitions du DS. |
| V-24 | **PASS** | Aucun z-index local ; couches du DS pour panneaux/dialogues. |
| V-25 | **PASS** (SHOULD) | Mise à jour en place d'une ligne (pas de ré-animation de la liste). |
| V-26 | **PASS** | Contrastes portés par les tokens sémantiques ; vérification visuelle humaine recommandée. |
| V-27 | **PASS** | E2E : onglets au clavier, ouverture de ligne par Entrée, fermeture du panneau par Échap ; piège de focus du dialogue fourni par le DS. |
| V-28 | **PASS** | Contrôles nommés (labels des champs, aria-label des boutons icône). |
| V-29 | **PASS** | Connection Status `role=status aria-live=polite`, Status Indicator `role=status` ; E2E. |
| V-30 | **PASS** | Aucune animation locale ; `prefers-reduced-motion` géré par le DS. |
| V-31 | **PASS** | Labels visibles sur recherche/select ; erreurs via Alert/Error State. |
| V-32..V-37 | **N/A** | Page native du Core (pas un plugin) : aucune surface plugin, manifeste ou style de plugin concerné. |

## Risques et limites

1. **OQ-05 / jeton client** : le transport HTTP MCP est post-v1 ; en v1 (stdio loopback) il n'existe
   pas de jeton par client. L'onglet Clients affiche donc l'absence de jeton et la révocation porte
   sur les **grants** du client (l'autorisation réelle), journalisée par l'`AuthorizationRegistry`.
   Dès que le transport HTTP arrivera, le champ `token.masked` est déjà prévu et ne devra jamais
   transporter de valeur.
2. **CUI-1005 (SHOULD)** : aucun débit appels/minute n'est exposé par le backend actuel ; le
   résumé de flux en `type.mono.sm` n'est donc pas affiché (aucun payload n'est affiché, ce qui est
   la partie MUST de la règle).
3. **Outils des serveurs externes** : la liste n'est disponible qu'après un `tools/list` réussi
   par le plugin (compteur inconnu sinon → badge Partiel, jamais une valeur inventée).
4. **Rétention après Stop** : la ligne arrêtée est conservée côté UI jusqu'au démontage de la page
   (CUI-1002) ; les actions Reconnect/Stop y sont désactivées car la session Core n'existe plus.
5. **Reconnect** : couvert par les tests unitaires backend ; non couvert par l'E2E (le bouton est
   désactivé sur une session déjà arrêtée, et reconnecter une session saine est difficile à
   observer de façon déterministe dans le navigateur).
6. Le side panel compact passe en overlay mais la revue visuelle aux trois régimes reste à faire.

## Décisions humaines requises

1. Valider le choix v1 de l'onglet Clients : **pas de jeton affichable**, révocation = grants du
   client (conséquence directe de l'absence du transport HTTP, OQ-05).
2. Valider que « Stop session » conserve la ligne arrêtée comme `disconnected` (rétention UI
   jusqu'au démontage) plutôt que de la faire disparaître à la réconciliation suivante.
3. Confirmer l'extension additive de l'API d'administration MCP (endpoints de lecture + trois
   actions confirmées) : elle ne modifie pas la logique d'exposition/consommation de 08-01/08-02.

## Divergences documentaires

Aucune divergence de comportement constatée. Deux points de périmètre à noter, sans correction
proposée :
- `documentation/ui/10-mcp.md` décrit un jeton client masqué et révocable ; en v1 le transport
  HTTP n'existe pas, donc aucun jeton ne peut exister. L'UI est prête pour le jour où il arrivera.
- La même spec mentionne « outils/ressources/prompts dépliables » pour un serveur externe :
  l'API de consommation v1 n'expose que `tools/list` (pas de ressources/prompts externes).

## Conformité des consignes

- `documentation/` **intacte** : `git status --short documentation` ne retourne rien.
- `prompts/README.md` et les prompts n'ont pas été modifiés par cette étape (leur état modifié est
  antérieur) ; seul `prompts/reports/08-03-mcp-ui-report.md` a été créé.
- Aucun commit, push, stash, checkout ou reset exécuté ; tous les changements restent non commités.
- Les changements non commités des phases précédentes sont préservés (aucun nettoyage).
