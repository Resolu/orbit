# Rapport 13-01 — Infrastructure de build et déploiement

| | |
|---|---|
| **Prompt** | 13-01 — Infrastructure de build et déploiement |
| **Date** | 2026-12-13 |
| **Statut proposé** | **VALIDATED** (2026-12-11, décision orchestrateur ; AC1–AC7 couverts ; voir limites) |
| **Documentation modifiée** | Aucune (`git status documentation` vide) |
| **Commit** | Aucun — tout reste non commité |

## 1. Résumé

L'infrastructure de build et de déploiement est en place :

- **Core Python** : wheel `orbit-core` constructible (`scripts/build-core.sh`),
  installable dans un venv dédié, entrée CLI `orbit` fonctionnelle. Les
  schémas JSON embarqués (`orbit-plugin-manifest.schema.json`,
  `orbit.view-1.json`) sont bien inclus dans le wheel. Le SDK (`orbit-sdk`)
  est construit avec le Core car le Core importe `orbit.ipc` et livre le
  contrat SDK aux plugins : c'est une dépendance **d'exécution**, pas de dev.
- **UI web** : build Vite statique (`npm run build`) vers `ui/dist/`
  (`index.html` + assets hashés), `base` configurable (`VITE_BASE_PATH`),
  API configurable (`VITE_API_BASE_URL`, y compris l'URL du WebSocket
  d'événements).
- **Service par le Core** (DEC-T04) : routes `/` et `/ui/`, fallback SPA,
  en-têtes de cache (index `no-cache` + ETag fort, assets hashés `immutable`),
  CSP restrictive `self`, versionnement par hash de contenu, garde
  anti-traversée (y compris liens symboliques sortants), mise à jour par
  remplacement du répertoire sans redémarrage.
- **Préparation desktop** : `scripts/prepare-desktop-assets.sh` copie le build
  web et produit un manifeste versionné (`ui_version`, `content_hash`,
  inventaire de fichiers) pour 13-02.
- **Scripts** : `build-all`, `deploy-local` (wheel dans un venv, copie de
  l'UI, démarrage du Core), `build-core`, `build-ui`,
  `prepare-desktop-assets`.
- **Documentation de build** : `BUILD.md` à la racine (prérequis, commandes,
  déploiement local, mise à jour UI, variables de configuration, publication,
  versionnage).

## 2. Fichiers créés / modifiés

### Créés

| Fichier | Rôle |
|---|---|
| `BUILD.md` | Documentation de build et déploiement |
| `core/src/orbit/core/http/static_ui.py` | Service des fichiers statiques, CSP, cache, anti-traversée, version par hash |
| `scripts/build-core.sh` | Wheels Core + SDK (reproductible via `SOURCE_DATE_EPOCH`) |
| `scripts/build-ui.sh` | Build UI statique |
| `scripts/prepare-desktop-assets.sh` | Assets desktop + manifeste versionné |
| `scripts/build-all.sh` | Chaîne complète |
| `scripts/deploy-local.sh` | Déploiement local (venv, UI, démarrage) |
| `tests/unit/test_ui_static.py` | Tests unitaires du service statique |
| `tests/integration/test_ui_static_serving.py` | Test réel `OrbitApp` + UI + API |
| `ui/src/services/api-base.ts` | Source unique `CORE_API_BASE` / `CORE_EVENTS_URL` |

### Modifiés

| Fichier | Changement |
|---|---|
| `core/pyproject.toml` | `orbit-sdk>=1.9.0,<2` en dépendance d'exécution |
| `core/src/orbit/core/__init__.py` | `ENV_ORBIT_WEB_DIR`, `DEFAULT_WEB_DIR_NAME` |
| `core/src/orbit/core/app.py` | Passage du répertoire web au serveur HTTP |
| `core/src/orbit/core/http/app.py` | Paramètre `ui_web_dir`, installation de la route statique en dernier |
| `core/src/orbit/core/http/server.py` | Paramètre `ui_web_dir` |
| `ui/vite.config.ts` | `base` depuis `VITE_BASE_PATH` |
| `ui/src/env.d.ts` | Typage `VITE_API_BASE_URL` |
| `ui/src/services/core-api.ts` | `CORE_API_BASE` importé de `api-base` |
| `ui/src/services/{permission,navigation,monitoring,mcp,api-gateway,tools,notification}-events.ts` | URL d'événements depuis `CORE_EVENTS_URL` |
| `ui/src/composables/useDashboard.ts` | Idem |
| `uv.lock` | Résolution de la dépendance `orbit-sdk` |

Aucun fichier supprimé. Les ~256 modifications antérieures (git status) ont
été préservées.

## 3. Processus de build documentés

```bash
scripts/build-core.sh              # dist/core/*.whl + dist/sdk/*.whl
scripts/build-ui.sh                # ui/dist/
scripts/prepare-desktop-assets.sh  # dist/desktop/web + ui-assets.json
scripts/build-all.sh               # les trois
scripts/deploy-local.sh            # venv + copie UI + orbit start
scripts/deploy-local.sh --no-start
```

Variables : `ORBIT_HOME`, `ORBIT_PLUGINS_DIR`, `ORBIT_WEB_DIR` (défaut
`<orbit-home>/web`), `VITE_BASE_PATH`, `VITE_API_BASE_URL`,
`VITE_CORE_API_TARGET`, `VITE_CORE_TOKEN_FILE` (détaillées dans `BUILD.md`).

## 4. Tests exécutés et résultats exacts

| Vérification | Commande | Résultat |
|---|---|---|
| Lint Python | `scripts/run-tests.sh lint` (ruff check) | **PASS** — « All checks passed! » |
| Format Python | `ruff format --check core/src sdk/src tests` | **PASS** — « 318 files already formatted » |
| Typage Python | `uv run mypy` | **PASS** — « Success: no issues found in 171 source files » |
| Typage UI | `npm run typecheck` | **PASS** |
| Lint UI | `npm run lint` | **PASS** |
| Tests UI | `npm run test` | **PASS** — 37 fichiers, 373 tests (2e exécution) |
| Tests ciblés 13-01 | `pytest tests/unit/test_ui_static.py tests/integration/test_ui_static_serving.py` | **PASS** — 9 tests |
| Suite Python complète | `scripts/run-tests.sh` | **1645 passed, 1 failed** (`test_runtime_manager_subprocess.py::...[subprocess]`), couverture 88 % ; le test échoue sous charge et **repasse isolément** (1 passed) |
| Build wheel Core | `scripts/build-core.sh` | **PASS** — `orbit_core-0.1.0-py3-none-any.whl` (536 Ko) + `orbit_sdk-1.9.0` |
| Installation wheel | venv temporaire, `pip install orbit_sdk… orbit_core…` | **PASS** — `orbit --help` fonctionne, `from orbit.core.http.static_ui import …` OK |
| Contenu wheel | inspection zip | **PASS** — 143 fichiers dont les 2 schémas JSON + `entry_points.txt` |
| Build UI | `scripts/build-ui.sh` | **PASS** — `dist/index.html`, CSS 167 Ko, JS 726 Ko (+ galerie 32 Ko) |
| Base configurable | `VITE_BASE_PATH=/ui/ npm run build` | **PASS** — `src="/ui/assets/…"` puis rebuild par défaut `src="/assets/…"` |
| Assets desktop | `scripts/prepare-desktop-assets.sh` | **PASS** — 4 fichiers, ui 0.1.0, hash `4b5ff267…` |
| Déploiement local | `ORBIT_HOME=/tmp/… scripts/deploy-local.sh --no-start` | **PASS** — venv installé, `web/index.html` + `assets/` copiés |

### Flaky connus

- `tests/integration/test_runtime_manager_subprocess.py::test_transitions_are_identical_in_both_modes[subprocess]` : échec dans la suite complète sous charge, **repasse isolément** (2,75 s).
- `ui/tests/navigation.spec.ts` (palette désactivée) : un échec sous charge lors d'une première exécution, **repasse isolément** et la suite complète UI repasse (373/373).

## 5. Critères d'acceptation

| AC | Statut | Preuve |
|---|---|---|
| AC1 — wheel pip construit et installé | **PASS** | Build + installation venv + `orbit --help` |
| AC2 — UI buildée en fichiers statiques | **PASS** | `ui/dist/index.html` + `assets/` hashés |
| AC3 — le Core sert l'UI (DEC-T04) | **PASS** | `test_ui_static.py` + `test_ui_static_serving.py` (vrai `OrbitApp`, `/` sert `index.html`, `/api/core/health` répond) |
| AC4 — versions SemVer 2.0.0 | **PASS** | `tests/compatibility/test_version_matrix.py` (constantes = pyproject) ; UI `0.1.0` |
| AC5 — assets desktop préparés/versionnés | **PASS** | `dist/desktop/ui-assets.json` (version + hash + inventaire) |
| AC6 — documentation de build complète | **PASS** | `BUILD.md` |
| AC7 — aucune documentation modifiée | **PASS** | `git status --short documentation` vide |

## 6. Écarts de structure (prompt vs dépôt réel)

| Prompt | Réalité | Traitement |
|---|---|---|
| `core/orbit/__version__.py` | `core/src/orbit/core/version.py` | Utilisé tel quel |
| `build.py` racine | Aucun | Remplacé par `scripts/build-*.sh` |
| `MANIFEST.in` | Aucun | Inutile avec hatchling : toutes les données du paquet sont incluses (vérifié dans le wheel) |
| `config/orbit.toml.default` | Absent | Les défauts viennent du schéma pydantic (`config/schema.py`) ; aucun template ajouté pour éviter une source de vérité concurrente |
| `migrations/` | Absent | Les migrations SQLite sont dans `storage/core_db.py` |
| `docs/BUILD.md` | `docs-dev/` existe | `BUILD.md` placé à la racine comme demandé §5.6 |
| `scripts/build-core.py`, `build-ui.py` | Shell | Scripts shell équivalents (`build-core.sh`, `build-ui.sh`) |
| `core/orbit/__version__.py` exposé | Constante dupliquée de `pyproject.toml` | Synchronisation déjà garantie par `test_version_matrix.py` |

## 7. Divergences documentaires / décisions

- **DEC-T15** dans le journal consolidé couvre la spécification du canal
  d'événements, qui inclut « CSP restrictive + ETag/cache » (TQ-08). La
  présente implémentation applique CSP `self` et cache/ETag standard ; aucun
  écart, mais ce n'est pas une décision CSP séparée.
- **Dépendance `orbit-sdk` du Core** : découverte pendant le test d'installation
  du wheel (le Core importe `orbit.ipc`). Ajoutée en dépendance d'exécution ;
  la publication doit donc publier les deux wheels.
- `style-src` autorise `'unsafe-inline'` (attributs `style` dynamiques de Vue) ;
  `script-src` reste strictement `'self'`, sans `unsafe-eval`.

## 8. Risques et limites

- Bundle UI monolithique ~726 Ko (avertissement Vite préexistant) : temps de
  premier chargement perfectible par découpage.
- `ORBIT_WEB_DIR` est une variable d'environnement, pas une clé
  `orbit.toml` : documenté, mais une future section de configuration serait
  plus homogène.
- Installation autonome du wheel Core impossible sans le wheel SDK tant
  qu'`orbit-sdk` n'est pas publié sur un index accessible.
- La version Core reste dupliquée (`pyproject.toml` / `version.py`) ; un test
  la protège mais un script de synchronisation serait plus robuste.
- Le client desktop (13-02) n'est pas construit (hors périmètre, Rust optionnel).
- Tests flaky sous charge (voir §4) sans lien avec les changements.

## 9. Points à décider pour la validation

- Confirmer que `orbit-sdk` doit bien être publié avec `orbit-core` (ou
  l'inclure dans le même index privé).
- Confirmer `style-src 'unsafe-inline'` (nécessaire au rendu Vue actuel) ou
  exiger la suppression des styles inline pour un CSP plus strict.
- Confirmer le service à la fois sur `/` et `/ui/` (les deux sont supportés).
