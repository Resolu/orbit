# Rapport — 04-11 Page Paramètres

## Statut

**VALIDATED (2026-12-11)** — revue orchestrateur : implémentation relue
(API config/système, writer TOML, page `/settings`, garde de navigation,
extensions DS additives), tests ciblés rejoués indépendamment (12 backend,
74 UI ciblés, 5 E2E réels), `make test` vert côté agent. Lors de la revue, un
test d'intégration `test_runtime_manager_subprocess.py` (rlimit/process group,
sans lien avec 04-11) a échoué une fois sous charge puis est repassé isolément :
flakiness environnementale préexistante, à surveiller. Décisions validées :
formulaires statiques calqués sur le schéma v1, confirmation portée par le
redémarrage + bandeau, 9ᵉ catégorie `about`, extensions DS additives, thème
placeholder UI-DEC-V09.

## Résumé

- **Page `/settings`** complète : navigation secondaire groupée en **Core**
  (Général, Plugins, Logs, Stockage), **UI** (Interface, Notifications,
  Monitoring), **Système** (Système) et **À propos** (À propos), avec
  URL profonde `/settings/<slug>` et neuf catégories rendues.
- **Configuration Core** : lecture via `GET /api/core/config` (valeurs
  effectives + défauts + chemin + liste des champs à redémarrage), formulaire
  validé en ligne (port 1–65535, buffer, rétention, timeout), sauvegarde via
  `PUT /api/core/config` (validation pydantic + écriture TOML atomique côté
  Core, jamais le fichier depuis l'UI). Bandeau « Restart required » après une
  sauvegarde qui l'exige.
- **Préférences UI** séparées de la configuration Core (`LocalPreferenceStore`,
  namespace `orbit.ui`) : langue, densité, toasts (activation, durée, niveau
  minimal), follow logs, virtualisation. La densité est appliquée au shell et
  les préférences de toasts sont consommées par le store de toasts.
- **Système** : environnement en lecture seule (versions Core/SDK, Python,
  OS/architecture, chemins, uptime), redémarrage confirmé (saisie exacte
  `RESTART`) via l'API puis **vrai `os.execv`** côté CLI, vérification des mises
  à jour honnête (`unavailable` en v1).
- **À propos** : identité, versions, liens/mentions. Aucune valeur inventée
  (dépôt/licence explicitement « non configuré »).
- **États** : skeletons, erreur + Retry (y compris erreur réseau réelle en
  E2E), succès par toast, protection du travail non sauvegardé à l'intérieur de
  la page **et à la sortie de `/settings`** (garde de navigation additive).
- **Socle backend 04-11** (déjà présent dans l'arbre, implémenté par
  l'orchestrateur) vérifié : `config/writer.py`, API modèles/service/routes,
  câblage `OrbitApp`/CLI. Cette étape a corrigé deux points de lint et ajouté
  les tests HTTP de contrat.
- **Aucune modification** de `documentation/`, de `prompts/README.md`, des
  fichiers de prompts, du ConfigurationManager 01-04 ou du schéma `OrbitConfig`.

## Fichiers créés / modifiés / supprimés

### Créés — page et logique UI

- `ui/src/components/settings/SettingsPage.vue` — page, nav groupée, garde de
  navigation, états, footer Save/Reset.
- `ui/src/components/settings/GeneralSettings.vue`
- `ui/src/components/settings/PluginsSettings.vue`
- `ui/src/components/settings/LogsSettings.vue`
- `ui/src/components/settings/StorageSettings.vue`
- `ui/src/components/settings/InterfaceSettings.vue`
- `ui/src/components/settings/NotificationsSettings.vue`
- `ui/src/components/settings/MonitoringSettings.vue`
- `ui/src/components/settings/SystemSettings.vue`
- `ui/src/components/settings/AboutSettings.vue`
- `ui/src/components/settings/SettingMeta.vue` — description + défaut + lien doc
  + badge CUI-1404.
- `ui/src/stores/settings.ts` — état de la page (config Core, préférences UI,
  validation, sauvegarde, système, mises à jour, redémarrage, révisions).
- `ui/src/composables/useNumberSetting.ts` — validation numérique en ligne
  bornée (min/max/entier/exclusif) avec resynchronisation load/reset.

### Créés — tests et rapport

- `ui/tests/settings-page.spec.ts` — **27 tests** Vitest.
- `tests/e2e/test_settings_page.py` — **5 tests E2E réels** (Core + Vite +
  Chromium), dont un redémarrage de processus réel.
- `prompts/reports/04-11-settings-page-report.md` — ce rapport.

### Créés — socle backend 04-11 (orchestrateur, vérifié ici)

- `core/src/orbit/core/config/writer.py` — writer TOML déterministe et atomique.
- `tests/unit/test_admin_api_settings.py` — **12 tests** (dont contrat HTTP).

### Modifiés

- `core/src/orbit/core/api/models.py`, `service.py`, `routes.py` — modèles,
  logique et routes de configuration / système / redémarrage / mises à jour.
- `core/src/orbit/core/app.py` — injection du callback de redémarrage.
- `core/src/orbit/core/cli.py` — code de sortie 75 + `_reexec_process()`
  (`os.execv`) ; **correction lint** `RUF100` (noqa inutile retiré).
- `core/src/orbit/core/config/writer.py` — **correction lint** `SIM105`
  (`contextlib.suppress(OSError)`).
- `tests/unit/test_admin_api_settings.py` — ajout des tests HTTP de contrat
  (auth 401, GET, PUT valide/invalide, restart 422/503, check-updates) ;
  reformatage ruff.
- `ui/src/services/settings.ts` — catégorie `about` + groupes de navigation.
- `ui/src/i18n/en.ts` — clés `settings.*` (toutes les sections).
- `ui/src/components/pages/RouteView.vue` — routes `settings` et
  `settings-category` → `SettingsPage`.
- `ui/src/stores/router.ts` — **extension additive** `setGuard()` pour la
  protection CUI-1402 à la sortie de page.
- `ui/src/stores/toasts.ts` — retrait de la constante inutilisée
  `DEFAULT_DURATION` (lint) ; intégration des préférences de toasts conservée.
- `ui/src/components/ds/data/DsBadge.vue` — **extension additive** prop
  `truncate` (défaut `true`, donc zéro régression) pour afficher le libellé
  complet du badge CUI-1404.
- `ui/src/components/ds/feedback/DsErrorState.vue` — **extension additive**
  slot `detail` (message canonique / request-id).
- `ui/src/styles/ds.css` — style `.ds-state__detail` (additif).

### Supprimés

- Aucun.

### Non modifiés (conforme aux contraintes)

- `documentation/**` — intouché (vérifié par `git status`).
- `prompts/README.md` et les fichiers de prompts — non touchés par cette étape
  (les modifications visibles dans l'arbre proviennent des étapes précédentes /
  de l'orchestrateur).
- ConfigurationManager 01-04 et schéma `OrbitConfig` — non modifiés.
- Aucun commit, push, stash, checkout ou reset.

## Mapping critères d'acceptation (AC1–AC10)

| AC | Statut | Preuve |
|---|---|---|
| AC1. `/settings` accessible par navigation et URL directe | **PASS** | Routes `settings` / `settings-category` dans `RouteView.vue` ; E2E ouvre `/settings`, navigue vers `/settings/logs`, puis ouvre directement `/settings/monitoring` et `/settings/about` ; test Vitest vérifie `navigate('/settings/logs')` et `/settings/about`. |
| AC2. Toutes les sections (Core, UI, Système, À propos) implémentées | **PASS** | 9 catégories rendues et groupées ; chaque section a son composant. Test `it.each` Vitest monte les 9 catégories et vérifie un contenu propre à chacune ; E2E vérifie les 9 entrées de nav et les sections Logs/Monitoring/À propos. |
| AC3. Paramètres Core modifiables et validés côté frontend | **PASS** | `useNumberSetting` + `fieldErrors` du store bloquent Save. Vitest : port `0`, `65536`, `abc` → erreur inline + Save désactivé, `updateConfiguration` jamais appelé ; port valide 9123 → PUT, toast succès, valeur persistée. E2E : port `0` bloqué, port valide sauvegardé et vérifié via `GET /api/core/config`. |
| AC4. Préférences UI sauvegardées et appliquées | **PASS** | `writeUiPreferences` (namespace `orbit.ui`), densité appliquée via `shell.setDensity`, toasts filtrés/minutés par `useToastStore`. Vitest : densité compacte + virtualisation persistées (`localStorage` + shell) ; notifications (toasts off, 8 s, min warning) persistées. E2E : densité Compact sauvegardée, `[data-density="compact"]` visible, conservée après reload. |
| AC5. Informations système affichées correctement | **PASS** | `SystemSettings.vue` affiche Core/SDK, Python + implémentation, OS/architecture, home, plugins, config, uptime formaté ; unit `test_system_info_reports_versions_and_directories` ; E2E vérifie « Core version » et « Uptime ». |
| AC6. Actions (redémarrage, mises à jour) avec confirmation | **PASS** | Redémarrage : `DsConfirmationDialog` avec saisie exacte `RESTART` (CONFIRM-002, focus sur Annuler). Vitest : Annuler n'appelle pas l'API, confirmer appelle `restartCore` ; unit : 422 sans confirmation, callback appelé, 503 si non câblé. E2E : dialogue réel, annulation, puis confirmation → **redémarrage réel du processus** et retour du healthcheck. Mises à jour : E2E/Vitest vérifient l'état honnête `unavailable`. |
| AC7. Modifications nécessitant un redémarrage indiquées | **PASS** | `ConfigurationUpdateResponse.restart_required_fields` → bandeau « Restart required » listant les champs (union cumulative des sauvegardes), toast adapté. Vitest : bandeau absent au chargement (la liste GET est statique, pas un redémarrage en attente), présent avec `server.port` après sauvegarde. E2E : bandeau + `server.port` après sauvegarde du port. |
| AC8. États loading/success/error conformes | **PASS** | Loading : skeletons `aria-busy` (test Vitest avec promesse en attente). Succès : toast « Settings saved » (Vitest + E2E). Erreur : `DsErrorState` + Retry (Vitest erreur de chargement, erreur de sauvegarde explicite). E2E : interception réseau `abort` → Error State, puis Retry → formulaire rechargé. |
| AC9. Conformité WCAG 2.2 AA | **PASS (ciblé)** | Hiérarchie de titres, `nav` étiquetée, boutons de catégorie avec `aria-current="page"`, champs étiquetés via DS (`label`, `aria-describedby`, `aria-invalid`), dialogue `role="dialog"` + `aria-modal` + focus initial sur Annuler + piège de focus, focus visible, contrastes via tokens. Pas d'audit axe automatisé dans cette étape (même approche que 04-09/04-10). |
| AC10. Aucune documentation modifiée | **PASS** | `git status --short` ne liste aucun fichier sous `documentation/` ; aucun fichier de `prompts/` modifié par cette étape (hors rapport créé). |

## Commandes exécutées + résultats

### Backend

- `uv run pytest tests/unit/test_admin_api_settings.py -q --no-cov`
  → **12 passed** en 0,47 s.
- `uv run ruff check core/src sdk/src tests`
  → **All checks passed**.
- `uv run ruff format --check core/src sdk/src tests`
  → **214 files already formatted**.
- `uv run mypy`
  → **Success: no issues found in 123 source files**.

### Frontend

- `cd ui && npm run typecheck` → **OK**.
- `cd ui && npm run lint` → **OK** (`--max-warnings 0`).
- `npx vitest run tests/settings-page.spec.ts tests/navigation.spec.ts`
  → **57 passed** (27 + 30).
- `npm run test` → **303 passed** (31 fichiers), 39,09 s.

### E2E (réel)

- `uv run pytest tests/e2e/test_settings_page.py --no-cov -q`
  → **5 passed** en 17,44 s.
- Couverture : chargement + navigation + URL directe ; validation port +
  sauvegarde réelle + bandeau redémarrage + restauration ; préférences UI
  persistées après reload ; erreur réseau + Retry ; redémarrage réel avec
  confirmation puis retour du Core.

### Suite complète

- `make test` → **1125 passed** en 329,95 s
  (ruff check + ruff format --check + mypy + pytest avec E2E).

## Détails d'implémentation / décisions

- **Contrat API** : `GET /api/core/config` renvoie `{config, defaults,
  config_path, schema_version, restart_required_fields}` ; `PUT` prend
  `{config}` et renvoie `{config, changed, restart_required,
  restart_required_fields, config_path}` ; `POST /api/core/system/restart`
  prend `{confirmed}` ; `POST /api/core/system/check-updates` renvoie
  `status: "unavailable"` en v1.
- **Validation** : les bornes UI reprennent le schéma (`server.port` 1–65535,
  `plugins.stop_timeout_seconds` > 0 ≤ 3600, `events.subscriber_buffer`
  1–1 000 000, `logs.retention_days` 1–3650). Le Core revalide de toute façon
  (pydantic) et conserve l'ancienne configuration en cas d'échec (CFG-002).
- **Aucun accès direct au TOML** : l'UI ne lit ni n'écrit
  `config/orbit.toml` ; tout passe par l'API (writer atomique côté Core).
- **Liste `restart_required_fields`** : la valeur du GET est une liste
  statique de champs consommés à la construction, pas un redémarrage en
  attente ; elle n'est donc **pas** affichée comme tel. Après sauvegarde, le
  bandeau n'affiche que les champs effectivement modifiés (union cumulative).
- **Redémarrage** : `POST /api/core/system/restart` → `OrbitApp.request_restart`
  (événement après 0,5 s) → `_run_core` retourne le code 75 → `_cmd_start`
  appelle `_reexec_process()` (`os.execv`, même PID / port / token). Si aucun
  callback n'est câblé (embedding), l'API renvoie 503 et le bouton UI est
  désactivé avec explication.
- **Protection CUI-1402** : garde interne à la page (changement de catégorie
  ou d'URL `/settings/<slug>`) + garde de navigation additive du router pour
  quitter `/settings` (sidebar, palette, liens) ; confirmation avant abandon.
- **Séparation Core / UI** : la configuration Core et les préférences UI ont
  deux brouillons, deux boutons Save et deux périmètres ; les préférences ne
  quittent jamais le navigateur.
- **CUI-1405** : la catégorie Plugins ne montre que les réglages globaux et
  liste les plugins avec overrides avec un lien vers leur page ; aucun réglage
  propre à un plugin n'est rendu ici.
- **Extensions DS additives uniquement** : `DsBadge.truncate` (défaut inchangé),
  slot `detail` de `DsErrorState` (absent = rendu identique), `router.setGuard`
  (aucune garde par défaut). Tests DS et navigation existants verts.

## Risques / limites

- **CUI-1401 « formulaire généré du schéma »** : les formulaires sont
  **calqués** sur le schéma 01-04 et alimentés par `config`/`defaults` du GET,
  mais il n'existe pas encore de générateur dynamique générique côté UI. Le
  schéma v1 étant fixe, le comportement est correct ; une évolution du schéma
  nécessitera d'adapter les composants. **Point de décision orchestrateur.**
- **Taille max des logs** : absente du schéma 01-04 ; aucun contrôle factice
  n'est affiché, un message explicite indique la limite (rotation interne).
- **Monitoring** : intervalle/seuils/politique d'alerte absents du schéma v1 →
  état vide honnête, pas de formulaire inopérant.
- **Thème** : placeholder explicite, aucun sélecteur (UI-DEC-V09) ; le thème
  clair reste post-v1.
- **Langue** : l'anglais est la seule langue disponible (I18N-001) ; le select
  n'expose qu'une option.
- **Redémarrage en attente après reload** : le Core ne distingue pas la
  configuration écrite de la configuration réellement appliquée par les
  composants déjà construits ; après un rechargement navigateur, le bandeau
  « Restart required » disparaît (la sauvegarde reste dans le fichier). Limite
  documentée, à lever si le Core expose un état « dirty runtime ».
- **Confirmation avant sauvegarde** : les changements Core impactants ne
  déclenchent pas de dialogue **avant** l'écriture ; la confirmation explicite
  est portée par l'action de redémarrage (saisie `RESTART`) et par le bandeau
  post-sauvegarde. Choix à valider par l'orchestrateur (ajout d'une
  confirmation pré-save possible).
- **Garde navigateur** : la garde couvre la navigation interne (`navigate` /
  `setPath`). Un `popstate` quittant `/settings` avec des modifications n'est
  pas intercepté (le retour arrière au sein de `/settings` l'est via le watch
  d'URL). Limite connue du router maison.
- **Préférences UI** : `localStorage`, donc liées au navigateur (acceptable
  mono-utilisateur v1) ; non synchronisées entre navigateurs.
- **A11y** : structure/labels/focus conformes et vérifiés par les tests, mais
  pas d'audit axe automatisé (même périmètre que les étapes précédentes).
- **Screenshots** : non jointes (environnement texte) ; les sections et états
  sont couverts par Vitest + E2E, comme pour 04-09/04-10.

## Décisions demandées à l'orchestrateur

1. **CUI-1401** : accepter des formulaires statiques calqués sur le schéma v1
   (état actuel) ou exiger un générateur dynamique dès cette étape ?
2. **Confirmation pré-save** : conserver la confirmation au redémarrage +
   bandeau, ou ajouter un dialogue avant toute sauvegarde impactante ?
3. **Catégorie `about`** : validation de l'ajout d'une 9ᵉ catégorie « À
   propos » (le prompt la demande ; la liste initiale du socle en comptait 8).
4. **Extensions DS** : valider `DsBadge.truncate`, le slot `detail` de
   `DsErrorState` et `router.setGuard` comme extensions additives autorisées.
5. **Placeholder thème** : valider le maintien du placeholder UI-DEC-V09 sans
   sélecteur.

## Confirmation contraintes

- Aucune modification dans `documentation/`.
- Aucun commit, push, stash, checkout ou reset effectué.
- ConfigurationManager 01-04 et schéma `OrbitConfig` non modifiés.
- `prompts/README.md` et fichiers de prompts non modifiés par cette étape.
- Seules extensions DS additives et rétro-compatibles ; suites DS/navigation
  existantes vertes.
- Aucun secret exposé : le schéma n'a pas de section secrète et un payload
  contenant `secrets` est refusé (test unitaire).
