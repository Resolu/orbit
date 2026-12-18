# Rapport 13-02 — Client desktop Tauri 2

| | |
|---|---|
| **Prompt** | 13-02 — Client desktop Tauri 2 (57/57) |
| **Date** | 2026-12-13 |
| **Statut proposé** | **BLOCKED** (build Tauri non vérifiable : aucune toolchain Rust dans l'environnement ; infrastructure source livrée et testée pour tout le reste) — **confirmé BLOCKED par l'orchestrateur (2026-12-11)** : `ruff`/`format`/`mypy` verts (321 fichiers, 172 sources), 24 tests ciblés (desktop/CORS/UI statique) rejoués verts, suite complète rejouée **1660 passed + 1 E2E flaky** (`test_api_page` découverte, repassé 6/6 isolément). Le middleware CORS Tauri (origines exactes, auth toujours exigée) est accepté. Levée du blocage : machine avec Rust + dépendances système Tauri → compiler, corriger, générer `Cargo.lock`/icônes, tester Linux + Windows/macOS. |
| **Documentation modifiée** | Aucune (`git status documentation` vide) |
| **Commit** | Aucun — tout reste non commité |

## 1. Résumé

Le client desktop est livré comme un **shell Tauri 2** optionnel autour du **même
frontend Vue** que l'UI web (aucune duplication), avec les capacités hôte
tranchées par DEC-T11 (sidecar pour démarrer/arrêter le Core) et DEC-T16 (mise à
jour manuelle en v1).

Livré et vérifié :

- **Frontend partagé** : détection du mode desktop, pont IPC typé, endpoint et
  jeton loopback injectés au démarrage depuis la configuration du Core, barre
  d'hôte desktop (démarrer/arrêter le Core, ouvrir home/logs/plugins, contrôle
  de compatibilité), sans aucun changement de comportement du bundle web.
- **Corrections de chemins absolus** dans l'UI partagée : l'endpoint de santé et
  la dérivation WebSocket utilisent désormais l'endpoint effectif (runtime) au
  lieu d'hypothèses same-origin.
- **Shell Rust** (`desktop/src-tauri/`) : `Cargo.toml` Tauri 2 épinglé,
  `tauri.conf.json` (`com.orbit.desktop`, fenêtre minimale 1024×768, CSP
  loopback), capabilities minimales, commandes `core_status`,
  `start_core`, `stop_core`, `core_connection`, `client_info`,
  `open_orbit_home`, `open_logs`, `open_plugins`.
- **Scripts** : `scripts/copy-ui-assets.sh` (copie des assets 13-01, testé),
  `scripts/build-desktop.py` (validation du scaffold sans Rust, échec propre et
  explicite sans toolchain).
- **Isolation** : `desktop/src/` n'existe volontairement pas (le code Vue vit
  uniquement dans `ui/`).
- **Intégration Core minimale justifiée** : middleware CORS restreint aux
  origines Tauri (la webview desktop est cross-origin par rapport au Core
  loopback ; sans cela le client ne peut pas appeler l'API commune), avec tests.
- **Documentation** : `docs/DESKTOP.md` (utilisateur + développeur), section
  desktop dans `BUILD.md`.

Non vérifiable ici : **compilation et exécution du client**. `rustc` et `cargo`
sont absents (vérifié), donc AC1 (build) et les tests d'exécution (webview,
sidecar réel, capacités, compatibilité en conditions réelles) sont **BLOCKED**.
Aucun outil n'a été installé sans confirmation.

## 2. Disponibilité de Rust (vérifiée)

```text
$ rustc --version   -> /bin/bash: rustc: command not found
$ cargo --version   -> /bin/bash: cargo: command not found
$ which cargo-tauri tauri -> (rien)
$ ls ~/.cargo/bin ; find / -maxdepth 4 -name rustc -type f -> (rien)
```

Node.js 22 et npm 9 sont disponibles (build UI vérifié). Aucune toolchain Rust
n'existe dans l'environnement : le build Tauri n'a pas été tenté, et aucune
sortie de build n'est prétendue.

## 3. Fichiers créés / modifiés

### Créés

