# 15-11 — Plugin de référence, E2E réels, documentation développeur et validation de la phase 15

| | |
|---|---|
| **Prompt** | 15-11 (phase 15 — Extensibilité de l'UI des plugins), dernier de la phase |
| **Statut proposé** | **VALIDATED** (proposé) — tous les critères d'acceptation sont couverts par un test réellement exécuté ; la validation humaine de la phase reste requise |
| **Branche** | `plugin-ui` (aucun commit, push, stash, checkout ou reset) |
| **Prérequis** | 15-01..15-10 VALIDATED · 12-02 VALIDATED (`scripts/run-tests.sh`) · 12-03 VALIDATED (`docs-dev/`) |
| **Spécification de référence** | `prompts/reports/15-01-plugin-web-ui-spec.md` (fait foi en cas de divergence) |
| **Documentation** | `documentation/` **intacte** (DEC-J05) ; divergences en section H (`documentation-corrections.md`, H19..H23 ajoutées) |

---

## 1. Résumé

Ce prompt clôt la phase 15 en prouvant l'ensemble sur de vrais processus :

1. **Plugin de référence `plugins/ui-lab/`** : manifeste complet (deux vues, une déclarative et une web avec `bridge` borné), vue déclarative `orbit.view/2` publiée par `ctx.ui.publish_view` (Metric Card, Chart lié à l'état, Tabs, Form Layout éditable, Markdown sûr), vue web avec assets `ui/` sans dépendance tierce consommant `__orbit__/bridge.js`, deux actions de vue (`increment` qui mute l'état et republie, `save_config` qui écrit la configuration), un abonnement à son propre événement, une route API consommée par le pont, et un `README.md`.
2. **E2E réels** (`tests/e2e/test_plugin_view_v2.py`, `tests/e2e/test_plugin_web_ui.py`) : Core en sous-processus, serveur Vite du Host, Chromium Playwright. Couvrent les deux modes, l'action depuis l'iframe, le thème, la notification, la confirmation, la configuration éditée puis relue, `api.request`, la navigation par le pont, la désactivation → CUI-1505 et assets 404, l'**isolation** (parent inaccessible, jeton absent, message forgé refusé, chaîne du pont rendue en texte), l'**a11y** (axe dans l'iframe et sur le Host, clavier, contraste, mouvement réduit), et la non-régression v1.
3. **Test statique** du Host : aucun `eval`, `new Function`, `innerHTML`/`insertAdjacentHTML`/`document.write`, import dynamique de contenu plugin (`tests/unit/test_host_plugin_content_static.py`).
4. **Documentation développeur** : `docs-dev/plugin-ui.md` + index `docs-dev/README.md` (versions de base resynchronisées).
5. **Trois bugs réels du Core/UI trouvés par les E2E**, corrigés avec tests et signalés ci-dessous.

## 2. Fichiers

### Créés

| Fichier | Rôle |
|---|---|
| `plugins/ui-lab/orbit.plugin.yaml` | Manifeste complet : deux vues (déclarative + web), `bridge` borné, configuration |
| `plugins/ui-lab/plugin.py`, `plugins/ui-lab/ui_lab_plugin/{__init__,plugin}.py` | Code du plugin (SDK uniquement) |
| `plugins/ui-lab/ui/{index.html,app.js,app.css}` | Assets web sans dépendance tierce, runtime `__orbit__` du Core, tokens DS |
| `plugins/ui-lab/schemas/config.schema.json`, `assets/i18n/en.json`, `README.md` | Schéma de configuration, catalogue i18n, documentation du plugin |
| `plugins/ui-lab/tests/test_ui_lab.py` | 5 tests : descripteur, Markdown sûr, état, absence de dépendance tierce (T14) + intégration réelle (installation → active → vues → action → config → désactivation) |
| `tests/e2e/test_plugin_view_v2.py` | 4 E2E réels `orbit.view/2` + non-régression v1 sans iframe |
| `tests/e2e/test_plugin_web_ui.py` | 26 E2E réels du mode web, de l'isolation, de l'a11y et de la désactivation |
| `tests/e2e/vendor/axe-core/{axe.min.js,LICENSE,README.md}` | axe-core 4.14.1 (MPL-2.0) utilisé uniquement par les tests E2E a11y |
| `tests/unit/test_web_frame_ancestors.py` | 15 tests : `[server] allowed_frame_ancestors`, `frame-ancestors`, origine de la source CSP |
| `tests/unit/test_host_plugin_content_static.py` | 3 tests statiques du Host (WEB-010) |
| `docs-dev/plugin-ui.md` | Guide développeur des deux modes |
| `prompts/reports/15-11-phase-validation-report.md` | Ce rapport |

### Modifiés

| Fichier | Changement |
|---|---|
| `core/src/orbit/core/config/schema.py` | `[server] allowed_frame_ancestors` (origines http(s) absolues validées, `*` refusé) |
| `core/src/orbit/core/ui/web_assets.py` | `_host_origins` avec origines configurées ; `_asset_origin` (origine de requête validée) ; slash final de la source CSP |
| `core/src/orbit/core/ui/view_actions.py` | `action.invoke` d'une vue web : résolution de l'action enregistrée, sans descriptif |
| `core/src/orbit/core/api/plugin_ui_routes.py` | Transmission de l'origine de requête au service d'assets |
| `core/src/orbit/core/app.py` | Câblage de `allowed_frame_ancestors` au registre de sessions |
| `ui/src/components/plugin-view/PluginWebViewHost.vue` | Ne ré-arme plus le handshake sur le `load` initial quand le pont est déjà connecté |
| `ui/src/components/pages/RouteView.vue` | `:key` sur l'hôte de vue (remontage web → déclaratif) ; recherche du retrait par route |
| `ui/src/stores/navigation.ts` | Mémoire bornée des vues retirées par route (8) + `removedViewFor` |
| `tests/e2e/slice_harness.py` | Installation de plugins supplémentaires (`ui-lab`), attente d'activation, grant `config:write`, `allowed_frame_ancestors` du serveur Vite |
| `tests/unit/test_view_actions.py` | +2 tests : action d'une vue web sans descriptif, permission conservée |
| `ui/tests/plugin-view-lifecycle.spec.ts` | +2 tests : remontage web → déclaratif, retrait multi-vues |
| `docs-dev/README.md` | Index + versions de base (SDK 1.13.0, `orbit.ui` 1.1.0) |
| `prompts/reports/documentation-corrections.md` | Section H étendue de H19..H23 (propositions, non appliquées) |

## 3. Décisions

1. **Plugin de référence in-process, sans privilège.** `ui-lab` utilise exactement le SDK public ; aucune modification du Core pour le faire fonctionner. Il est installé par copie de dossier et validé par le vrai watcher, jamais importé à la main.
2. **Deux vues du même plugin.** `overview` déclarative (v2) et `console` web ; cela prouve la coexistence des modes sans mode mixte par vue (WEB-001).
3. **Actions nommées.** Déclaratif : `handler` du descriptif. Web : nom de l'action enregistrée (pas de descriptif, WEB-002) ; permission de vue, timeout, idempotence et audit inchangés.
4. **Configuration par deux chemins.** Formulaire déclaratif → `ctx.config.save_async` ; pont web → `config.get`/`config.save`. Le grant explicite `config:write:ui-lab` est créé par l'API d'administration dans l'E2E, comme le ferait l'utilisateur.
5. **Vue web sans soumission de formulaire native.** Le sandbox n'accorde pas `allow-forms` : le bouton est `type="button"` et l'envoi passe par le pont (H23).
6. **axe-core vendu dans les tests** (MPL-2.0) plutôt qu'ajouté au graphe de dépendances UI : reproductible hors ligne, aucun impact sur le bundle ni sur le plugin.
7. **Corrections des bugs réels minimals**, chacune couverte par un test et sans élargir une surface de sécurité (détail §4.2).

## 4. Tests exécutés et résultats exacts

### 4.1 Résultats

| Commande | Résultat |
|---|---|
| `uv run pytest plugins/ui-lab/tests -q --no-cov` | **5 passed** |
| `uv run pytest tests/e2e/test_plugin_view_v2.py -q` | **4 passed** |
| `uv run pytest tests/e2e/test_plugin_web_ui.py -q` | **26 passed** (après la correction des bugs ci-dessous) |
| `uv run pytest tests/e2e/test_web_ui_auth.py -q` | **1 passed** |
| `uv run pytest tests/unit/test_web_frame_ancestors.py tests/unit/test_host_plugin_content_static.py tests/unit/test_view_actions.py tests/unit/test_web_assets.py tests/unit/test_plugin_ui_routes.py tests/security/test_web_assets_security.py -q --no-cov` | **155 passed** |
| `cd ui && npm run test` | **58 fichiers, 648 tests passed** |
| `cd ui && npm run typecheck && npm run lint` | OK (0 erreur, 0 avertissement) |
| `scripts/run-tests.sh lint` | OK (`ruff check`, `ruff format --check` : 344 fichiers, mypy : 175 fichiers source) |
| `scripts/run-tests.sh` (suite complète) | **1 956 passed, 4 warnings**, 585,39 s (exit 0) |

Les E2E sont de vrais processus (Core + Vite + Chromium), avec des attentes explicites (jamais de `sleep` arbitraire comme condition) et un arrêt garanti des processus (`finally`).

### 4.2 Instabilités et première exécution complète

La première exécution complète (avant les derniers ajustements de tests) donnait
**1 951 passed, 3 failed** en 658,71 s :

- `tests/unit/test_config_schema.py::test_defaults_mirror_architecture_15_2_1` :
  conséquence réelle du nouveau champ `[server] allowed_frame_ancestors` dans
  l'attendu du test ; l'attendu a été mis à jour (`[]`), le test repasse
  (**16 passed**).
- `tests/e2e/test_settings_page.py::…test_invalid_port_is_blocked_then_a_real_save_requires_a_restart`
  et `tests/e2e/test_tools_page.py::…test_a_stopping_provider_renders_withdrawn_then_leaves_the_catalogue` :
  timeout d'attente du shell de la page sous charge pendant la suite, sans lien
  avec les fichiers modifiés. Rejoués isolément : **1 passed** chacun.

L'exécution finale ci-dessus a été relancée sur l'arbre figé après ces corrections.

### 4.3 Bugs réels trouvés par les E2E et corrigés

| # | Bug | Preuve initiale | Correction | Test de non-régression |
|---|---|---|---|---|
| B1 | La source CSP des assets n'avait pas de slash final : Chromium refusait `…/<ticket>/bridge.js`, `theme.css`, `app.js` (`script-src …/<ticket>` ne correspond qu'à l'URL exacte). | E2E réel : erreurs CSP et handshake expiré. | `core/src/orbit/core/ui/web_assets.py` : base d'assets terminée par `/`. | E2E web (iframe chargée, pont prêt) + tests de sécurité d'assets verts. |
| B2 | Le `load` initial de l'iframe (about:blank puis document réel) ré-armait l'échéance de handshake après un handshake réussi : le port vivant était fermé et la vue échouait 10 s plus tard. | E2E réel : « web runtime did not answer within 10 seconds » alors que `ui.ready` avait répondu. | `PluginWebViewHost.vue` : pas de ré-armement quand `bridge.connected`. | E2E web (toutes les méthodes du pont) + tests jsdom du host. |
| B3 | `action.invoke` d'une vue web était impossible : le dispatcher exigeait un descriptif, et le GET d'un descriptif de vue web est refusé (`view-is-web`). | E2E réel : `VALIDATION_FAILED` sur le bouton d'action. | `view_actions.py` : pour une vue `renderer: web`, l'action est le nom enregistré ; permission/audit identiques. | `tests/unit/test_view_actions.py` (+2) et E2E du bouton. |

Deux défauts UI supplémentaires ont été corrigés parce que l'E2E de désactivation les a révélés (même règle : correction + test) :

| # | Bug | Correction | Test |
|---|---|---|---|
| B4 | En passant d'une vue web à une vue déclarative du même plugin, l'hôte de vue était réutilisé : `onMounted` avait déjà tourné pour la vue web, la vue déclarative restait « Loading view… ». | `:key="view.viewId"` dans `RouteView.vue`. | `plugin-view-lifecycle.spec.ts` (remontage). |
| B5 | À la désactivation d'un plugin à plusieurs vues, la mémoire à un seul emplacement de `lastRemovedView` perdait la route courante : écran CUI-1505 absent, « Page not found » générique. | Mémoire bornée par route (8) + `removedViewFor(route)`. | `plugin-view-lifecycle.spec.ts` (retrait multi-vues). |

## 5. Couverture des besoins Garmin (`next_step.md` §3.1–3.4)

| Besoin | Prompt(s) | Surface livrée | Preuve |
|---|---|---|---|
| §3.1 le clic de bouton ne déclenche rien | 15-06, 15-11 | `ctx.ui.register_action`, `POST …/ui/invoke` (permission sans cache, timeout, idempotence, audit, masquage), `action.invoke` du pont | `plugins/ui-lab` : bouton déclaratif → métrique 1 ; bouton de l'iframe → `status=ok` (E2E) ; `test_view_actions.py` |
| §3.2 publication du descripteur réservée à l'opérateur | 15-07, 15-11 | `ctx.ui.publish_view` (Initialize et Active), révisions Core, reprise à `on_start`, payloads bornés | `ui-lab` publie sans aucun `PUT` ; E2E v2 lit le descriptif ; `test_view_publication.py` |
| §3.3 pas de composant graphique | 15-08, 15-09, 15-11 | `Chart` (line/bar/sparkline, alternative tabulaire), `Metric Card`, `Tabs`, `Columns`, `Markdown`, `partial` | E2E v2 : `.ds-chart`, `.ds-metric__value`, onglets, Markdown sûr ; Vitest DS |
| §3.4 configuration non éditable depuis l'UI | 15-10, 15-11 | `ctx.config.save`, `GET/PUT /api/core/plugins/{id}/config`, formulaire généré, grant `config:write:<id>`, hot reload, pont `config.get/save` | `ui-lab` : formulaire déclaratif et formulaire web écrivent ; config relue par l'API ; E2E v2 et web |

## 6. Matrice des 14 menaces (15-01 §4.9) → tests → verdict

| # | Menace | Test(s) principal(aux) | Verdict |
|---|---|---|---|
| T1 | Lire le DOM, le stockage ou le jeton du Host | E2E `test_host_dom_storage_and_top_location_are_inaccessible`, `test_no_token_in_the_iframe_url_or_dom` ; Vitest `web-bridge.spec.ts` | **Couvert** (SecurityError prouvé dans Chromium ; jeton absent URL/DOM) |
| T2 | Navigation de premier niveau / phishing plein écran | E2E `test_top_navigation_and_popups_are_blocked` ; attributs `sandbox` vérifiés en E2E | **Couvert** (URL Host inchangée) ; spoofing dans le cadre = T3 |
| T3 | UI spoofing | E2E `test_iframe_is_contained_in_the_content_zone`, `test_confirmation_is_rendered_by_the_host` (en-tête Host, badge source, dialogue hors iframe) | **Atténué, résiduel assumé** (non éliminable techniquement) |
| T4 | Clickjacking | E2E `test_iframe_is_contained_in_the_content_zone` (position non `fixed`, largeur bornée) ; `test_web_frame_ancestors.py` (`frame-ancestors`, pas de `*`) | **Couvert côté cadre** |
| T5 | Messages forgés / injection dans le pont | E2E `test_forged_messages_are_ignored` ; Vitest `web-bridge.spec.ts` (source, nonce, enveloppe, doublons) | **Couvert** |
| T6 | Déni de service (boucle, messages géants, flood) | E2E `test_a_message_flood_does_not_hang_the_host` (1 000 messages, hauteur bornée, pont vivant) ; Vitest limites (64 Kio, 32 en attente, débit, 3 violations) | **Couvert pour le protocole** ; CPU du JS non préemptible = limite assumée |
| T7 | Fuite d'événements d'autres plugins | E2E `test_event_subscription_outside_the_plugin_namespace_is_refused` ; Vitest `parseEventPattern` | **Couvert** (namespace propre seulement) |
| T8 | Exfiltration réseau | E2E `test_network_exfiltration_is_blocked_by_csp` ; tests d'en-têtes `test_plugin_ui_routes.py` | **Couvert** (`connect-src 'none'`, fetch rejeté) ; canaux auxiliaires non couverts |
| T9 | Persistance après désactivation | E2E `test_deactivation_replaces_the_view_and_assets_return_404` ; tests de révocation `test_web_assets.py` | **Couvert** |
| T10 | Vol ou abus du ticket | E2E `test_the_ticket_is_asset_only_and_not_an_admin_credential` (401 sur `/api/core`, 404 sous un autre plugin, 200 sur sa vue) ; `test_web_assets_security.py` | **Couvert** |
| T11 | Fuite du ticket dans les logs | E2E : le ticket n'apparaît pas dans `core-e2e.log` ; `test_ticket_is_redacted_from_logs` | **Couvert** |
| T12 | Attaquer l'API d'administration via le ticket ou le pont | E2E `test_the_bridge_cannot_reach_the_admin_api_or_a_foreign_view` (+ 401 du ticket) | **Couvert** |
| T13 | XSS via une chaîne du pont rendue par le Host | E2E `test_plugin_strings_are_rendered_as_text_by_the_host` (charge `<img onerror>`, aucun `img`, `window.__orbitXss` absent) | **Couvert** |
| T14 | Dépendance tierce dans les assets | `plugins/ui-lab/tests/test_ui_lab.py::test_the_web_assets_have_no_third_party_dependency` ; CSP E2E | **Couvert** (aucune URL externe, aucun import) |

## 7. Critères d'acceptation

| # | AC | Verdict | Preuve |
|---|---|---|---|
| 1 | `ui-lab` s'installe, s'active et expose une vue déclarative v2 et une vue web | **PASS** | `plugins/ui-lab/tests` (intégration réelle) ; navigation E2E (`ui-lab.overview` déclarative, `ui-lab.console` web) |
| 2 | Les actions de vue fonctionnent depuis la vue déclarative et depuis l'iframe | **PASS** | E2E v2 (bouton → métrique 1) ; E2E web (`status=ok`, compteur 1) |
| 3 | La configuration se modifie depuis l'UI et le plugin la relit | **PASS** | E2E v2 (formulaire) ; E2E web (`config.save`, descriptif republié avec le nouveau greeting) |
| 4 | Les assets ne sont plus servis après désactivation ; la vue est remplacée | **PASS** | E2E de désactivation (bannière CUI-1505, iframe démontée, asset 404) |
| 5 | Isolation prouvée : pas d'accès au parent, pas de jeton, messages forgés rejetés | **PASS** | `TestIsolation` (T1, T5, T10) |
| 6 | `docs-dev/plugin-ui.md` permet de reproduire les deux modes | **PASS** | Le guide décrit manifeste, descripteur v2, assets, pont, actions, configuration, tests et limites, avec renvoi à `ui-lab` |
| 7 | Toute la suite de tests passe | **PASS** | §4.1 (résultats exacts) |
| 8 | `documentation/` intacte ; aucun commit | **PASS** | `git status documentation/` vide ; aucun commit/push/stash/checkout/reset |

## 8. Limites

- **Événements du pont** : le WebSocket du Host ne diffuse qu'une liste blanche de familles (arch. 17 §1) ; les événements métier `event.*` d'un plugin ne sont donc pas relayés à l'iframe. L'abonnement Python du plugin (preuve : `last_event_counter`) fonctionne ; le service `events` du pont est limité à ce que le Host reçoit. Décision à trancher (H22).
- **T3/T6** : spoofing visuel dans le cadre et boucle CPU du JS non préemptible restent des risques résiduels assumés (15-01 §4.11).
- **axe-core** ne garantit pas la conformité WCAG complète : il détecte une partie des violations ; la revue manuelle (lecteur d'écran, zoom 200/400 %) reste à faire par le commanditaire.
- **`ui-lab` est in-process** : l'assemblage complet d'une action de vue web en subprocess n'est pas couvert par un E2E unique (l'IPC d'actions est couvert par `test_host_agent_ipc.py`).
- Le thème `theme.css` reste statique (Dark Hybrid) ; le thème vivant est appliqué au runtime par le pont.
- Les E2E dépendent de Chromium installé (`~/.cache/ms-playwright`), comme les E2E existants.

## 9. Risques

| Risque | Gravité | Mitigation |
|---|---|---|
| Un futur changement de CSP/iframe recasse le mode web sans être vu | Moyenne | E2E réels + tests de sécurité d'en-têtes dans la suite |
| La triple validation (Core, Host, pont) diverge | Moyenne | La spécification 15-01 fait foi ; tests v1/v2 et E2E |
| Le plugin de référence devient un privilège caché | Moyenne | Aucune modification du Core pour lui ; installation par le pipeline réel ; SDK seul |
| Le test statique du Host donne une fausse assurance | Faible | Il est complémentaire aux E2E d'isolation, pas un substitut |

## 10. Points à décider

1. Valider les cinq propositions documentaires H19..H23 (et les précédentes H1..H18).
2. Trancher la limite du service `events` du pont (H22) : élargir le canal par session filtrée, ou assumer le périmètre actuel.
3. Confirmer la politique `config:write:<plugin-id>` (grant explicite) et l'usage de `[server] allowed_frame_ancestors` pour les UI Host servies depuis une autre origine.
4. Confirmer l'état `DEGRADED` du service d'assets (H18), resté ouvert.
5. Examiner les deux états résiduels T3/T6 et la revue axe manuelle.

## 11. Validation de la phase 15

| Prompt | Sujet | Statut |
|---|---|---|
| 15-01 | Spécification du mode web | VALIDATED |
| 15-02 | Manifeste et SDK d'une vue web | VALIDATED |
| 15-03 | Ticket et service des assets | VALIDATED |
| 15-04 | Hôte UI sandboxé et pont | VALIDATED |
| 15-05 | Services du pont et permissions | VALIDATED |
| 15-06 | Registre d'actions de vue | VALIDATED |
| 15-07 | Publication de vue par le SDK | VALIDATED |
| 15-08 | `orbit.view/2` : schéma et validation | VALIDATED |
| 15-09 | Rendu UI de `orbit.view/2` | VALIDATED |
| 15-10 | Configuration éditable | VALIDATED |
| 15-11 | Plugin de référence, E2E, doc, validation | **VALIDATED (proposé)** |

La phase 15 est close après validation humaine de ce rapport et rejeu de la suite complète par l'orchestrateur.
