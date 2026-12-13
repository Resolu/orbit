# Rapport — Prompt 08-02 (Consommation de serveurs MCP externes)

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** — les critères AC1–AC7 sont couverts et
prouvés par des tests réels. Les deux frontières sont **acceptées comme reportées et suivies** :
le **durcissement des secrets** (rotation, masquage global, re-chiffrement, backend Vault,
rétention) appartient à **11-01**, et le **transport HTTP** des serveurs MCP externes est
post-v1 (frontière, comme en 08-01). Le minimum chiffré d'OQ-07/DEC-V25 est en place (Fernet,
keyring OS si disponible sinon clé maîtresse 0600), jamais un stockage en clair.

Revue orchestrateur : `ruff`/`format`/`mypy` verts (rejoués : 271 fichiers, 156 sources),
tests ciblés `test_secrets_manager` + `test_sdk_mcp_consumption` + `test_mcp_consumption`
**25 passed** (rejoués), `make test` complet **1401 passed, 4 warnings** (rejoué), `documentation/`
intacte, aucun commit. Risques documentés à conserver : rlimits ≠ bac à sable OS (échappement
possible, droits utilisateur conservés) ; clé maîtresse sur disque en l'absence de keyring.

## Résumé des changements

- `ctx.mcp.connect_external(McpServerSpec)` : consommation d'un serveur MCP externe par un
  plugin, via la couche Core uniquement (ARCH-002). La session retournée expose
  `list_tools()`, `call_tool()` et l'état `connected`/`disconnected`/`reconnecting`.
- Autorisation `mcp:consume:*` évaluée par le `PermissionManager` **avant tout spawn**, à
  chaque connexion et à chaque appel (refus par défaut, décision auditée).