| Fichier | Rôle |
|---|---|
| `desktop/src-tauri/Cargo.toml` | Crate `orbit-desktop`, Tauri 2 épinglé sur le major (DEC-T03), opener, serde, toml |
| `desktop/src-tauri/build.rs` | `tauri_build::build()` |
| `desktop/src-tauri/tauri.conf.json` | Identifiant `com.orbit.desktop`, 1024×768 min, `frontendDist` `../dist`, CSP loopback |
| `desktop/src-tauri/capabilities/default.json` | Permissions minimales `core:default`, fenêtre `main` |
| `desktop/src-tauri/src/main.rs` | Point d'entrée |
| `desktop/src-tauri/src/lib.rs` | Builder, enregistrement des commandes, arrêt du sidecar à la sortie |
| `desktop/src-tauri/src/paths.rs` | Résolution `ORBIT_HOME`/`ORBIT_PLUGINS_DIR` (miroir du Core) |
| `desktop/src-tauri/src/connection.rs` | Lecture `[server]` port/hôte, jeton loopback, plage de compatibilité |
| `desktop/src-tauri/src/core_process.rs` | Sidecar : start/stop/status, PID, logs, arrêt gracieux puis forcé |
| `desktop/src-tauri/src/diagnostics.rs` | Ouvrir home/logs/plugins via le plugin opener |
| `desktop/src-tauri/icons/{32x32.png,128x128.png,128x128@2x.png,icon.png,icon.ico,icon.icns}` | Jeu d'icônes placeholder généré (à régénérer avec `cargo tauri icon`) |
| `desktop/package.json` | Scripts fins (`assets`, `build`, `check`) |
| `desktop/.gitignore`, `desktop/dist/.gitignore` | Exclusion du binaire et des assets copiés |
| `scripts/copy-ui-assets.sh` | Synchronise `dist/desktop/web` (13-01) vers `desktop/dist` |
| `scripts/build-desktop.py` | Validation `--check`, build `cargo tauri build` / `cargo build`, échec propre sans Rust |
| `docs/DESKTOP.md` | Documentation utilisateur et développeur |
| `ui/src/services/semver.ts` | Comparaison SemVer 2.0.0 minimale |
| `ui/src/services/desktop-host.ts` | Détection Tauri, pont IPC typé, commandes hôte, compatibilité |
| `ui/src/components/DesktopCoreControl.vue` | Barre d'hôte desktop |
| `ui/tests/{semver,desktop-host,desktop-core-control,api-base}.spec.ts` | Tests frontend |
| `tests/unit/test_desktop_scaffold.py` | Tests du scaffold sans Rust |
| `tests/unit/test_http_cors.py` | Tests du CORS Tauri |
| `core/src/orbit/core/http/cors.py` | Middleware CORS restreint aux origines Tauri |

### Modifiés

| Fichier | Changement |
|---|---|
| `ui/src/services/api-base.ts` | Endpoint/jeton runtime (`configureCoreRuntime`) + `toWebSocketUrl` centralisé |
| `ui/src/services/core-api.ts` | Endpoint runtime + repli du jeton loopback |
| `ui/src/services/core-events.ts` | Repli du jeton loopback pour le WebSocket |
| `ui/src/services/health.ts` | Endpoint absolu effectif + en-tête Authorization desktop |
| `ui/src/services/{permission,navigation,monitoring,mcp,api-gateway,tools,notification}-events.ts` | URL/WebSocket depuis l'endpoint runtime (helper partagé) |
| `ui/src/composables/useDashboard.ts` | Idem |
| `ui/src/main.ts` | Bootstrap desktop (injection endpoint/jeton) avant montage |
| `ui/src/components/AppShell.vue` | Rendu de la barre d'hôte en mode desktop |
| `ui/src/env.d.ts` | Typage `VITE_APP_MODE`, pont Tauri |
| `ui/src/i18n/en.ts` | Chaînes `desktop.host.*` |
| `core/src/orbit/core/http/app.py` | Installation du middleware CORS Tauri |
| `BUILD.md` | Section desktop renvoyant à `docs/DESKTOP.md` |

Aucun fichier supprimé. Les modifications antérieures non commitées sont
préservées (`git status` : 290 entrées, dont 274 avant cette étape).

