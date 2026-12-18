# Rapport 12-04 — Validation du versionnage et de la compatibilité

> Nom demandé par l'orchestrateur : `prompts/reports/12-04-versioning-report.md`.
> Le prompt (`prompts/12-global-validation/12-04-versioning-and-compatibility.md` §5.7)
> mentionne un autre nom, `12-04-versioning-validation-report.md` ; un seul fichier
> a été créé, sous le nom demandé par l'orchestrateur.

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)**. Le versionnage SemVer et la
compatibilité Core ↔ plugins ↔ SDK ↔ capacités sont validés de bout en bout ;
les écarts constatés sont mineurs et documentés (§8), aucun n'est bloquant au
regard de COMPAT-001..005. Suite complète : **1637 passed, 4 warnings**
(`scripts/run-tests.sh`, borné par `timeout 1500`, 520,07 s).

---

## 1. Synthèse

- **Versions actuelles, toutes SemVer 2.0.0** : Core `0.1.0`, SDK `1.9.0`
  (`ORBIT_SDK_VERSION` = `SDK_VERSION` = `1.9.0`), plugins d'exemple
  `github-connector` 1.0.0, `ci-monitor` 0.1.0, `note-keeper` 0.1.0,
  `apiVersion` de manifeste `1`.
- **Compatibilité vérifiée au chargement** (COMPAT-002) : `orbit.min <= Core < orbit.max`,
  `sdk.min <= SDK`, `apiVersion` reconnue ; un plugin incompatible devient
  `InstalledInvalid` avec une cause lisible (chemin du pipeline d'installation).
- **Version majeure = identité de capacité** : `@1` et `@2` coexistent dans le
  `CapabilityRegistry` ; un grant sur `@1` n'autorise jamais `@2` (COMPAT-003).
- **Migrations internes** : versionnées, automatiques au démarrage, atomiques,
  avec sauvegarde préalable de la base (SQLite backup API) ; test de régression
  ajouté.
- **Endpoint de version** : `/api/core/version` **n'existait pas** ; il a été
  ajouté (additif) et `/api/core/health` expose désormais `core_version` et
  `sdk_version` (champs optionnels, rétrocompatibles).
- **Dépréciation SDK (SDK-005)** : aucune API publique n'est dépréciée dans le
  SDK 1.9.0. Un utilitaire interne `orbit.sdk.deprecation` a été ajouté et testé
  (avertissement pendant la fenêtre, échec à la version de retrait, fenêtre
  minimale de deux MINOR).
- **Blocage de suite diagnostiqué et corrigé** : un test laissait une session
  MCP externe (et son processus serveur factice) ouverte ; le teardown du
  fixture ferme désormais la session. Voir §7.

---

## 2. Fichiers créés / modifiés

### Créés

| Fichier | Rôle |
|---|---|
| `sdk/src/orbit/sdk/deprecation.py` | Utilitaire interne de politique de dépréciation SDK-005 (`Deprecation` bornée à ≥ 2 MINOR, `DeprecationWarning`, échec après retrait) |
| `prompts/reports/12-04-versioning-report.md` | Ce rapport |

### Modifiés

| Fichier | Changement |
|---|---|
| `core/src/orbit/core/api/models.py` | `CoreVersionResponse` ; champs optionnels `core_version`/`sdk_version` dans `GlobalHealthResponse` |
| `core/src/orbit/core/api/routes.py` | `GET /api/core/version` (additif) ; versions dans `/api/core/health` |
| `tests/compatibility/test_version_matrix.py` | +10 tests (SemVer, matrice `orbit.max`, mise à jour du Core, capacités `@1`/`@2`, dépréciation SDK, migration/sauvegarde) |
| `tests/unit/test_admin_api_health.py` | +3 tests (`/api/core/version`, auth, versions dans `/api/core/health`) |
| `tests/unit/test_admin_api_mcp.py` | Teardown du fixture : fermeture explicite des sessions MCP externes (diagnostic du blocage, §7) |

### Non modifiés (volontairement)

- Versions inchangées : `core/pyproject.toml` `0.1.0`, `sdk/pyproject.toml`
  `1.9.0`, `core/src/orbit/core/version.py`, `sdk/src/orbit/sdk/version.py`.
  L'utilitaire `orbit.sdk.deprecation` n'est **pas** exporté dans
  `orbit.sdk.__all__` : c'est un outil de maintenance interne, pas une API
  publique de plugin, donc pas de bump MINOR du SDK. Le rendre public serait un
  MINOR (`1.10.0`) à décider humainement (§10).
- `documentation/` : **intacte** (`git status documentation` vide).
- Aucun commit, push, stash, checkout ou reset ; les changements non commités
  des phases précédentes sont préservés.

---

## 3. Matrice de compatibilité exacte (bornes)

Règle validée (MANIFEST-003, arch. 18 §3) : **`orbit.min` inclusive,
`orbit.max` exclusive**.

| Core | `orbit.min` | `orbit.max` | Résultat | Preuve |
|---|---|---|---|---|
| 1.2.0 | 1.0.0 | absent | compatible | `test_no_orbit_max_is_compatible_while_api_version_is_recognized` |
| 1.2.0 | 1.0.0 | 1.3.0 | compatible (`Core < max`) | `test_orbit_max_matrix[1.2.0-1.3.0-True]` |
| 1.2.0 | 1.0.0 | 1.2.0 | **incompatible** (`Core == max`, exclu) | `test_orbit_max_matrix[1.2.0-1.2.0-False]`, `test_orbit_max_bound_is_exclusive` |
| 1.2.0 | 1.0.0 | 1.1.0 | **incompatible** (`Core > max`) | `test_orbit_max_matrix[1.2.0-1.1.0-False]` |
| 0.9.0 | 1.0.0 | absent | **incompatible** (`Core < min`) | `test_orbit_min_above_the_core_is_refused_with_the_required_version` |
| 0.1.0 → 0.2.0 | 0.2.0 | absent | refusé puis compatible après mise à jour du Core | `test_a_core_update_can_make_a_plugin_compatible` |
| 1.2.0 | 1.0.0 | absent | `apiVersion: 2` refusé explicitement | `test_api_version_newer_than_supported_is_refused_with_a_readable_message` |
| 1.2.0 | 1.0.0 | absent | `sdk.min` > SDK fourni refusé | `test_sdk_min_above_the_core_sdk_is_refused` |

**Contradictions du prompt** (§5.2.3) : « `orbit.max` = version du Core →
compatible » et « = version du Core → incompatible » ; « `orbit.max` = Core − 0,1
→ compatible ». Avec la borne max **exclusive**, seule la seconde formulation
est correcte : `max == Core` est incompatible ; `max == Core − 0.1` est
incompatible (Core > max) ; le cas compatible est `max > Core`. La matrice
ci-dessus fait foi.

---

## 4. Scénarios de bout en bout (§5.6)

| Scénario demandé | Résultat | Preuve |
|---|---|---|
| Plugin compatible → activation | PASS | suite e2e `test_example_plugin`, `test_vertical_slice_journey` (suite complète) |
| Plugin incompatible (`orbit.max` trop bas) → `InstalledInvalid` | PASS | `test_orbit_max_matrix` (validation) + pipeline `_register_invalid_folder` (tests d'installation de la suite) |
| Mise à jour du Core → plugin compatible | PASS | `test_a_core_update_can_make_a_plugin_compatible` |
| A expose `@1`, B consomme `@1` | PASS | `test_major_versions_coexist_and_are_discovered_separately` + `tests/permissions/` |
| A passe `@2`, B sur `@2` → refus | PASS | même test + `test_grant_for_one_major_never_covers_the_next` |
| API SDK dépréciée → avertissement | PASS (mécanisme) | `test_deprecated_api_warns_and_stays_functional` |
| Version de retrait → échec au chargement | PASS (mécanisme) | `test_api_fails_once_its_removal_version_is_reached` |
| Fenêtre ≥ 2 MINOR | PASS | `test_deprecation_window_requires_two_minors` |

Aucune API publique n'est dépréciée dans le SDK 1.9.0 : les scénarios de
dépréciation valident le mécanisme, pas une dépréciation réelle existante.

---

## 5. Endpoints de version

| Endpoint | Avant | Après |
|---|---|---|
| `GET /api/core/health` | pas de version | `core_version`, `sdk_version` (champs optionnels `None` par défaut, rétrocompatible) |
| `GET /api/core/version` | **absent** | ajouté : `{core_version, sdk_version, api_versions: [1]}` |
| `GET /api/core/system/info` | `core_version`, `sdk_version` (déjà présent) | inchangé |

La version est lue depuis `core/src/orbit/core/version.py` (fichier dédié),
lui-même aligné sur `core/pyproject.toml` et `sdk/pyproject.toml` ; un test
vérifie l'égalité des trois sources (`test_core_and_sdk_versions_are_semver_and_match_the_packaging`).

---

## 6. Migrations et sauvegarde

- **Base interne** : `MIGRATIONS` v1→v10, `LATEST_SCHEMA_VERSION = 10`.
  Chaque migration s'exécute dans sa transaction, enregistrée dans
  `orbit_schema_meta` ; un échec est annulé et refuse le démarrage.
- **Sauvegarde préalable** : si la base existait déjà et qu'une migration est
  en attente, `CoreDatabase.open` écrit une copie cohérente (SQLite backup API)
  dans `<orbit-home>/backups/core/orbit-pre-migration-v{from}-to-v{to}-<ts>.db`.
  Vérifié par `test_internal_database_migrations_are_versioned_and_backed_up`
  (sauvegarde v1→v10 présente) et par les tests existants
  `tests/unit/test_storage_core_db.py` (restauration après échec).
- **Nuance** : arch. 18 §5 parle d'une « sauvegarde préalable de `data/core/` »
  et 15 §6 dit que la base est « sauvegardée avec `data/` ». L'implémentation
  sauvegarde la **base** `orbit.db` (seul contenu utile de `data/core/`) sous
  `backups/core/`, pas une copie brute du dossier. Fonctionnellement
  équivalent pour la base ; l'emplacement diffère. Écart mineur documenté, pas
  bloquant.
- **Manifestes** : `SUPPORTED_API_VERSIONS = (1,)`. Aucun `apiVersion: 2`
  n'existe dans le projet : il n'y a rien à traduire v1→v2. Le chargeur de
  schéma est déjà paramétré par `apiVersion` ; quand v2 sera introduit, la
  rétention COMPAT-005 imposera de garder v1 lisible. Non applicable aujourd'hui.

---

## 7. Diagnostic du blocage de la suite et correction

Symptôme (orchestrateur) : suite bloquée ~16 h, pytest en attente futex, enfant
`fake_mcp_server.py` vivant dans le dossier temporaire de
`tests/unit/test_admin_api_mcp.py::TestMcpAdminApi::test_overview_separates_exposure_and_consumption`.

Diagnostic :

1. Le test ouvre une session MCP externe via `gateway.connect_external(...)`
   (`_connect_external`) et ne la ferme jamais.
2. Le fixture `mcp_stack` arrêtait `gateway`, le bus, le registre et les
   permissions, mais **jamais** le `McpConsumptionManager`, propriétaire des
   sessions et de leurs processus.
3. Le processus serveur factice survivait donc au test en héritant des pipes
   du lanceur : la sortie de la suite ne se terminait pas et le processus restait
   vivant.

Correction (test, pas de contournement produit) : le teardown du fixture appelle
désormais `consumption.stop_plugin(_PLUGIN)` avant `gateway.stop()`, ce qui
ferme toutes les sessions externes du plugin (arrêt borné déjà implémenté par
`ExternalMcpSession.close` → `_StdioClient.terminate` : SIGTERM, grâce 1 s,
SIGKILL, reap anti-zombie).

Côté produit, les bornes existaient déjà : `connect_timeout` (10 s par défaut),
`call_timeout` (30 s), `grace` d'arrêt (1 s), `_FORCE_WAIT_SECONDS` (1 s). Aucun
autre test ne peut attendre indéfiniment une session MCP : les autres tests qui
ouvrent des sessions les ferment explicitement ou arrêtent le
`McpConsumptionManager` dans leur fixture (ex. `tests/integration/test_mcp_consumption.py`).

Preuves : le fichier `tests/unit/test_admin_api_mcp.py` a été rejoué **15 fois
consécutives** sans échec ni blocage, et aucun processus `fake_mcp_server` ne
subsiste ; la suite complète repasse (§9).

---

## 8. Écarts constatés

| # | Écart | Gravité | Traitement |
|---|---|---|---|
| E1 | `08-05` cité en prérequis **n'existe pas** (`prompts/08-mcp-gateway/` = 08-01..08-03) | documentaire | Confirmé ; la mise à jour des plugins vit dans 02-05/02-08 et `installation/update.py` |
| E2 | Matrice `orbit.max` du prompt contradictoire | documentaire | Matrice exacte établie (§3), non bloquant |
| E3 | `/api/core/version` absent | fonctionnel | Ajouté additivement |
| E4 | `/api/core/health` n'exposait pas les versions | fonctionnel | Champs optionnels ajoutés |
| E5 | Sauvegarde de migration sous `backups/core/` et non copie de `data/core/` | mineur | Documenté ; la base est sauvegardée de façon cohérente |
| E6 | Aucune migration de manifeste v1→v2 | N/A | Aucun `apiVersion: 2` n'existe |
| E7 | Aucune API SDK dépréciée réelle | N/A | Mécanisme interne ajouté et testé |
| E8 | `test_forced_stop_kills_process_group_without_zombies` échoue sous charge | flaky connu | Repassé 3/3 isolément puis dans la suite complète |
| E9 | Session MCP externe laissée ouverte par un test | test | Corrigé (§7) |

---

## 9. Résultats exacts

| Vérification | Résultat |
|---|---|
| `uv run ruff check core/src sdk/src tests` | PASS |
| `uv run ruff format --check core/src sdk/src tests` | PASS (315 fichiers) |
| `uv run mypy` | PASS (170 fichiers source) |
| `uv run pytest tests/compatibility -q --no-cov` | 18 passed |
| Tests ciblés manifeste/loader/registry/permissions/health/stockage | PASS après corrections |
| `tests/unit/test_admin_api_mcp.py` rejoué 15× | 15/15 PASS, aucun processus résiduel |
| `test_forced_stop_kills_process_group_without_zombies` isolé 3× | 3/3 PASS |
| `timeout 1500 scripts/run-tests.sh` | **1637 passed, 4 warnings in 520.07s**, exit 0 |

Les 4 warnings sont le `UserWarning` FastAPI préexistant (Operation ID dupliqué),
sans effet sur le résultat.

---

## 10. Mapping des critères d'acceptation

| AC | Résultat | Preuve |
|---|---|---|
| 1. Toutes les versions suivent SemVer | PASS | `test_core_and_sdk_versions_are_semver_and_match_the_packaging`, manifestes, `CapabilityRef` |
| 2. Compatibilité Core ↔ plugin au chargement | PASS | matrice §3, `validate_manifest`, pipeline `InstalledInvalid` |
| 3. Compatibilité SDK ↔ plugin au chargement | PASS | `test_sdk_min_above_the_core_sdk_is_refused` |
| 4. Versions majeures des capacités gérées | PASS | `test_major_versions_coexist_and_are_discovered_separately` |
| 5. Grants par version majeure | PASS | `test_grant_for_one_major_never_covers_the_next` |
| 6. Migrations manifestes + base interne | PASS (base) / N/A (manifeste) | §6 |
| 7. Rapport complet et précis | PASS | ce rapport |
| 8. Documentation développeur à jour | PASS | `docs-dev/versioning.md` (12-03) couvre versionner un plugin, déclarer les compatibilités, gérer les ruptures |
| 9. Aucun écart bloquant COMPAT-001..005 | PASS | écarts E1–E9 mineurs/N-A |

---

## 11. Risques et limites

- **Fenêtre de dépréciation** : l'utilitaire est interne et non exporté ; si
  l'orchestrateur veut que les auteurs de plugins puissent marquer leurs propres
  API, c'est un MINOR SDK (`1.10.0`) à décider.
- **Rétention COMPAT-005** : avec un seul `apiVersion`, la règle « deux
  dernières » est trivialement satisfaite ; introduire v2 sans conserver v1
  serait une régression.
- **Sauvegarde** : la sauvegarde pré-migration est best-effort (un échec de
  copie est journalisé, la migration reste atomique) ; l'emplacement diffère de
  la formulation documentaire.
- **Flakiness subprocess** : le test de kill de groupe reste sensible à la
  charge ; il n'a pas été modifié (hors périmètre).
- **Couverture** : l'endpoint de version est couvert par des tests unitaires
  d'API, pas par un test e2e dédié.

---

## 12. Décisions humaines proposées

1. Valider le statut **VALIDATED** de 12-04.
2. Décider si `orbit.sdk.deprecation` doit devenir public (alors MINOR SDK
   1.10.0 + entrée CHANGELOG) ou rester un outil interne.
3. Décider d'aligner la documentation de sauvegarde (emplacement
   `backups/core/`) lors d'une future révision de `documentation/` (aucune
   modification faite ici).
4. Confirmer que la correction du fixture MCP (fermeture explicite des
   sessions) est acceptable comme correction de test.

---

## 13. Conformité des contraintes

- `documentation/` : intacte.
- Aucun commit, push, stash, checkout ou reset.
- Changements non commités des phases précédentes : préservés.
- Décisions VALIDATED (DEC-P10, DEC-V10, COMPAT-001..005, MANIFEST-003,
  SDK-005) : non modifiées.
