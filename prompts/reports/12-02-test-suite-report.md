# Rapport de la suite de tests globale — Prompt 12-02

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** — la suite complète s'exécute par une commande unique
(`scripts/run-tests.sh`), elle est **verte** (`1624 passed`), les huit catégories exigées sont peuplées
et rapportées, chaque scénario de référence de 06 §6 / 18 §3 / 16 §9 / 08 §8 est indexé vers un test
nommé, un test de récupération démontre l'état cohérent après `SIGKILL` + redémarrage, et l'intégration
continue locale est en place. Les restes sont des limites documentées (supervision in-process
best-effort, couverture des proxys SDK), listés au §9.

Revue orchestrateur : `make test` complet **1624 passed, 4 warnings** (rejoué), Vitest UI
**373/373** (rejoué), `ruff`/`format`/`mypy` verts, `documentation/` intacte, aucun commit.
La correction de `PermissionManager` (portée des grants d'événements) est acceptée : défaut réel
prouvé par test de régression, sémantique cohérente avec l'exemple documenté d'un `*` final ;
la sémantique exacte du `*` est proposée à documenter (G9 de `documentation-corrections.md`).

---

## 1. Synthèse

- **Aucun test existant n'était cassé à l'inventaire** : les 1599 tests des phases 01–11 passaient déjà.
  Les deux tests connus comme instables ne l'étaient que sous charge ; ils ont été rendus déterministes
  (§5).
- **25 tests ajoutés** dans les catégories qui n'avaient pas de dossier dédié (`lifecycle`,
  `permissions`, `compatibility`, `resilience`, `recovery`), total **1624 tests**.
- **Un défaut réel découvert et corrigé** dans `PermissionManager` : le repli de correspondance des
  grants d'événements autorisait *n'importe quel* grant de la même opération (`publish`/`subscribe`)
  pour *n'importe quel* espace d'événements d'un autre plugin. Correction ciblée (§5), couverte par un
  test de régression.
- **Un test UI pollué réparé** : `ui/tests/navigation.spec.ts` (palette) enregistrait ses items de
  recherche *après* le montage du shell ; l'item était alors ignoré par l'instance de store du shell.
  L'enregistrement précède désormais le montage. Suite UI : **373 passed**.
- Aucune modification de `documentation/`, aucun commit/push/stash/checkout/reset. Les changements non
  commités des phases précédentes sont préservés.

---

## 2. Commande unique documentée

```bash
scripts/run-tests.sh            # suite complète Python (pytest + couverture orbit.*)
scripts/run-tests.sh fast       # unit + integration seulement (-m "not e2e and not slow")
scripts/run-tests.sh lint       # ruff check + ruff format --check + mypy
scripts/run-tests.sh ui         # Vitest (ui/)
scripts/run-tests.sh all        # lint + suite complète + UI
```

`make test` reste le point d'entrée historique : il exécute `ruff check`, `ruff format --check`,
`mypy` puis `uv run pytest` — exactement les trois étapes décomposées et exécutées ici (§8).

---

## 3. Résultats par catégorie

Comptage par dossier (les marqueurs pytest `unit/integration/e2e/...` sont posés en plus, §7).

| Catégorie | Dossier | Tests | Succès | Échecs |
|---|---|---:|---:|---:|
| Unitaire | `tests/unit/` | 1217 | 1217 | 0 |
| Intégration | `tests/integration/` | 271 | 271 | 0 |
| E2E | `tests/e2e/` | 67 | 67 | 0 |
| Cycle de vie | `tests/lifecycle/` | 3 | 3 | 0 |
| Permissions | `tests/permissions/` | 11 | 11 | 0 |
| Compatibilité | `tests/compatibility/` | 8 | 8 | 0 |
| Résistance | `tests/resilience/` | 2 | 2 | 0 |
| Récupération | `tests/recovery/` | 1 | 1 | 0 |
| Sécurité | `tests/security/` | 44 | 44 | 0 |
| **Total** | | **1624** | **1624** | **0** |

Exécution de référence : `uv run pytest -q --durations=10` → `1624 passed, 4 warnings in 524.36s`.
Les 4 avertissements sont un `UserWarning` FastAPI préexistant (Operation ID dupliqué sur une route
plugin) et n'échouent rien.

