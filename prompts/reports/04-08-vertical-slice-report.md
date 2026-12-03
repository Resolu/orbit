# Compte rendu — Prompt 04-08 · Vertical slice : validation de bout en bout (jalon de sortie de phase 04)

**Date** : 2026-12-03 · **Prompt** : `prompts/04-core-ui/04-08-vertical-slice.md` · **Statut proposé : VALIDATED** *(sous réserve de la revue humaine — le tableau de statuts de `prompts/README.md` §7 n'est volontairement pas mis à jour : la règle « un prompt ne passe à VALIDATED qu'après revue humaine explicite » s'applique au jalon de sortie de phase)*

---

## 1. Résumé

La vertical slice est **démontrée de bout en bout** contre de vrais processus :
un Core Orbit réel (sous-processus `orbit.core.cli start`) et l'UI Host réel
(serveur dev Vite piloté par un Chromium Playwright). Le parcours de référence
de `prompts/README.md` §6 passe intégralement :

- démonstration scriptée rejouable en **une commande** (`make demo-slice`) ;
- **20 tests E2E** (16 pour le parcours + 4 cas d'échec §8) **verts** ;
- règles **LC-007**, **LC-008**, **CUI-504/CUI-1505** vérifiées avec preuve
  (état du registre après un vrai redémarrage, données présentes, navigation
  mise à jour en direct) ;
- checklist **V-01..V-37** verte sur les écrans de la slice (2 SHOULD
  justifiés, §7) ;
- procédure de validation manuelle écrite
  (`prompts/reports/04-08-manual-validation-procedure.md`).

Sept écarts ont été constatés et **corrigés dans le périmètre des phases
01–04** (§8) : aucun ne contourne une règle, aucun ne pré-implémente les
phases 05+. Aucune décision VALIDATED n'est remise en cause.

## 2. Prérequis (§3 du prompt)

| Prérequis | État |
|---|---|
| 00-01..00-03, 01-01..01-06, 02-01..02-06, 03-01..03-05, 04-01..04-07 VALIDATED | ✓ (tableau §7 de `prompts/README.md`) |
| Bootstrap, config, logs/erreurs, bus, stockage | ✓ |
| Manifeste/registre/loader/lifecycle/watcher + PluginManager | ✓ |
| SDK + UiBridge/`ctx.ui` + `hello-world` (03-03) | ✓ (aucune retouche du plugin au-delà de l'écart n° 3, §8) |
| UI Host + tokens + composants + navigation + API admin + WS | ✓ |
| Dépôt propre au début de l'étape (HEAD `94080a5`, 04-07) | ✓ |
| Playwright (framework de pilotage navigateur de 00-02) | ✓ ajouté au groupe dev (`pytest-playwright`, Chromium téléchargé) — écart n° 7 |

Aucun prérequis manquant.

## 3. Fichiers créés / modifiés

**Créés**

| Fichier | Rôle |
|---|---|
| `scripts/demo_vertical_slice.py` | Scénario de démonstration scripté (§5.1), rejouable : `make demo-slice` |
| `tests/e2e/slice_harness.py` | Harness E2E de la slice : Core sous-processus réel, serveur Vite réel, publication du descriptif opérateur, helpers d'attente d'état |
| `tests/e2e/test_vertical_slice_journey.py` | 16 tests E2E du parcours de référence + retrait en direct (second acteur) |
| `tests/e2e/test_vertical_slice_failures.py` | 4 tests E2E des cas d'échec du §8 du prompt |
| `tests/unit/test_admin_api_navigation.py` | 3 tests unitaires du snapshot de navigation (écart n° 2) |
| `ui/tests/view-descriptors.spec.ts` | 3 tests unitaires du mapping d'URL descriptif (écart n° 5) |
| `prompts/reports/04-08-manual-validation-procedure.md` | Procédure de validation manuelle (§5.3 du prompt) |
| `prompts/reports/04-08-vertical-slice-report.md` | Le présent compte rendu |

**Modifiés**

| Fichier | Objet |
|---|---|
| `core/src/orbit/core/api/models.py` | `NavigationSnapshotResponse` (écart n° 2) |
| `core/src/orbit/core/api/service.py` | `navigation_snapshot()` — projection registre + UiBridge (écart n° 2) |
| `core/src/orbit/core/api/routes.py` | `GET /api/core/navigation` protégé par le jeton loopback (écart n° 2) |
| `ui/src/components/AppShell.vue` | Hydratation du registre de navigation par snapshot avant l'abonnement live (écart n° 2) + correctif du fetcher injecté (écart n° 4) |
| `ui/src/stores/navigation.ts` | `hydrate(views, states)` — réconciliation du registre (écart n° 2) |
| `ui/src/types/core-api.ts`, `ui/src/services/core-api.ts` | Type `NavigationSnapshot` + `getNavigationSnapshot()` (écart n° 2) |
| `ui/src/services/view-descriptors.ts` | `toLocalViewId()` — l'URL du descriptif porte l'id de vue **local** (écart n° 5) |
| `ui/src/components/pages/RouteView.vue` | Écran de remplacement pour une route directe non résolue d'un plugin non actif (CUI-1505 / UI 15 §5, écart n° 6) |
| `ui/vite.config.ts` | Proxy dev : injection du jeton loopback (écart n° 1) + échec réseau préservé quand le Core est arrêté (écart n° 8) |
| `examples/hello-world/assets/i18n/en.json` | Clés i18n `view.main.*` / `state.running` attendues par le descriptif de référence (écart n° 3) |
| `tests/e2e/test_vertical_slice_journey.py` | Assertions robustes aux rendus asynchrones (Shadow DOM) — fichier créé |
| `pyproject.toml`, `uv.lock` | `pytest-playwright` ajouté au groupe dev (écart n° 7) |
| `Makefile` | Cible `demo-slice` |

**Non modifiés** : `documentation/` (intégralement), `prompts/` hors rapports,
le SDK, le lifecycle, `examples/hello-world` hors le fichier i18n listé.

## 4. Parcours de référence — résultat détaillé de chaque étape

Transcript réel de `make demo-slice` (home temporaire affiché en fin) :

```text
[1/8] Démarrage — le Core démarre, composants initialisés
    ✓ GET /api/core/health: running
    ✓ composants: configuration_manager=running, core-admin-api=running,
      event_bus=running, http-server=running, installation-watcher=running,
      lifecycle-manager=running, logging=running, plugin-loader=running,
      plugin-manager=running, plugin-registry=running, runtime-manager=running,
      storage=running, view-descriptors=running
    ✓ plugins découverts: 1

[2/8] Découverte — hello-world découvert, manifeste validé, enregistré
    ✓ inventaire des plugins: hello-world=active
    ✓ dossier découvert via ORBIT_PLUGINS_DIR: /tmp/…/orbit-home/plugins/hello-world

[3/8] Chargement — on_initialize/on_start exécutés, état suivi (LC-004)
    ✓ état du registre: active
    ✓ données écrites au Start (LC-008): data_dir_exists=True, size_bytes=12288

[4/8] Intégration UI — la page apparaît dans la navigation
    (publication du descriptif opérateur 03-06 §5.2, démarrage Vite)

[5/8] Page visible — sidebar, palette (CUI-308) et rendu de la vue
    ✓ sidebar PLUGINS: Hello World
    ✓ palette (Ctrl+K): True
    ✓ page du plugin rendue (Shadow DOM): Hello from Orbit!

[6/8] Désactivation & retrait en direct (CUI-504/CUI-1505)
    ✓ état après désactivation: disabled
    ✓ bandeau de retrait en direct: Hello World was deactivated: this view is
      no longer available
    ✓ sidebar sans la page (CUI-504): (vide)

[7/8] Redémarrage — vrai redémarrage du processus Core
    ✓ état persisté après redémarrage (LC-007): disabled
    ✓ données conservées (LC-008): data_dir_exists=True, size_bytes=12288
    ✓ aucune vue fantôme: views=[], plugins={'hello-world': 'disabled'}

[8/8] État conservé — réactivation possible (activation ≠ installation)
    ✓ état après réactivation: active

Parcours de référence : OK — les 8 étapes sont passées.
```

Chaque étape de §5.1 du prompt correspond à au moins un test E2E (§5) — aucun
trou non documenté : ce que l'E2E ne juge pas (appréciation visuelle) est
couvert point par point par la procédure manuelle (§6 de celle-ci).

## 5. Sortie des tests E2E et des gates qualité

### 5.1 E2E slice (tous verts)

```
uv run pytest tests/e2e/test_vertical_slice_journey.py tests/e2e/test_vertical_slice_failures.py -q
→ 20 passed
```

- `TestJourneyStep1Demarrage` : health 200 + composants running ; shell UI rendu.
- `TestJourneyStep2Decouverte` : hello-world `active` ; manifeste corrompu →
  `InstalledInvalid` avec cause, jamais activé.
- `TestJourneyStep3Chargement` : transitions Loading → Starting → Active
  publiées et persistées (LC-004).
- `TestJourneyStep4IntegrationUi` : vue sous PLUGINS, indexée dans la palette,
  rendu du descriptif dans le Shadow DOM (`Hello from Orbit!`,
  `Activations 1`, pas d'Error Boundary).
- `TestJourneyStep5Desactivation` : deactivate depuis le détail (202, état
  `disabled`), page retirée de la sidebar **et** de la palette en direct,
  route directe → écran de remplacement (CUI-1505, pas « Page not found »).
- `TestLiveRemovalSecondActor` : réactivation puis **désactivation par l'API
  pendant que le navigateur consulte la page** → bandeau + redirection
  proposée, shell interactif, sidebar purgée (CUI-504/CUI-1505, second acteur).
- `TestJourneyStep6Redemarrage` : **vrai redémarrage du processus** → `disabled`
  persisté (LC-007), données conservées (LC-008), aucune vue fantôme
  (`GET /api/core/navigation` → `views: []`), réactivation possible.
- `TestRestartWhileDisabled` : redémarrage pendant `Disabled` → aucun auto-start.
- `TestUninstallThenFolderRestored` : uninstall → `absent`/`uninstalled_data`
  (LC-008), dossier recréé par un second acteur → watcher revalide → `active`,
  données ré-associées.
- `TestSlowOnStop` : plugin `slow-stop` (`on_stop` dormant, override
  `stop_timeout_seconds = 1.0`) → désactivation : timeout, **arrêt forcé
  journalisé**, état stable, Core `running`, réactivation possible (LC-003).
- `TestCoreApiLoss` : Core arrêté pendant la consultation → rechargement →
  bandeau « Offline — showing cached data » ; redémarrage → bandeau disparu.

### 5.2 Gates qualité (commandes et résultats)

| Commande | Résultat |
|---|---|
| `uv run pytest` (suite complète) | **915 passed** (baseline 04-07 : 892 — +23 : 20 E2E slice + 3 unitaires snapshot navigation) |
| `uv run ruff check core/src sdk/src tests scripts` | All checks passed |
| `uv run ruff format --check core/src sdk/src tests scripts` | 177 files already formatted |
| `uv run mypy` | Success: no issues found in 108 source files |
| `ui: vitest run` | **245 passed** (27 fichiers — baseline 236) |
| `ui: vue-tsc --noEmit` | 0 erreur |
| `ui: eslint src tests` | 0 erreur |
| `ui: prettier --check src tests` | All matched files use Prettier code style |

## 6. Règles clés — preuves

- **LC-007 (désactivation persistée, activation ≠ installation)** — après un
  vrai redémarrage du processus Core (SIGTERM + nouveau processus,
  `tests/e2e/test_vertical_slice_journey.py::TestJourneyStep6Redemarrage` et
  `TestRestartWhileDisabled`), le registre reporte `disabled` alors que le
  dossier du plugin est toujours présent ; `GET /api/core/navigation` renvoie
  `views: []` / `plugins: {'hello-world': 'disabled'}` (aucune vue fantôme) ;
  la réactivation ultérieure repasse `active` et ré-associe les données.
- **LC-008 (données conservées)** — la zone Données du détail rapporte
  `data_dir_exists: true` et une taille non nulle après désactivation, après
  désinstallation (sans purge) et après redémarrage
  (`test_plugin_data_survive_the_restart`,
  `test_folder_restored_rebuilds_and_keeps_data`).
- **CUI-504/CUI-1505 (retrait en direct)** — la désactivation est émise par un
  **second acteur** (appel API hors navigateur) pendant que le navigateur
  consulte la page : contenu remplacé par le bandeau + écran de remplacement,
  sidebar et index de palette purgés en direct, shell interactif, redirection
  fonctionnelle. Une route demandée directement alors que le plugin n'est pas
  actif affiche l'écran de remplacement documenté (UI 15 §5) et non
  « Page not found » (écart n° 6).

## 7. Checklist V-01..V-37 (écrans de la slice)

Vérification par lecture du rendu (E2E) + suites automatisées dédiées +
procédure manuelle (§6 de `04-08-manual-validation-procedure.md`). Aucun
échec MUST ; les 2 SHOULD sont justifiés ci-dessous.

| Point | Niveau | Verdict | Preuve |
|---|---|---|---|
| V-01 couleurs hors tokens | MUST | ✓ | aucun hex/rgb en dur dans les écrans de la slice ; tokens sémantiques uniquement (lecture des sources 04-02..04-07) |
| V-02 échelle typographique | MUST | ✓ | idem — classes DS exclusives |
| V-03 échelle space.* | MUST | ✓ | idem |
| V-04 rayons radius.* | MUST | ✓ | idem |
| V-05 catalogue de composants | MUST | ✓ | les écrans n'utilisent que les composants 04-02 (+ hôte) |
| V-06 un seul accent, pas de double primaire | MUST | ✓ | E2E + rendu (détail, page plugin) |
| V-07 ombres/bordures par niveau | MUST | ✓ | idem |
| V-08 imbrication ≤ 2 surfaces | MUST | ✓ | détail plugin |
| V-09 icônes Lucide uniquement | MUST | ✓ | icône `bot` résolue contre le dictionnaire ; pas d'emoji |
| V-10 hiérarchie typographique | MUST | ✓ | dashboard, page plugin |
| V-11 8 états d'interface | MUST | ✓ | loading/empty/error/success/offline exercés en E2E (offline §5.1) ; disabled/read-only/partial via composants DS + détail |
| V-12 feedback ≤ 200 ms | MUST | ✓ | transitions d'action immédiates (activating/deactivating) observées en E2E |
| V-13 confirmations avec nom de l'objet | MUST | ✓ | uninstall/purge exigent l'id (04-06, tests `plugin-detail.spec.ts`) |
| V-14 contexte de navigation préservé | MUST | ✓ | E2E palette → vue → retour ; scroll persisté (04-03) |
| V-15 pas d'erreur technique brute | MUST | ✓ | écrans de remplacement / Error Boundary typés et localisés (E2E step 5 + LiveRemoval) |
| V-16 pas de modale informative | MUST | ✓ | seule la confirmation (PLUGIN-API-006) existe |
| V-17 raccourcis déclarés | MUST | ✓ | Ctrl+K (E2E), aide `?` (KeyboardHelp) |
| V-18 données partielles affichées | MUST | ✓ | dashboard (partiel signalé, 04-05) |
| V-19 pas de style global hors DS | MUST | ✓ | `plugin-view-isolation.spec.ts` (aucune injection hors Shadow root) |
| V-20 dimensions layout.* | MUST | ✓ | sources 04-02..04-07 |
| V-21 compact/regular/wide, 1024 px | MUST | ✓ | `responsive.spec.ts` (3 régimes + invite < 1024×720) |
| V-22 tableaux sans scroll horizontal | MUST | ✓ | `plugins.spec.ts` (colonnes primary/secondary) |
| V-23 animations ≤ 320 ms, propriétés animables | MUST | ✓ | patrons nommés du DS (04-02) |
| V-24 z-index des couches nommées | MUST | ✓ | palette/toasts via z.* (04-02/04-03) |
| V-25 listes temps réel (SHOULD) | SHOULD | ✓ justifié | le live feed n'anime que les nouveaux éléments (`dashboard.spec.ts`) ; reconfirmation visuelle demandée au validateur (procédure §6) |
| V-26 contrastes | MUST | ✓ | `a11y.spec.ts` (minima 4.5:1 / 3:1 sur les tokens) |
| V-27 clavier, focus, Escape en cascade | MUST | ✓ | `a11y.spec.ts` + E2E palette (Escape) |
| V-28 noms accessibles | MUST | ✓ | `a11y.spec.ts` (landmarks nommés, focus ring) |
| V-29 aria-live | MUST | ✓ | bandeau de retrait en direct (`role="status" aria-live="polite"`) — observé en E2E LiveRemoval |
| V-30 prefers-reduced-motion | MUST | ✓ | `a11y.spec.ts` (émulation media query) |
| V-31 labels permanents | MUST | ✓ | dialogue d'installation (04-06) |
| V-32 plugin via l'API de design | MUST | ✓ | rendu **déclaratif** par le Host (DEC-T10) : aucune définition locale de couleur/typo/spacing possible dans le format `orbit.view/1` |
| V-33 pas de duplication de Core Component | MUST | ✓ | le descriptif référence des composants fermés du catalogue |
| V-34 styles isolés | MUST | ✓ | `plugin-view-isolation.spec.ts` (Shadow DOM, aucune fuite, nettoyage au unmount) |
| V-35 états via Status Indicator | MUST | ✓ | la page plugin rend l'indicateur `state.running` (E2E) |
| V-36 routes/navigation déclarées au manifeste | MUST | ✓ | CUI-1501/1503 : validation manifeste ↔ inscription (02-x/03-02) |
| V-37 icônes déclarées, pas de collision (SHOULD) | SHOULD | ✓ justifié | `bot` déclarée dans le manifeste et résolue ; aucune autre icône de même sens dans la slice |

## 8. Écarts constatés et corrigés (périmètre phases 01–04)

Tous corrigés, testés, et couverts par les gates. Aucun ne masque un état ni
ne court-circuite le lifecycle.

1. **L'UI n'envoyait aucun jeton** — le Core refuse toute requête non
   authentifiée (API-AUTH-001, 04-04), l'UI Host n'a pas encore de surface
   d'authentification (OQ-05) : sans correctif, aucune page ne pouvait
   s'afficher. Correction **dev-only** : le proxy Vite lit
   `<ORBIT_HOME>/state/loopback-token` et estampe `Authorization: Bearer` sur
   les requêtes HTTP et WebSocket proxifiées (`ui/vite.config.ts`). Le bundle
   ne contient jamais le jeton ; le Core reste intrinsèquement strict.
2. **Hydratation de la navigation (réconciliation par GET, DEC-T13)** — la
   nav UI n'était alimentée que par les événements WS : un client ouvert
   après l'enregistrement des vues ne voyait jamais les pages plugins.
   Ajout de `GET /api/core/navigation` (Core, protégé par le jeton,
   projection registre + UiBridge, jamais d'état miroir) et hydratation du
   store avant l'abonnement live (`AppShell.vue`, `navigation.hydrate`). Le
   snapshot ne crée pas de polling : un GET au montage, puis le live.
3. **Clés i18n manquantes du descriptif de référence** — le descriptif de
   `view-descriptor-spec.md` §8.1 référence `view.main.*` / `state.running`
   que le hello-world livré (03-03) n'avait pas. `en.json` enrichi (données
   uniquement, aucun code). Le descriptif lui-même reste publié par
   l'opérateur/harness via le PUT documenté 03-06 §5.2 : le SDK v1 n'expose
   pas la publication (arrive avec les phases 05/07) — le bouton
   refresh/action invoke du §8.1 est omis pour la même raison (échec fermé
   documenté).
4. **Fetcher de snapshot injecté mal construit** — `createCoreSnapshotFetcher`
   passait `globalThis.fetch` **non lié** ; le client l'invoque comme méthode
   (`this.fetchImpl(…)`) et un fetch natif appelé avec un autre `this` lève
   « Illegal invocation » — silencieusement avalé par le catch best-effort :
   l'hydratation ne se produisait jamais en navigateur réel (visible seulement
   en E2E, les tests unitaires injectent des doubles). Correction : le client
   par défaut lie `fetch` lui-même ; seule l'injection de test est
   transmise (`AppShell.vue`).
5. **URL du descriptif : id de vue local vs qualifié** — le Core sert
   `GET /api/plugins/{id}/ui/views/{view_id}/descriptor` avec l'id **local**
   dans l'URL et une clé de registre qualifiée `<plugin>.<view>`
   (contrat documenté de `plugin_ui_routes.py`, validé en 04-07) ; l'UI
   construisait l'URL avec l'id qualifié → 404 systématique du rendu de vue.
   Correction côté UI (`toLocalViewId`, `view-descriptors.ts`) + 3 tests
   unitaires qui épinglent le mapping. Aucun changement de contrat.
6. **Écran de remplacement sur route directe (CUI-1505 / UI 15 §5)** — une
   route de l'espace `/plugins/<id>/…` demandée alors que le plugin n'est pas
   actif tombait sur « Page not found ». Correction : `RouteView` affiche le
   bandeau + l'écran de remplacement quand la route est non résolue **et** le
   plugin connu non actif ; un plugin actif avec une vue inexistante ou un
   plugin inconnu conservent le « Page not found » générique. + 2 tests
   unitaires.
7. **Outils de test** — `pytest-playwright` ajouté au groupe dev (le pilotage
   navigateur est prévu par 00-02) ; harness E2E placé dans
   `tests/e2e/slice_harness.py` (module dédié, les fixtures vivant dans les
   fichiers de tests) pour ne pas masquer le module `conftest` de `tests/`
   utilisé par les suites 02-06 existantes.

Correction additionnelle liée (même fichier, même objet « outil de dev ») :
le proxy Vite détruit le socket en cas d'erreur proxy (écart n° 8) afin que
« Core arrêté » soit vu par l'UI comme une perte réseau (bandeau offline,
UI 02 §2.1) et non comme une réponse invalide — conformément au comportement
de production où l'Host est servi par le Core lui-même.

## 9. Ce que la slice ne couvre PAS (aucune conclusion excessive)

- **Permissions** (phase 05) : aucun grant, aucun écran de permissions.
- **Outils / MCP / API gateway des plugins** (phases 06/07/08) : aucune
  capacité exposée au-delà de la vue ; `POST …/ui/invoke` reste un échec
  fermé documenté.
- **Notifications** (phase 09) : pas de centre de notifications branché.
- **Monitoring** (phase 10) : la santé se limite au snapshot de 04-04.
- **Sauvegarde des données** (Backup désactivé + tooltip « Phase 05 », 04-06).
- **Authentification de l'UI** (OQ-05) : le jeton est injecté par l'outillage
  de développement uniquement.
- La démonstration utilise un **plugin unique** (`hello-world`) et un
  descriptif publié par l'opérateur ; le multi-plugin, la publication par le
  plugin lui-même et les actions `invoke` sont des phases ultérieures.

## 10. Risques et points de vigilance restants

- La validation **humaine** de la procédure manuelle (lecture visuelle des
  écrans, V-01..V-37) reste à effectuer — c'est le verrou du statut VALIDATED.
- L'hydratation de navigation est un GET unique au montage : entre le montage
  et la réponse, la sidebar peut être momentanément vide (couvert ensuite par
  le live WS) ; comportement conforme à DEC-T13, à surveiller si des écrans
  futurs supposent une nav déjà peuplée.
- L'écran de remplacement s'appuie sur l'état du registre projeté par le
  snapshot/événements ; un lien direct vers un plugin totalement inconnu
  (jamais vu par ce client) affiche « Page not found » — choix assumé
  (ne pas masquer une erreur d'adresse derrière un message « disabled »).
- Le harness E2E démarre Vite en mode dev : les temps de transform Vite
  rendent les premiers rendus plus lents qu'un build de production ; les
  assertions E2E utilisent des attentes explicites (jamais de sleep fixe
  pour le rendu).

## 11. Décisions à arbitrer (aucune bloquante)

1. Publication du descriptif par l'opérateur/harness en v1 (PUT 03-06 §5.2) —
   la publication par le plugin lui-même arrive avec le SDK des phases 05/07 ;
   à confirmer que ce report est acceptable pour le jalon (le §7 de
   `view-descriptor-spec.md` décrit la cible finale).
2. Le message du bandeau de retrait en direct (« … was deactivated: this view
   is no longer available ») reprend le libellé 04-07 ; la procédure manuelle
   le donne comme attendu. Si une formulation différente est préférée
   (« has been disabled »), c'est un changement d'i18n mineur, sans contrat.

## 12. Critères d'acceptation (§9 du prompt)

| # | Critère | Preuve |
|---|---|---|
| 1 | Parcours §5.1 intégralement démontré (scripté + E2E verts) | §4 (transcript) + §5.1 (20 passed) |
| 2 | Chaque étape = test automatisé OU point de procédure manuelle | §5.1 + procédure §1–§6 |
| 3 | LC-007/LC-008/CUI-504 vérifiées avec preuve | §6 |
| 4 | Checklist V-01..V-37 verte (SHOULD justifiés) | §7 |
| 5 | Démonstration rejouable en une commande documentée | `make demo-slice` (§4) |
| 6 | Écarts corrigés listés et justifiés ; aucune décision VALIDATED remise en cause | §8 |
| 7 | Aucune documentation ni fichier hors périmètre modifié | §3 (liste exhaustive), `git status` |

---

**Vibe s'arrête ici et attend la validation humaine.** Aucun prompt ultérieur
(phases 05+) ne doit être exécuté avant cette validation.