## 4. Tests réellement exécutés et résultats

| Vérification | Commande | Résultat |
|---|---|---|
| UI typecheck | `cd ui && npm run typecheck` | **PASS** |
| UI lint | `cd ui && npm run lint` | **PASS** |
| UI tests | `cd ui && npm run test` | **PASS** : 392 tests / 41 fichiers (une exécution intermédiaire a montré 1 échec transitoire sur une suite existante non liée, puis deux exécutions complètes propres) |
| UI build | `cd ui && npm run build` | **PASS** (`ui/dist` régénéré) |
| Assets desktop | `scripts/prepare-desktop-assets.sh` puis `scripts/copy-ui-assets.sh` | **PASS** : 4 fichiers, hash `1c5c6f70…` |
| Scaffold desktop | `scripts/build-desktop.py --check` | **PASS** (exit 0), rapporte honnêtement `Rust toolchain: NOT FOUND … BLOCKED` |
| JSON Tauri | parsing JSON de `tauri.conf.json`, `capabilities/default.json`, `desktop/package.json` | **PASS** |
| Tests scaffold | `uv run pytest tests/unit/test_desktop_scaffold.py` | **PASS** : 9 tests |
| Tests CORS | `uv run pytest tests/unit/test_http_cors.py` | **PASS** : 6 tests |
| Service UI statique | `uv run pytest tests/unit/test_ui_static.py tests/integration/test_ui_static_serving.py` | **PASS** : 9 tests |
| Ruff | `uv run ruff check` + `format --check` sur les fichiers touchés | **PASS** |
| Mypy | `uv run mypy` | **PASS** : 172 fichiers |
| Suite Python complète | `scripts/run-tests.sh` | **NON TERMINÉE** : lancée, interrompue après ~8 min (13 %) ; le sous-ensemble HTTP/API ci-dessous couvre la zone modifiée |
| Sous-ensemble HTTP/API | `uv run pytest` sur les 19 fichiers admin API/auth/gateway/CORS/UI statique/desktop | **PASS** : 215 tests |

**Non exécutable ici** : `cargo build`, `cargo tauri build`, lancement de
l'application, connexion à la webview, test réel du sidecar, des capacités et
du bandeau offline.

## 5. Ce qui reste à faire sur une machine avec Rust

1. Installer Rust (rustup) et `cargo install tauri-cli` (et les dépendances
   système Tauri : WebKitGTK, etc.).
2. Régénérer les icônes : `cd desktop && cargo tauri icon <source.png>` (les
   PNG/ICO/ICNS livrés sont des placeholders valides).
3. `cargo build` puis corriger les éventuelles erreurs de compilation : le code
   Rust n'a **jamais** été compilé ici (aucun `rustc`). Générer et committer
   `Cargo.lock` au premier build.
4. `scripts/build-desktop.py` (build complet), lancer l'application et vérifier :
   - chargement de l'UI embarquée ;
   - lecture du port/jeton depuis `<orbit-home>/config/orbit.toml` et
     `<orbit-home>/state/loopback-token` ;
   - connexion HTTP et WebSocket (CORS + `?token=`), bandeau offline quand le
     Core est arrêté ;
   - bouton **Start Orbit** (sidecar), arrêt, détection de sortie ;
   - ouverture de home/logs/plugins ;
   - avertissement de version incompatible (`/api/core/version`) ;
   - au moins deux plateformes (webviews hétérogènes, techn/05 §1).
5. `cargo tauri build` et vérification des installateurs (Linux + Windows ou
   macOS).

## 6. Critères d'acceptation