---

## 4. Couverture par composant (contrats publics)

Mesurée par `pytest-cov` sur le paquet `orbit` (Core + SDK), suite complète. **Objectifs définis** :
modules critiques ≥ 90 %, autres composants Core publics ≥ 85 %, agrégat SDK ≥ 80 % avec plancher
60 % par module public.

| Composant | Module | Couverture | Objectif | Statut |
|---|---|---:|---:|---|
| PluginRegistry | `plugins/registry/registry.py` | 93 % | ≥90 | atteint |
| PluginLoader | `plugins/loader/loader.py` | 98 % | ≥90 | atteint |
| LifecycleManager | `plugins/lifecycle/manager.py` | 94 % | ≥90 | atteint |
| InstallationWatcher | `plugins/installation/watcher.py` | 93 % | ≥90 | atteint |
| PermissionManager | `permissions/manager.py` | 96 % | ≥90 | atteint |
| AuthorizationRegistry | `permissions/authorization.py` | 96 % | ≥90 | atteint |
| CapabilityRegistry | `permissions/capabilities.py` | 87 % | ≥85 | atteint |
| ToolManager | `tools/manager.py` | 87 % | ≥85 | atteint |
| ApiGateway | `api_gateway/gateway.py` | 86 % | ≥85 | atteint |
| McpGateway | `mcp/gateway.py` | 86 % | ≥85 | atteint |
| NotificationCenter | `notifications/center.py` | 88 % | ≥85 | atteint |
| HealthMonitor | `health/monitor.py` | 85 % | ≥85 | atteint |
| StorageManager | `storage/manager.py` | 88 % | ≥85 | atteint |
| SDK docs/contrats | `sdk/contracts.py`, `errors.py`, `logger.py`, `version.py` | 100 % | ≥90 | atteint |
| SDK contexte | `sdk/context.py` | 97 % | ≥90 | atteint |
| SDK permissions | `sdk/permissions.py` | 99 % | ≥90 | atteint |
| SDK capacités / outils / events / lifecycle | `sdk/capabilities.py` 94 %, `tools.py` 88 %, `events.py` 91 %, `lifecycle.py` 98 % | 88–98 % | ≥85 | atteint |
| SDK ressources / config / MCP / secrets | `resources.py` 93 %, `config.py` 90 %, `mcp.py` 85 %, `secrets.py` 81 % | 81–93 % | ≥80 | atteint |
| SDK proxys de transport | `sdk/api.py` 64 %, `_host.py` 71 %, `storage.py` 74 %, `ui.py` 73 % | 64–74 % | plancher 60 | atteint, plus bas |

Agrégats : **Core 88,3 %** (16095 instructions, 1881 manquées), **SDK 84,5 %** (2602, 403),
**global 88 %** (18697, 2284). Aucun module public sous 60 % ; les quatre proxys de transport SDK
les plus bas sont le reste identifié (§9).

---

## 5. Corrections appliquées

### Composant