- Une session par plugin consommateur (clé `(plugin_id, session_id)`), jamais partagée
  (MCP-CONS-002), terminée au Stop du plugin par le `LifecycleManager` (et par le pont IPC si
  l'agent meurt).
- Processus séparé par session : groupe de processus dédié, rlimits POSIX réutilisées de
  03-05 (`orbit.core.runtime.limits`), environnement **explicite uniquement**, drain borné de
  stderr, terminaison du processus **et de ses enfants** (SIGTERM puis SIGKILL bornés).
- `ctx.secrets` : stockage chiffré minimal (Fernet), clé maître depuis le keyring OS s'il est
  disponible, sinon fichier `data/core/secrets.key` (0600) ; valeurs par plugin dans
  `data/plugins/<id>/secrets.enc` (0600), jamais dans la configuration, le manifeste ou les
  logs.
- États publiés sur l'EventBus (`core.mcp.session.state`) pour l'UI de 08-03, reconnexion
  bornée avec backoff annulable, erreurs SDK canoniques.
- `documentation/` intacte ; aucun commit.

## Fichiers créés / modifiés

### Créés
- `core/src/orbit/core/mcp/consumption.py` — `McpConsumptionManager`, `ExternalMcpSession`,
  client stdio JSON-RPC, états, reconnexion, audit.
- `core/src/orbit/core/secrets/__init__.py`
- `core/src/orbit/core/secrets/manager.py` — `SecretsManager` (Fernet, keyring optionnel).
- `sdk/src/orbit/sdk/secrets.py` — `ctx.secrets` (`SecretsAccess`).
- `tests/unit/test_secrets_manager.py` — 5 tests (aller-retour, chiffré au repos, isolation,
  absence dans les logs, noms invalides).
- `tests/unit/test_sdk_mcp_consumption.py` — 9 tests (spec, double style sync/await, `repr`
  sans valeur d'env).
- `tests/integration/fake_mcp_server.py` — serveur MCP stdio factice (données de test).
- `tests/integration/test_mcp_consumption.py` — 11 scénarios d'intégration réels.
- `prompts/reports/08-02-mcp-consumption-report.md` — ce rapport.

### Modifiés
- `core/src/orbit/core/mcp/gateway.py` (paquet 08-01 non commité) — délégation de la
  consommation au gestionnaire de sessions (`connect_external`, `list_external_tools`,
  `call_external_tool`, état, fermeture, arrêt par plugin).
- `core/src/orbit/core/app.py` — construction/enregistrement de `SecretsManager` et
  `McpConsumptionManager`, câblage au gateway, à la factory et au `LifecycleManager`.
- `core/src/orbit/core/sdkhost/factory.py` + `providers.py` — provider `ctx.secrets`.
- `core/src/orbit/core/runtime/ipc_bridge.py` — méthodes IPC
  `sdk/mcp.*` (consommation) et `sdk/secrets.*`, arrêt de secours des sessions à la fermeture
  du pont.
- `core/src/orbit/core/plugins/lifecycle/manager.py` — arrêt des sessions externes au Stop.
- `core/src/orbit/core/events/model.py` — `McpSessionStateData`, événement
  `core.mcp.session.state` enregistré au catalogue.
- `core/src/orbit/core/version.py` — `ORBIT_SDK_VERSION` = 1.6.0.
- `core/pyproject.toml` + `uv.lock` — dépendance directe `cryptography>=42` (déjà présente
  transitivement via `mcp → pyjwt[crypto]` ; la résolution a été normalisée par `uv lock`).
- `sdk/src/orbit/sdk/{_host.py,context.py,__init__.py,mcp.py,host/providers.py,version.py}`,
  `sdk/pyproject.toml`, `sdk/CHANGELOG.md` — surface de consommation, `ctx.secrets`, IPC,
  SDK 1.6.0.
- `tests/unit/test_sdk_context.py`, `tests/unit/test_admin_api_settings.py`,
  `tests/unit/test_mcp_gateway.py`, `tests/integration/test_mcp_exposition.py`,
  `tests/integration/test_mcp_stdio.py`, `tests/integration/test_event_bus_wiring.py` —
  attentes mises à jour (version SDK 1.6.0, `ctx.secrets` exposé, nouveaux services dans
  l'ordre d'arrêt).

> Les ~147 modifications non commitées des phases précédentes sont préservées ;
> `git status --short documentation` est vide.

## Architecture

### Sessions dédiées par plugin (MCP-CONS-002)
`McpConsumptionManager` (Service Core `mcp-consumption`) tient un dictionnaire
`(plugin_id, session_id) → ExternalMcpSession`. Aucune API ne permet de retrouver ou de
partager la session d'un autre plugin : deux plugins recevant le même `McpServerSpec`
obtiennent deux `session_id` et **deux processus distincts** (test
`test_two_plugins_get_two_distinct_processes`). Au Stop, `LifecycleManager` appelle
`stop_plugin(plugin_id)` (borné, dans un thread) ; le pont IPC rappelle aussi l'arrêt à sa
fermeture, et le Destroy invalide le contexte SDK.

### Spawn, rlimits et terminaison (MCP-CONS-004, 17 §5)
- `subprocess.Popen` avec `start_new_session=True` (groupe de processus propre) et
  `preexec_fn=build_preexec(RuntimeLimits(...))` : `RLIMIT_AS`, `RLIMIT_NOFILE`,
  `RLIMIT_NPROC`, `nice` selon ce que la plateforme expose (mêmes mécanismes que 03-05,
  réutilisés sans duplication).
- Environnement enfant = `PATH` + **exactement** `McpServerSpec.env` : le Core ne transmet
  jamais son propre environnement (donc jamais `ORBIT_IPC_TOKEN`, etc.).
- stdin/stdout JSON-RPC ligne par ligne ; file de messages **bornée** (un serveur qui inonde
  est tronqué), stderr drainé et borné sans être loggé brut, message trop long = erreur de
  protocole explicite.
- Arrêt : fermeture de stdin, SIGTERM au groupe, attente bornée, SIGKILL au groupe, reap
  anti-zombie. Les enfants du serveur (npx…) sont dans le même groupe et sont tués avec lui
  (prouvé : pid serveur et pid enfant inexistants après le Stop).

### Autorisation (MCP-CONS-001, PERM-001/003/007)
La référence de capacité canonique est `mcp:consume:external@1` (ou
`mcp:consume:<serveur>@1`) : la grammaire `CapabilityRef` exige une version majeure, le
journal écrit `mcp:consume:external` sans `@1` (voir Divergences). À chaque connexion :
évaluation par `PermissionManager`, puis `check()` (audit `access.granted`/`access.denied`) ;
à chaque appel par défaut (`verify_per_call=True`) : même vérification immédiate après
révocation. Sans grant, **aucun spawn** n'est tenté (prouvé par l'absence du fichier pid et
l'entrée d'audit `denied`).

### Secrets (OQ-07/DEC-V25)
`SecretsManager` : clé maître depuis le keyring OS si le backend est disponible, sinon
`data/core/secrets.key` (0600, généré une fois) ; valeurs chiffrées par Fernet dans le
`secrets.enc` du plugin (0600), écriture atomique, jamais de temporaire en clair. La
transmission à un serveur externe se fait uniquement par `McpServerSpec.env` et n'est auditée
que par les **noms** des variables. Reporté à 11-01 : rotation, masquage global, re-chiffrement,
backend Vault, politique de rétention.

### États et erreurs
`connected` / `disconnected` / `reconnecting` (compteur de tentatives, backoff exponentiel
linéaire annulable par `close`), événement `core.mcp.session.state` sur l'EventBus, incidents
audités. Erreurs SDK : `PermissionDenied` (autorisation), `OperationTimeout` (appel/handshake),
`CapabilityUnavailable` (commande invalide, sortie illisible, reconnexion épuisée).

## Tests exécutés et résultats exacts

| Commande | Résultat |
|---|---|
| `uv run ruff check core/src sdk/src tests` | **All checks passed!** |
| `uv run ruff format --check core/src sdk/src tests` | **270 files already formatted** |
| `uv run mypy` | **Success: no issues found in 156 source files** |
| `uv run pytest tests/unit/test_secrets_manager.py tests/unit/test_sdk_mcp_consumption.py tests/integration/test_mcp_consumption.py` | **25 passed** |
| Suites impactées (MCP, permissions, lifecycle, SDK context, IPC, host agent, event bus) | **138 passed** (dont les 25 nouveaux), aucune régression |
| `tests/integration/test_runtime_manager_subprocess.py` | **11 passed** en 26,98 s |
| `make test` (1er passage) | **1391 passed, 1 failed** : `test_event_bus_wiring::test_bus_stops_before_the_http_server` — attente obsolète (deux nouveaux services), corrigée |
| `make test` (2e passage) | interrompu (run concurrent faussé par des éditions en cours) |
| `make test` (3e passage, code final) | **1400 passed, 1 failed** en 400,58 s : `test_plugin_manager_integration::TestFacadeGuarding::test_facade_timeout_is_reported_and_never_cancels_the_transition` (timing, flaky connu) |
| Relance isolée du test flaky | **1 passed** en 1,25 s |

Échecs rencontrés honnêtement : le premier passage a révélé une assertion d'ordre d'arrêt à
mettre à jour (corrigée, pas un bug produit) ; un test subprocess de 03-05 a échoué sous
charge dans une exécution intermédiaire puis est repassé isolément ; le test de timing
PluginManager échoue sous charge et passe isolément. Aucun échec n'a été caché.

## Mapping AC1–AC7

| AC | Statut | Preuve |
|---|---|---|
| AC1 `connect_external` + `list_tools`/`call_tool` | **PASS** | `test_connect_list_and_call_after_grant` (serveur stdio réel, outil `echo`, résultat JSON) |
| AC2 aucune connexion sans grant, vérifiée à chaque connexion, preuve d'audit | **PASS** | `test_refusal_without_permission_happens_before_spawn` (`PermissionDenied` avant spawn, aucun fichier pid, audit `denied` sur `mcp:consume:external@1`) + `test_revocation_mid_use_is_effective_immediately` |
| AC3 Stop termine processus et enfants, aucune session survivante | **PASS** | `test_stop_terminates_process_and_children` (pid serveur et pid enfant morts, nouvelle session au redémarrage) |
| AC4 processus séparé, rlimits effectives, pas de partage | **PASS** | `test_two_plugins_get_two_distinct_processes` (pids différents, arrêt de l'un n'affecte pas l'autre) ; audit `connect` : `RLIMIT_AS` et `RLIMIT_NOFILE` appliqués |
| AC5 secrets chiffrés via `ctx.secrets`, jamais config/logs | **PASS** | `test_secret_value_never_plaintext` (scan des logs, du fichier chiffré et de tout le home) + `test_values_are_encrypted_at_rest` + `test_value_never_logged` |
| AC6 états sur l'EventBus, consommables par l'UI | **PASS** | `test_state_events_are_published` (abonnement au bus : `connected` puis `disconnected`) ; événement au catalogue |
| AC7 audit de toutes les connexions, appels et arrêts ; doc intacte ; aucun commit | **PASS** | assertions d'audit `connect`/`call_tool`/`stop`/`secret_transmission` ; `git status documentation` vide ; aucun commit |

## Mapping des tests §8

- serveur factice fourni par les tests : `tests/integration/fake_mcp_server.py` ;
- connexion après grant, `list_tools`, `call_tool` : AC1 ;
- session coupée au Stop, enfants inclus, nouvelle session au redémarrage : AC3 ;
- refus sans permission avant spawn + audit : AC2 ;
- révocation en cours d'usage : AC2 ;
- crash serveur → `disconnected` + reconnexion bornée : `test_crash_reconnects_are_bounded`
  (2 tentatives = `max_reconnect_attempts`, échecs audités, état final `disconnected`) ;
- timeout d'appel → `OperationTimeout`, processus terminé : `test_call_timeout_terminates_process` ;
- secrets jamais en clair : AC5 ;
- deux plugins / même serveur : AC4 ;
- commande invalide : `test_invalid_command_fails_cleanly` (`CapabilityUnavailable`, pas de hang) ;
- sortie illisible traitée comme donnée/erreur : `test_garbage_output_is_an_error_never_executed`
  (`CapabilityUnavailable`, jamais interprétée).

## Risques (17 §5, documentés honnêtement)

- **Les rlimits ne sont pas un bac à sable** (ARCH-007) : le serveur externe garde les droits de
  l'utilisateur, peut lire les fichiers accessibles, ouvrir des sockets et, s'il crée sa propre
  session (`setsid`), échapper au kill de groupe. Les limites posées (AS, NOFILE, NPROC, nice)
  atténuent les abus de ressources, pas une compromission.
- **`preexec_fn` dans un processus multi-threadé** : hérité de la pratique de 03-05 ; le risque
  de deadlock après `fork` existe en théorie (documenté par la bibliothèque standard).
- **Le serveur externe voit ses secrets** transmis par `env` : c'est le but, mais ils sont en clair dans
  l'environnement du processus tiers. Aucun masquage global des logs n'est ajouté ici (11-01).
- **Clé maître sur disque** quand le keyring OS est absent : un attaquant local du même compte
  peut lire la clé ; le chiffrement protège contre une fuite du seul `secrets.enc`/backup.
- **Sortie non fiable** : bornée et parsée comme donnée, mais un serveur peut encore renvoyer des
  contenus trompeurs (prompt injection) ; c'est au plugin consommateur de ne jamais exécuter un
  résultat. Le Core ne l'interprète jamais comme instruction.
- **Reconnexion** : bornée et annulable ; le backoff n'est pas persisté entre appels.
- **HTTP** : non implémenté (frontière post-v1) ; `connect_external` refuse un transport `http`.

## Écarts et limites

1. **Durcissement des secrets reporté à 11-01** : rotation, masquage global, re-chiffrement,
   Vault, rétention. Le minimum d'OQ-07 est ici, jamais du clair.
2. **Transport HTTP externe non implémenté** (post-v1, comme le transport HTTP d'exposition en 08-01).
3. **`ctx.mcp` en mode subprocess** : la consommation et `ctx.secrets` sont relayées par IPC ;
   l'enregistrement MCP de 08-01 reste non relayé (limite préexistante, refus explicite
   `CapabilityUnavailable` plutôt qu'un faux succès).
4. **Client MCP maison minimal** (JSON-RPC stdio) plutôt que le client du SDK `mcp` : ce choix
   garde la main sur le groupe de processus, les rlimits, les timeouts et la borne mémoire ; le
   SDK officiel reste la dépendance d'exposition de 08-01.
5. Aucune UI (08-03) : seuls les événements `core.mcp.session.state` sont émis.

## Divergences documentaires (proposées, jamais appliquées)

- `12-permissions-and-authorization.md` §3 et `13-mcp-gateway.md` §4 écrivent
  `mcp:consume:external` ; la grammaire `CapabilityRef` exige `<kind>:<provider>:<name>@<major>`.
  Proposition : documenter la forme canonique `mcp:consume:external@1` (le manager accepte
  aussi `mcp:consume:<serveur>@1` et toute version majeure présente en grant). `documentation/`
  n'a pas été modifiée.
- `07-plugin-sdk.md` §3.8 déclare `connect_external(...) -> McpClientSession` (synchrone) alors
  que `13-mcp-gateway.md` §4 montre `await connect_external(...)` : l'implémentation accepte les
  deux styles (session et retours « awaitables »), donc aucune des deux documentations n'est
  fausse.

## Décisions humaines nécessaires

- Confirmer la forme canonique `mcp:consume:external@1` (ou une autre) pour les grants.
- Valider le report explicite du durcissement secrets à 11-01 et du transport HTTP.
- Valider la dépendance directe `cryptography` (déjà transitive) et la normalisation induite de `uv.lock`.
- Valider le choix de tests dans `tests/unit/` + `tests/integration/` (le prompt citait
  `tests/mcp/consumption/`, arborescence inexistante dans ce dépôt).

## Vérifications finales

- `documentation/` : **intacte** (`git status --short documentation` vide).
- Aucun commit, push, stash, checkout ou reset exécuté ; toutes les modifications restent dans
  l'arbre de travail.