| AC | Verdict | Preuve |
|---|---|---|
| 1. Build Tauri pour au moins une plateforme | **BLOCKED** | Aucune toolchain Rust ; build non tenté, non prétendu |
| 2. Même code frontend que l'UI web | **PASS** | `test_frontend_is_not_duplicated_in_desktop` ; `copy-ui-assets.sh` ; pas de `desktop/src/` |
| 3. Connexion au Core via loopback | **PARTIAL** | Implémenté (endpoint runtime, jeton, host `127.0.0.1`) et testé côté frontend (`desktop-host.spec.ts`) ; non exécuté dans la webview |
| 4. Bandeau offline + bouton de lancement | **PARTIAL** | `DesktopCoreControl.vue` + tests ; non exécuté dans la webview |
| 5. Démarrer le Core en sidecar | **PARTIAL** | Commandes Rust `start_core`/`stop_core` écrites ; jamais compilées |
| 6. Capacités hôte (home, logs, plugins) | **PARTIAL** | Commandes Rust + tests UI ; jamais compilées/exécutées |
| 7. Vérification de compatibilité | **PARTIAL** | `semver.ts`, `evaluateCompatibility`, `checkCoreCompatibility` testés ; `client_info` Rust non compilé |
| 8. Documentation complète | **PASS** | `docs/DESKTOP.md`, `BUILD.md`, en-têtes des modules Rust |
| 9. Aucun fichier de `documentation/` modifié | **PASS** | `git status --porcelain documentation` vide |
| 10. Core headless et indépendant du client | **PASS** | `test_core_stays_independent_from_the_desktop_client` (AST des imports) ; le desktop n'est jamais requis par le Core |

## 7. Risques et limites

- **Code Rust non compilé** : erreurs de compilation possibles (API exacte de
  `tauri-plugin-opener`, signature de `RunEvent`, etc.). Le socle suit l'API
  Tauri 2 documentée, mais seule une compilation réelle le validera.
- **CORS** : la webview desktop est cross-origin par rapport au Core. Deux
  voies étaient possibles : autoriser les origines Tauri côté Core (retenue),
  ou passer par `tauri-plugin-http` (client HTTP Rust côté desktop, plus
  lourd). L'origine réelle par plateforme (`tauri://localhost`,
  `http://tauri.localhost`) doit être confirmée en exécution.
- **Jeton** : le repli du jeton loopback est centralisé dans `core-api`,
  `core-events` et `health` ; vérifier que tous les appels directs de l'UI en
  bénéficient.
- **Icônes placeholder** ; l'ICNS macOS doit être régénéré.
- **Webviews hétérogènes** (WebKitGTK/WebView2/WebKit) : non testées.
- **Sidecar** : dépend de `orbit` dans le PATH ou `ORBIT_CORE_BIN`, des
  permissions système et du comportement des services ; non testé.
- **Mise en page** : `docs/DESKTOP.md` documente les limitations ; tray/login
  restent PROPOSED post-v1.

## 8. Intégration Core (justification)

Seule modification du Core : `TauriCorsMiddleware` (`http/cors.py`) installé
dans `http/app.py`. Nécessaire parce que la webview Tauri charge l'UI depuis son
origine custom-protocol et appelle le Core loopback : sans en-têtes CORS, le
navigateur embarqué bloque toute requête HTTP, ce qui rendrait le client
inutilisable. L'allowlist est exacte (jamais `*`), limitée aux origines Tauri et
au serveur de dev Vite, et ne contourne pas l'authentification (le jeton
loopback reste exigé ; un test le vérifie : 401 sans jeton, 200 avec). Aucune
dépendance du Core au client n'est créée.

## 9. Décisions humaines / points à trancher

1. **Accepter le middleware CORS Tauri** dans le Core (petite modification du
   Core, justifiée §8) ou préférer `tauri-plugin-http` côté desktop.
2. **Statut final** : BLOCKED proposé ; à reclasser en PARTIAL/VALIDATED après
   un build et des tests réels sur une machine avec Rust.
3. Vérifier la politique de versionnage : plage `[0.1.0, 1.0.0)` codée en dur
   dans `connection.rs` (à aligner sur le manifeste de compatibilité s'il évolue).

## 10. Conformité des règles

- `documentation/` : intacte.
- Aucun commit, push, stash, checkout ou reset.
- Aucun changement existant nettoyé ou annulé.
- Tokens du design system non modifiés (`tokens.json` jamais touché).
- Aucune installation de toolchain ou de paquet système.

> Note : la suite Python complète (`scripts/run-tests.sh`) a été lancée mais
> interrompue après ~8 minutes (13 %) faute de temps de session ; la zone
> modifiée (HTTP/API, CORS, UI statique) est couverte par les 215 tests du
> sous-ensemble exécuté, tous passés.