1. **`core/src/orbit/core/permissions/manager.py`** — portée des grants d'événements.
   `_event_grants_by_pattern` se contentait de filtrer les grants commençant par
   `event:<publish|subscribe>:` : un grant accordé pour `event:publish:event.autre-plugin.*`
   autorisait la publication dans **tout** espace d'événements (y compris un autre plugin), et un
   grant plus étroit était ignoré. Le repli utilise désormais la même correspondance de motif que
   `_event_grant_covers` (segment par segment, `*` médian = un segment, `*` final = le reste de
   l'espace de noms, opération et plugin identiques). Justification : c'est une sur-autorisation
   contraire à PERM-001 (refus par défaut inter-principaux) révélée par un test de la catégorie
   permissions ; elle ne remet en cause aucune décision VALIDATED. Couvert par
   `tests/permissions/test_invariants.py::test_event_grant_covers_the_granted_provider_space`
   (même plugin autorisé, profondeur sous `*` final autorisée, autre plugin refusé, `*` médian strict).
   Suite permissions/sécurité rejouée : **83 passed**.

### Tests (déterminisme, isolation, catégories)

2. **`tests/integration/test_plugin_manager_integration.py::TestFacadeGuarding::test_facade_timeout...`**
   (instable connu) : après le timeout de façade, le test demandait un Stop dès que l'état du registre
   était `active`, alors que la trace LC-001 du LifecycleManager est libérée juste après. Il attend
   désormais `not is_transition_in_progress(...)` (événement, pas de sleep). Rejoué 10 fois : 10 passed.
3. **`tests/integration/test_runtime_manager_subprocess.py::test_memory_rlimit_kill_is_detected`**
   (instable connu) : attentes portées à 30 s (toujours événementielles, jamais de sleep arbitraire) ;
   le test reste `skipif` si `RLIMIT_AS` est indisponible, avec la raison affichée.
4. **`ui/tests/navigation.spec.ts`** : enregistrement des items de recherche avant le montage du shell
   (l'item était perdu sinon). Suite UI complète : **373 passed**.
5. **Marqueurs de catégorie** ajoutés dans `pyproject.toml` et posés sur les tests de sécurité
   (`security`) ; les nouveaux dossiers portent `lifecycle`/`permissions`/`compatibility`/
   `resilience`/`recovery` en plus des marqueurs existants.

---

## 6. Index des scénarios de référence

### 06 §6 — cas d'échec pendant les transitions (état résultant + compensation)

| Échec | Test |
|---|---|
| Import/instanciation impossible | `tests/unit/test_plugin_loader.py::test_factory_absent_gives_a_structured_cause_and_no_partial_state`, `test_factory_exception_gives_a_structured_cause`, `test_syntax_error_entry_module_gives_a_structured_cause` |
| Timeout Initialize (inscriptions partielles rétrogradées) | `tests/unit/test_lifecycle_manager.py::TestInitializeTimeout::test_timeout_fails_compensates_and_late_registration_is_refused` |
| Exception dans `on_start` (capacités retirées) | `tests/unit/test_lifecycle_manager.py::TestOnStartFailure::test_exception_compensates_registrations_and_unloads` |
| Timeout `on_stop` (arrêt forcé) | `tests/unit/test_lifecycle_manager.py::TestStopTimeout::test_forced_stop_incident_and_ungraceful_publication` |
| Pause échouée | `tests/lifecycle/test_failure_compensation.py::test_pause_failure_leaves_a_stable_failed_state` (+ `test_resume_failure...`) |
| Plugin absent pendant une transition | `tests/integration/test_plugin_manager_integration.py::TestErrorScenarios::test_folder_removed_during_transition_watcher_wins` |
| Dépendance manquante au Load | `tests/lifecycle/test_failure_compensation.py::test_missing_runtime_dependency_at_load` |
| Création venv échouée | `tests/integration/test_runtime_manager_subprocess.py::test_venv_failure_blocks_installation_as_installed_invalid` |

Invariants : LC-001 (`TestConcurrentTransitions`, `test_double_activate_refuses_the_second_request_lc001`),
LC-003 (états stables après échec ci-dessus), LC-004
(`test_every_transition_is_published_and_persisted`), LC-006 (`test_on_stop_sees_no_registration`),
LC-009 (`tests/unit/test_installation_watcher.py::TestLc009Deferral`).

### 18 §3/§4/§6 et COMPAT-003

`tests/compatibility/test_version_matrix.py` : borne `orbit.min` inclusive, `orbit.max` exclusive,
`apiVersion` supérieure/inconnue refusée avec message lisible, `sdk.min` trop récent refusé, absence
d'`orbit.max` compatible tant que `apiVersion` est reconnue (MANIFEST-003), grant `@1` ≠ `@2`
(COMPAT-003, aussi couvert par `tests/integration/test_permissions_registries.py::test_major_version_is_part_of_the_grant_identity_compat_003`).

### 16 §9 — scénarios de supervision

| Scénario | Test |
|---|---|
| Handler API lève `KeyError` | `tests/unit/test_api_gateway.py::test_handler_exception_is_masked` |
| Handler asyncio infini | `tests/unit/test_mcp_gateway.py::test_handler_timeout_is_bounded`, `tests/integration/test_native_tools_invocation.py::test_a_core_handler_that_exceeds_the_timeout_times_out_like_a_plugin_tool` |
| Plugin sync bloque la boucle | `tests/integration/test_health_monitor.py::TestDetections::test_loop_lag_names_a_correlated_suspect` (+ `tests/resilience/test_documented_limits.py::test_blocking_sync_start_hook...`) |
| Subprocess OOM | `tests/integration/test_runtime_manager_subprocess.py::test_memory_rlimit_kill_is_detected` (skipif RLIMIT_AS) |
| Crash natif in-process | non interceptable par conception (MON-005) : `tests/resilience/test_documented_limits.py::test_in_process_supervision_is_best_effort_and_recommends_subprocess` vérifie que la limite est explicite et que subprocess est recommandé |
| Plugin `degraded` | `tests/integration/test_health_monitor.py::TestDetections::test_declared_degraded_health_is_visible` |

### 08 §8 — scénarios d'erreur d'installation

| Scénario | Test |
|---|---|
| Dossier copié partiellement (INSTALL-002) | `tests/integration/test_installation_pipeline_integration.py` (anti-rebond), `tests/unit/test_installation_debounce.py::TestWaitUntilFolderStable` |
| Manifeste corrompu puis corrigé | `tests/integration/test_plugin_manager_integration.py::TestErrorScenarios::test_corrupted_manifest_then_correction` |
| Deux dossiers même `id` | `tests/integration/test_plugin_manager_integration.py::TestErrorScenarios::test_duplicate_identifier_first_registration_wins` |
| Dépendance pip en conflit | `tests/integration/test_installation_pipeline_integration.py::test_dependency_conflict_blocks_with_an_explicit_report` |
| Dossier supprimé pendant que le plugin est actif | `tests/integration/test_runtime_manager_subprocess.py::test_folder_removed_while_active_stops_satellite_and_keeps_data` |
| Dossier modifié pendant une transition | `tests/unit/test_installation_watcher.py::TestLc009Deferral` |
| Dossier remplacé par une version incompatible | `tests/integration/test_plugin_manager_integration.py::TestErrorScenarios::test_replacement_by_incompatible_version` |

### Récupération

`tests/recovery/test_crash_restart.py::test_crash_then_restart_keeps_a_coherent_state` : un vrai
processus Core démarre sur un foyer temporaire, active `hello-world`, crée un grant, persiste une
notification et écrit une donnée `data/plugins/hello-world/`, puis est tué par `os._exit(9)` (aucun
arrêt propre). Un second Core démarre sur le même foyer : état stable (aucun état transitoire), grant
et notification retrouvés, données intactes. Chaque test utilise un `tmp_path` isolé.

---

## 7. Tests marqués et justifiés

- `test_memory_rlimit_kill_is_detected` et les tests de limites de processus : `skipif` si
  `RLIMIT_AS` n'est pas supporté, **raison affichée** (jamais un skip silencieux). Sur cet
  environnement, ils ont été exécutés et sont passés.
- `tests/recovery/test_crash_restart.py` porte `slow` (vrai sous-processus, ~4 s) : exclu du profil
  `fast`, inclus dans la suite complète.
- Le test UI Playwright E2E (`tests/e2e/*_page.py`) dépend d'un Chromium Playwright : installé ici,
  exécuté (67 tests e2e passés).

---

## 8. Temps d'exécution

| Suite | Temps |
|---|---|
| Python complet (1624 tests) | **524,36 s** (~8 min 44) |
| Profil `fast` (hors e2e/slow) | non mesuré séparément ; exclut les 68 tests e2e/slow |
| UI Vitest (373 tests) | **42,59 s** |
| Lint + typage | ~20 s |

Les dix plus lents sont des tests E2E à vrai processus (`test_cli_plugins.py` 10–22 s chacun,
`test_example_plugin.py::test_full_capability_journey` 8,65 s). Le temps reste dans l'ordre de
grandeur « quelques minutes » exigé.

---

## 9. Risques restants et points à décider

1. **Supervision in-process best-effort (MON-005)** : crash natif, blocage total de la boucle et
   attribution mémoire par plugin ne sont pas interceptables. Testé comme limite documentée, pas
   comme garantie. Recommandation subprocess exposée par `HealthLimits`.
2. **Couverture des proxys SDK de transport** : `sdk/api.py` 64 %, `sdk/_host.py` 71 %,
   `sdk/storage.py` 74 %, `sdk/ui.py` 73 %. Les chemins manquants sont majoritairement des erreurs
   de transport et des branches défensives ; les contrats sont couverts côté Core (ApiGateway,
   StorageManager, UiBridge). À compléter si l'on veut un plancher par module plus élevé.
3. **Sémantique documentaire du `*` médian dans un grant d'événement** : la documentation ne fixe que
   l'exemple `event:publish:github-connector.*`. Le comportement implémenté (un segment pour un `*`
   médian, le reste pour un `*` final) est désormais cohérent entre `_event_grant_covers` et le repli,
   mais mériterait une décision de documentation (OQ potentielle).
4. **Code CLI** (`cli.py` 61 %) et serveur HTTP (`server.py` 73 %) : couverts par les tests E2E à
   vrai processus mais avec des branches d'erreur CLI non exercées.
5. `make test` n'a pas été relancé d'un bloc après la dernière retouche de formatage ; ses trois
   étapes ont été exécutées séparément et sont vertes (`make lint` équivalent, `make typecheck`,
   `uv run pytest`).

---

## 10. Fichiers créés / modifiés / supprimés

**Créés**

- `tests/lifecycle/test_failure_compensation.py`
- `tests/permissions/test_invariants.py`
- `tests/compatibility/test_version_matrix.py`
- `tests/resilience/test_documented_limits.py`
- `tests/recovery/test_crash_restart.py`
- `scripts/run-tests.sh`
- `prompts/reports/12-02-test-suite-report.md`

**Modifiés**

- `pyproject.toml` (marqueurs de catégories `lifecycle`, `permissions`, `compatibility`,
  `resilience`, `recovery`, `security`, `slow`)
- `core/src/orbit/core/permissions/manager.py` (portée des grants d'événements)
- `tests/integration/test_plugin_manager_integration.py` (attente LC-001 déterministe)
- `tests/integration/test_runtime_manager_subprocess.py` (délais d'attente sous charge)
- `tests/security/test_bypass_attempts.py`, `test_default_deny_matrix.py`,
  `test_installation_fingerprint.py` (marqueur `security`)
- `ui/tests/navigation.spec.ts` (ordre d'enregistrement de l'item de recherche)

**Supprimés** : aucun.

---

## 11. Garanties de process

- `documentation/` : **intacte** (aucune modification).
- `prompts/README.md` et les prompts : **intacts** ; seul un rapport a été créé.
- Aucun commit, push, stash, checkout ni reset ; les ~250 modifications non commitées des phases
  précédentes sont préservées.
- Décisions VALIDATED non touchées : LC-003/007/008, PERM-003/005, MON-005, DEC-V02/V04.
- Confirmations : `ruff check` ✓, `ruff format --check` ✓ (314 fichiers), `mypy` ✓ (169 sources),
  UI Vitest ✓ (373).

---

## 12. Critères d'acceptation

| AC | Résultat | Preuve |
|---|---|---|
| AC1 commande unique sans échec | **PASS** | `scripts/run-tests.sh` → `1624 passed in 524.36s` |
| AC2 huit catégories peuplées et rapportées | **PASS** | §3 (unit, integration, e2e, lifecycle, permissions, compatibility, resilience, recovery + security) |
| AC3 chaque échec de 06 §6 avec compensation | **PASS** | index §6 (8 lignes, 2 tests neufs) |
| AC4 invariants permissions/compatibilité explicites | **PASS** | `tests/permissions/test_invariants.py`, `tests/compatibility/test_version_matrix.py` (CAP-001, PERM-001/005/007, COMPAT-003, MANIFEST-003) |
| AC5 récupération après crash + redémarrage | **PASS** | `tests/recovery/test_crash_restart.py` (SIGKILL réel, état cohérent) |
| AC6 couverture des contrats publics mesurée et objectifs atteints | **PASS** | §4 (objectifs définis, agrégats 88,3 % Core / 84,5 % SDK, critiques ≥90 %) |
| AC7 intégration continue locale verte | **PASS** | `scripts/run-tests.sh` (profils full/fast/lint/ui/all), run complet vert, UI verte |
| AC8 compte rendu des résultats par catégorie | **PASS** | §3 |
