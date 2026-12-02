# Compte rendu — Prompt 04-06 · Pages de gestion des plugins (liste et détail)

**Date** : 2026-12-02 · **Prompt** : `prompts/04-core-ui/04-06-plugins-pages.md` · **Statut proposé : PARTIAL**

---

## 1. Résumé

Les pages `/plugins` (liste) et `/plugins/{id}` (détail) sont implémentées conformément à `documentation/ui/05-plugins.md` (§1, §2, §3, §4, §6), consomment exclusivement l'API d'administration de 04-04 (aucun accès direct aux composants du Core, ARCH-001), et remplacent les placeholders de 04-03 dans `RouteView.vue`.

Pour atteindre les critères d'acceptation, l'API de 04-04 a dû être **étendue** (corrections justifiées autorisées par la règle « Toute modification imprévue de 04-01..04-05 ou de l'API de 04-04 : expliquer pourquoi… ») :

1. `POST /api/core/plugins/{id}/resume` — requis par UI 05 §2.2 (« Reprendre ») ; le `LifecycleManager` implémente déjà `_resume` (PAUSED → ACTIVE) mais la facade/plugin manager ne l'exposait pas.
2. `POST /api/core/plugins/{id}/purge-data` — la purge autonome des données (sans désinstallation) exigée par CUI-509/CONFIRM-002 existait dans le pipeline (`purge_data`) mais n'était pas exposée ; sans elle, la seule voie UI aurait été un uninstall+purge (désinstallation non souhaitée).
3. `POST /api/core/plugins/install/preflight` + `POST /api/core/plugins/install` — le point d'extension SEC-005 était explicitement réservé à la phase 04 (docstring `pipeline._block_on_dependencies`) ; sans ces endpoints, aucun critère « dialogue d'installation » (CUI-505/506, RT-005) n'était atteignable.
4. Métadonnées de manifeste dans `GET /plugins/{id}` (`manifest` : description, auteur, licence, homepage, mode, contraintes orbit/sdk, capacités, permissions/outils recommandés, `config_schema_path`) — requises par CUI-507/508 ; le contrat 04-04 ne les projetait pas.

Le statut **PARTIAL** (et non VALIDATED) tient aux restes listés en §5, tous liés à des sources non disponibles en l'état du contrat (sauvegarde des données, HealthMonitor complet, grants de permissions) — chaque reste est conforme à DEC-V11 et aux décisions du journal (pas de faux accord de permissions).

## 2. Prérequis (§3 du prompt)

| Prérequis | État |
|---|---|
| 04-05 VALIDATED | ✓ (dashboard opérationnel, cards → `/plugins`) |
| API 04-04 (liste/détail/actions async + WS) | ✓ avec les 4 extensions justifiées ci-dessus |
| Composants DS requis (04-02) | ✓ Table, StatusIndicator, ConfirmationDialog, Toast, Alert, CodeBlock, Empty/Error State, Menu, SearchInput, Segmented, LogViewer, KeyValueList, Tooltip, Badge |
| Fixture hello-world (03-03) | ✓ `examples/hello-world` |

## 3. Travail réalisé

### 3.1 Backend (Core — extensions justifiées de l'API 04-04)

- `core/src/orbit/core/plugins/installation/archive.py` (**nouveau**) : inspection/extraction sûre d'archives zip — lecture du manifeste **avant** extraction (DEC-V21), SHA-256 (DEC-V22), extraction en staging avec nettoyage all-or-nothing, plafonds SEC-005 (64 MiB archive, tailles membres, nombre de membres), refus de path traversal, erreurs typées.
- `core/src/orbit/core/plugins/installation/pipeline.py` : `preflight_archive()` (rapport pur, rien n'est enregistré) et `install_archive()` (staging → validation → move → install_folder, jamais d'installation partielle).
- `core/src/orbit/core/plugins/manager/manager.py` : `resume`, `purge_data`, `manifest_metadata` (lecture tolérante du manifeste du dossier), `install_preflight`, `install_archive` (facade + implémentation).
- `core/src/orbit/core/plugins/manager/results.py` : `CapabilityMetadata`, `PluginManifestMetadata`, `ResultCode.REFUSED_DEPENDENCY_CONFLICT`.
- `core/src/orbit/core/api/models.py` : `PurgeDataRequest`, `InstallPreflightResponse`, `InstallResponse`, `CapabilityMetadataModel`, `ManifestMetadataModel`, `PluginDetailResponse.manifest`.
- `core/src/orbit/core/api/service.py` : actions `resume`/`purge-data` (purge refuse `confirmed != true` → 409), projection manifeste dans le détail, endpoints install (erreurs → corps d'erreur canonique, 400/409).
- `core/src/orbit/core/api/routes.py` : routes `/plugins/install/preflight` et `/plugins/install` déclarées **avant** la route générique `{id}/{operation}` (ordre critique), opérations autorisées étendues, plafond de taille du body archive.

### 3.2 Frontend (`ui/`)

**Créés :**
- `src/services/plugin-states.ts` — mapping CUI-501 complet (15 états du registre → 9 états canoniques ; `degraded` = `running` + `warningLevel:'warning'` ; `uninstalled_data` = offline « data kept » ; `absent` = unknown), `ACTION_LEGAL_STATES` (machine d'états arch. 06 §2), `isActionAvailable`, `canUninstall`.
- `src/services/plugins-data.ts` — projection liste → lignes, filtres état/mode + recherche nom/id, tri par nom, helpers temps réel (`applyStateChange` ciblé, `isUninstallSignal` → CUI-208), formatage de tailles (CUI-509).
- `src/composables/usePlugins.ts` — GET liste (limit 200), filtres persistés (`LocalPreferenceStore`, LAYOUT-014), WS ciblé (CUI-207), CUI-208 (ligne retirée + toast, jamais de trou muet), reconcile GET après reconnexion (DEC-T13), CUI-504 (états `active`/`disabled` répercutés sur la navigation).
- `src/composables/usePluginDetail.ts` — GET détail + santé, refresh ciblé, CUI-208 (bandeau), `loadFailed` + retry.
- `src/components/plugins/PluginsPage.vue` — table (colonnes primary nom+id mono/état/version, secondary version/mode/description ; actions ⋯), tooltip sur les actions bloquées, menu (MENU-003 : uninstall en fin après divider, danger), confirmation uninstall simple « data kept » (LC-008/CONFIRM-001), empty states CUI-001 + filtres, alerte recharge partielle, état d'erreur avec retry.
- `src/components/plugins/InstallPluginDialog.vue` — sélection `.zip` (plafond 64 MiB côté client), « Scanning… » (INSTALL-002), **rapport SEC-005 avant acceptation** : paquets pip, capacités, outils, permissions recommandées en **suggestions non contraignantes** (DEC-V11 — aucune case ne crée de grant), dépendances ; rapport bloquant (manifeste invalide ou RT-005) → bouton Install désactivé + raison explicite ; installation → état busy → succès/échec + toast ; émission `installed` → refresh de la liste.
- `src/components/plugins/PluginDetailPage.vue` — header état + menu actions ; alertes Invalid (CUI-510 : cause + Code Block replié + « Fix and retry activation » / Désinstaller) et Failed (CUI-511 : cause + « Retry activation »/Stop/Deactivate) ; alerte warning Degraded (COLOR-STATE-003) ; onglets adaptatifs (CUI-508) : Overview toujours, Tools/API/MCP selon `capabilities[].kind`, Views selon `views[]`, Logs toujours, Configuration **seulement** si `config_schema_path` (empty state sinon masqué), Permissions **masqué v1** ; overview : expositions avec liens CUI-106, recommandations informatives, zone données (taille, Backup désactivé + tooltip « Phase 05 », Purge → CONFIRM-002 avec saisie de l'**id**) ; side panel « About » (CUI-507) ouvert par défaut hors compact ; onglet Logs : `DsLogViewer` sur `recent_events` + lien croisé `/logs` ; bandeau CUI-208 ; surbrillance palette de commandes.
- Tests : `ui/tests/plugin-states.spec.ts` (10), `ui/tests/plugins.spec.ts` (12), `ui/tests/plugin-detail.spec.ts` (16), `ui/tests/plugin-install.spec.ts` (5), additions `ui/tests/core-api.spec.ts` (+4).
- i18n : ~150 clés `plugins.*` dans `src/i18n/en.ts` (I18N-001, anglais de référence).

**Modifiés :**
- `ui/src/components/pages/RouteView.vue` — `/plugins` → `PluginsPage`, `/plugins/{id}` → `PluginDetailPage`.
- `ui/src/types/core-api.ts` — `CapabilityMetadata`, `ManifestMetadata`, `InstallPackage`, `InstallPreflightReport`, `InstallOutcome`, `PluginDetail.manifest`.
- `ui/src/services/core-api.ts` — `resume()`, `purgeData()`, `installPreflight()`, `installArchive()`, `MAX_ARCHIVE_BYTES`, type `InstallClient`.
- `ui/tests/core-api.spec.ts` — nouveaux cas resume/purge-data/install.

### 3.3 Tests backend

- `tests/unit/test_installation_archive_unit.py` (**nouveau**, 10 tests) et `tests/integration/test_install_archive_flow.py` (**nouveau**, 8 tests, via la fixture `installation_stack_factory`) : manifeste lu avant extraction, SHA-256, plafonds, path traversal refusé + cleanup, preflight sans effet de bord, install → état `installed`, blocage RT-005 avec rapport explicite.
- `tests/unit/test_admin_api_plugins.py` — `TestResumeAndPurgeData`, `TestArchiveInstallation` ajoutés.

## 4. Résultats des commandes de test/qualité

| Commande | Résultat |
|---|---|
| `make test` (racine : ruff check + ruff format + mypy + pytest) | ✅ **876 passed** en ~3 min 30 (0 échec) |
| `make lint` (ruff check + format --check, core/sdk/tests) | ✅ All checks passed / 168 files formatted |
| `uv run mypy core/src` | ✅ (exécuté dans `make test`) |
| `cd ui && npx pnpm test` (vitest) | ✅ **208 passed** / 23 fichiers (0 échec) |
| `npx pnpm typecheck` (vue-tsc) | ✅ |
| `npx pnpm lint` (eslint --max-warnings 0) | ✅ |
| `npx pnpm format:check` (prettier) | ✅ |

Couverture des scénarios §8 du prompt (preuves = tests cités) :
- Mapping CUI-501 exact et fermé (15 états, aucune 10ᵉ couleur) : `plugin-states.spec.ts` ; `Degraded` → `running` + alerte warning (COLOR-STATE-003) : `plugin-states.spec.ts` + `plugins.spec.ts` (event temps réel) ;
- Filtres + recherche debounce 300 ms : `plugins.spec.ts` ; virtualisation > 200 lignes : `plugins.spec.ts` (220 lignes, fenêtre rendue < 220) ;
- Actions : activate/resume envoyés, action indisponible désactivée + tooltip jamais masquée (CUI-503) : `plugins.spec.ts`, `plugin-detail.spec.ts` ; transition en cours → tooltip dédié (CUI-502/LC-001) ;
- Désinstallation : confirmation simple « data space is kept » (LC-008) : `plugins.spec.ts` + `plugin-detail.spec.ts` ;
- Purge : mauvaise saisie refusée, saisie exacte de l'**id** acceptée (CONFIRM-002) : `plugin-detail.spec.ts` ;
- Installation : rapport avant acceptation, conflit RT-005 bloquant, manifeste invalide bloquant, plafond 64 MiB refusé avant requête, succès → plugin installé : `plugin-install.spec.ts` + `core-api.spec.ts` ;
- Détail : expositions hello-world, onglet sans objet masqué / sans contenu → empty state, Invalid (cause + Code Block replié + actions), Failed (cause + retry) : `plugin-detail.spec.ts` ;
- Temps réel : CUI-207 (mise à jour ciblée d'une ligne), CUI-208 (liste : ligne retirée + toast ; détail : bandeau + retour, jamais de disparition brute), DEC-T13 : `plugins.spec.ts` + `plugin-detail.spec.ts` ;
- A11y : focus initial sur Annulation et CONFIRM-002 (DsConfirmationDialog, testés en 04-02), roving tabindex de la table (04-02), rôles/aria-labels vérifiés dans les nouveaux tests.

## 5. Restes (motif PARTIAL) et écarts

1. **Sauvegarde des données (CUI-509 « Backup »)** : aucun endpoint de sauvegarde dans le contrat 04-04 (BackupManager absent avant les phases de stockage). Le bouton est affiché **désactivé avec tooltip explicite** (« Data backup is not available yet (Phase 05) ») — jamais un faux succès. En attente d'arbitrage : endpoint `POST /plugins/{id}/data/backup` (ou équivalent) à ajouter au contrat.
2. **Grants de permissions depuis le dialogue d'installation (PERM-002)** : conformément à DEC-V11, les permissions recommandées sont affichées comme **suggestions informatives** (hint explicite « Suggestions only — checking them does not grant anything yet (Phase 05) ») ; aucun faux accord implicite. Les cases cochées ne créent rien — le bloc est prêt à être branché sur le PermissionManager en phase 05.
3. **Onglet Permissions du détail** : masqué en v1 (phase 05), comme autorisé par le prompt (« masqués en v1 ou empty state explicite selon la décision du journal »).
4. **Onglet Configuration** : montré **uniquement** si le manifeste déclare `config_schema_path` (empty state explicite « No configuration schema is declared for this plugin yet ») ; sinon masqué. À arbitrer si l'on préfère un onglet toujours présent.
5. **Santé/incidents** : la santé vient de `GET /plugins/{id}/health` (status + historique borné) ; le HealthMonitor complet est en phase 10 — l'overview affiche l'historique borné disponible, pas une source simulée.
6. **Filtre « fournisseur »** (UI 05 §2.1) : non implémenté — `GET /plugins` (contrat 04-04) n'expose pas de champ vendor/author dans les items de liste (l'auteur n'existe que dans le manifeste du détail). Recherche nom/id + filtres état/mode livrés. À arbitrer : ajouter `author` à la projection liste.
7. **Drag-and-drop d'archive (UI 05 §2.4)** : optionnel — non implémenté ; la sélection par fichier passe par le même pipeline (preflight/install) et l'état « Scanning… » est explicite (INSTALL-002).
8. **Secrets dans l'onglet logs (CUI-1203)** : l'onglet Logs affiche `recent_events` fournis par le Core (déjà filtrés par plugin) ; le masquage fin des secrets est du ressort de la page `/logs` (04-10) et du LoggingSystem. Risque noté : si un événement embarquait un secret, il serait affiché tel quel — à traiter en 04-10.
9. **Toast après action de liste** : le feedback des actions activate/deactivate/stop/resume de la liste passe par la mise à jour ciblée du badge (WS) ; le toast de succès est implémenté sur les actions du détail. Harmonisation possible à la validation.

## 6. Décisions d'implémentation à noter pour le journal

- Ajout des endpoints `resume`, `purge-data`, `install/preflight`, `install` au contrat 04-04 (cf. §1) — à faire valider et enregistrer dans `decisions-journal.md`.
- Signal de désinstallation côté UI : un `plugin.*.uninstalled` explicite **ou** une transition vers `absent` déclenche CUI-208 (liste : ligne retirée + toast ; détail : bandeau).
- Une connexion WS par page (pattern 04-05 conservé) ; le composable exporte `createCoreEventsConnection` partagé avec le dashboard.
- Renommage des tests backend en `test_installation_archive_unit.py` / `test_install_archive_flow.py` : pytest refuse deux modules de même basename sans `__init__.py` (collision d'import), d'où des noms uniques.

## 7. Checklist V-* (points applicables aux pages plugins)

- V-états (mapping 9 états, pas de couleur locale) : ✓ (`plugin-states.spec.ts`, aucun état custom).
- V-transitions visibles / jamais cachées (CUI-502, ASYNC-005) : ✓ (labels « … » + tooltips de transition ; progression persistante DsProgress dans le dialogue d'installation).
- V-actions indisponibles désactivées + tooltip (CUI-503) : ✓ (tests dédiés liste et détail).
- V-confirmations (CONFIRM-001 simple / CONFIRM-002 saisie de l'id / focus initial Annulation) : ✓ (DsConfirmationDialog ; test mauvaise saisie).
- V-empty states (CUI-001, EMPTY-*) : ✓ (liste vide, liste filtrée vide, détail en échec de chargement, onglets sans contenu).
- V-temps réel ciblé (CUI-207/208, pas de re-render global) : ✓ (mise à jour d'une ligne ; feed non implémenté côté liste, conformément au périmètre).
- V-responsive (LAYOUT-BP-001/002) : ✓ (colonnes secondary masquées par DsTable en compact — comportement 04-02 testé ; side panel overlay en compact, ouvert par défaut en regular/wide — pattern 04-05).
- V-i18n (I18N-001, anglais de référence) : ✓ (~150 clés `plugins.*`, typecheck garantit l'existence des clés utilisées).
- V-périmètre : `documentation/` intacte, pas de commit/push, pas de logique métier dans le UI Host (toutes les actions passent par l'API).

## 8. Risques

- Le contrat 04-04 évolue (4 endpoints + projection `manifest`) : la validation humaine doit entériner ces additions avant le statut VALIDATED.
- `manifest_metadata` lit le fichier manifeste du dossier installé à chaque appel détail : coût faible mais non mis en cache ; à optimiser si les profils remontent.
- L'onglet Logs du détail ne masque pas les secrets (cf. §5.8) — à couvrir en 04-10.

## 9. Fichiers créés / modifiés (récapitulatif)

**Créés (backend)** : `core/src/orbit/core/plugins/installation/archive.py` ; `tests/unit/test_installation_archive_unit.py` ; `tests/integration/test_install_archive_flow.py`.
**Modifiés (backend)** : `core/src/orbit/core/plugins/installation/pipeline.py` ; `core/src/orbit/core/plugins/manager/manager.py` ; `core/src/orbit/core/plugins/manager/results.py` ; `core/src/orbit/core/api/models.py` ; `core/src/orbit/core/api/service.py` ; `core/src/orbit/core/api/routes.py` ; `tests/unit/test_admin_api_plugins.py`.
**Créés (frontend)** : `ui/src/services/plugin-states.ts` ; `ui/src/services/plugins-data.ts` ; `ui/src/composables/usePlugins.ts` ; `ui/src/composables/usePluginDetail.ts` ; `ui/src/components/plugins/PluginsPage.vue` ; `ui/src/components/plugins/InstallPluginDialog.vue` ; `ui/src/components/plugins/PluginDetailPage.vue` ; `ui/tests/plugin-states.spec.ts` ; `ui/tests/plugins.spec.ts` ; `ui/tests/plugin-detail.spec.ts` ; `ui/tests/plugin-install.spec.ts`.
**Modifiés (frontend)** : `ui/src/components/pages/RouteView.vue` ; `ui/src/types/core-api.ts` ; `ui/src/services/core-api.ts` ; `ui/src/i18n/en.ts` ; `ui/tests/core-api.spec.ts`.
**Hors périmètre / intouché** : `documentation/` (aucune modification), `prompts/README.md` (tableau de suivi réservé à la validation humaine), aucun commit ni push.
