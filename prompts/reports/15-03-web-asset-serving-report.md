# 15-03 — Ticket de session et service statique des assets de plugin (compte rendu)

| | |
|---|---|
| **Prompt** | 15-03 (phase 15 — extensibilité de l'UI des plugins) |
| **Statut proposé** | **VALIDATED** (proposé) |
| **Décision directrice** | 2026-12-18 : modèle hybride ; iframe sandboxée à origine opaque, pont `orbit.ui.bridge/1` |
| **Spécification de référence** | `prompts/reports/15-01-plugin-web-ui-spec.md` (VALIDATED) — fait foi en cas de divergence |
| **Documentation** | `documentation/` **intacte** (DEC-J05) ; aucun commit, push, stash, checkout ou reset |

---

## 1. Résumé

Implémentation côté Core du service d'assets des vues web :

- **Registre de sessions** en mémoire, thread-safe : ticket de 32 octets CSPRNG (43 caractères base64url), **seul le digest SHA-256 est conservé**, comparaison `hmac.compare_digest` ; TTL glissant de 15 min, renouvellement par le Host, plafond absolu de 8 h, inactivité de 30 min, quotas 4/vue · 16/plugin · 64/Core, quota d'octets 100 Mio/session, seau à jetons 200 req/s (rafale 400), fenêtre de 30 tickets invalides/min par adresse cliente.
- **Révocation** au Stop/désactivation/désinstallation (événement `plugin.*.state.changed` quittant les états serveur) et au retrait d'une vue (`ui.navigation.changed` `removed`) ; événements `plugin.<id>.ui.web_session.opened/closed` ajoutés au catalogue typé.
- **Routes** : `POST …/web-session` (jeton loopback, permission CUI-317 sans cache, audit sans ticket, `Cache-Control: no-store`), `POST …/renew`, `DELETE …` idempotent, et `GET/HEAD /api/plugins/{plugin_id}/ui/web/{ticket}/{asset_path}` **sans authentification d'administration et sans principal**.
- **Service d'assets confiné** : résolution normative §5.5 (une seule décodification, liste blanche de caractères, refus de `..`, `\`, NUL, absolu, double encodage, noms de périphériques, profondeur > 16), parcours par descripteurs `O_NOFOLLOW` composant par composant, vérification finale `/proc/self/fd` sous la racine, liste blanche MIME, en-têtes de sécurité et CSP §4.5, refus uniforme 404.
- **Runtime `__orbit__`** servi depuis le paquet du Core, jamais du dossier du plugin : `bridge.js` (handshake nonce/MessagePort, `orbit.request`, helpers, application du thème), `theme.css` (tokens sémantiques Dark Hybrid), `fonts.css` (`@font-face` alias stables).
- **Câblage** `app.py` : composant `web-sessions`, `server.app.state.web_sessions`, `plugins_dir` résolu par `OrbitPaths`, origine publique calculée depuis `server.host/port` (jamais l'en-tête `Host`).

## 2. Fichiers

### Créés

| Fichier | Rôle |
|---|---|
| `core/src/orbit/core/ui/web_assets.py` | Registre de sessions/tickets, service d'assets confiné, runtime, filtres de rédaction, en-têtes |
| `core/src/orbit/core/ui/web_runtime/bridge.js` | Runtime enfant `orbit.ui.bridge/1` (handshake, requêtes, thème, événements, resize) |
| `core/src/orbit/core/ui/web_runtime/theme.css` | Tokens sémantiques Dark Hybrid **générés** depuis `documentation/design-system/tokens/tokens.json` (voir `scripts/generate-web-theme.py`) |
| `core/src/orbit/core/ui/web_runtime/fonts.css` | `@font-face` du design system (alias stables, sources locales) |
| `scripts/generate-web-theme.py` | Générateur de `theme.css` depuis la source unique des tokens (même dérivation de nom que `ui/scripts/token-pipeline.mjs`), avec mode `--check` |
| `tests/unit/test_web_assets.py` | 52 tests : ticket/hash, TTL, renouvellement, plafond, inactivité, quotas, octets, débit, concurrence, validation de chemin, rédaction |
| `tests/unit/test_plugin_ui_routes.py` | 17 tests : routes de session sur vraie application FastAPI + vrai `CoreAdminApi`, en-têtes, HEAD, runtime, non-écrasement, séparation ticket/jeton |
| `tests/security/test_web_assets_security.py` | 28 tests : traversée, symlinks, autre plugin, fichiers du Core, ticket falsifié/expiré/révoqué, namespace réservé, MIME, méthode, débit, API d'administration |
| `tests/integration/test_web_view_serving.py` | 1 scénario réel : `OrbitApp` + plugin web installé → session servie → Stop → 404 → réactivation → nouvelle session |
| `prompts/reports/15-03-web-asset-serving-report.md` | Le présent rapport |

### Modifiés

| Fichier | Changement |
|---|---|
| `core/src/orbit/core/ui/web.py` | Constantes partagées documentées : TTL, inactivité, plafond 8 h, quotas de sessions/octets, débit, bornes de chemin, fenêtre de tickets invalides |
| `core/src/orbit/core/api/plugin_ui_routes.py` | Routes `web-session` (POST/renew/DELETE) et route d'assets `GET/HEAD` (toutes méthodes déclarées pour un 405 explicite), dépendance `web_sessions` |
| `core/src/orbit/core/app.py` | Construction/enregistrement du `WebSessionRegistry` (dernier composant), câblage `server.app.state.web_sessions`, résolveur de vues = `UiBridge.views`, état plugin = registre, permission = `PermissionManager.evaluate("user", …)` |
| `core/src/orbit/core/events/model.py` | `UiWebSessionOpenedData`, `UiWebSessionClosedData` et leurs motifs au catalogue |
| `tests/integration/test_event_bus_wiring.py` | Ordre d'arrêt attendu complété (`web-sessions` s'arrête en premier) — conséquence directe de l'enregistrement du nouveau composant |

`documentation/` n'a pas été touchée ; `next_step.md` non touché.

## 3. Décisions

1. **Pas de seconde décodification.** Starlette décode déjà une fois le paramètre de chemin. `validate_asset_path` applique donc les règles §5.5 sur la valeur reçue et refuse tout `%` restant (preuve de double encodage) au lieu de rappeler `unquote` (qui aurait décodé deux fois).
2. **Confinement par descripteurs.** `os.open(segment, O_NOFOLLOW | O_DIRECTORY?, dir_fd=parent)` composant par composant, `fstat` pour exiger un fichier régulier, puis vérification `/proc/self/fd` que le descripteur final est sous la racine résolue (défense en profondeur de l'étape 9, non disponible hors Linux : le parcours `O_NOFOLLOW` reste la barrière).
3. **Quotas de sessions : 429, sans éviction.** La spécification §5.2 (WEB-SESSION-004) fait foi : au-delà des limites, `POST` répond 429 `RATE_LIMITED` avec `Retry-After: 1` et `details.reason = "session-limit"` ; jamais d'éviction silencieuse (divergence avec le prompt, §5).
4. **`Cross-Origin-Resource-Policy: cross-origin`** (spéc. §5.7) et non `same-origin` : l'origine de l'iframe est opaque, `same-origin` bloquerait tous les assets. Divergence avec le prompt signalée.
5. **`Cache-Control: no-store` systématique** (spéc. §5.7, WEB-ASSET-004) plutôt que HTML `no-store` + assets hashés immuables/ETag du prompt. L'ETag reste optionnel et n'est pas émis.
6. **Runtime avant disque.** Dès que le premier segment est `__orbit__`, la résolution se fait dans la liste blanche du paquet Core (`bridge.js`, `theme.css`, `fonts.css`) ; le dossier `__orbit__` du plugin n'est jamais lu (prouvé par un test qui y place un faux runtime).
- **Page d'entrée** : `asset_path` vide sert `web.entry` ; `.html` n'est servi que pour l'entrée exacte ou un `index.html` de dossier ; jamais de listing, jamais de redirection.
7. **Permission de navigation par `evaluate`.** La consultation CUI-317 n'est jamais auditée (comme la consultation admin de 05-04) ; l'ouverture de session est auditée explicitement (`web_session.opened`, `session_id`/`plugin_id`/`view_id`, jamais le ticket) et les fermetures aussi (`web_session.closed` + raison).
8. **Événements typés ajoutés au catalogue.** Sans déclaration, `plugin.<id>.ui.web_session.*` aurait été un type inconnu ; deux modèles minimaux (aucun ticket, contenu ni thème) et leurs motifs sont enregistrés.
9. **Aucune tâche de purge périodique.** `purge_expired()` est appelé à la création et à la résolution : suffisant pour libérer les quotas, sans tâche de fond supplémentaire.
10. **Thème généré, pas écrit à la main.** `theme.css` est produit par `scripts/generate-web-theme.py` depuis `documentation/design-system/tokens/tokens.json` (source unique TOKEN-003), avec la même dérivation `--orbit-*` que `ui/scripts/token-pipeline.mjs` : seuls les tokens sémantiques sont exposés (les primitives sont résolues en valeurs littérales, §7.3), les alias de densité sont inclus, et `--check` détecte toute dérive. Le thème vivant de l'utilisateur reste appliqué au runtime par le pont (`theme.changed`) dans `<style id="orbit-theme-values">`.

## 4. Tests exécutés et résultats exacts

| Commande | Résultat |
|---|---|
| `uv run pytest tests/unit/test_web_assets.py tests/unit/test_plugin_ui_routes.py tests/security/test_web_assets_security.py tests/integration/test_web_view_serving.py tests/integration/test_event_bus_wiring.py -q` (avant correction de revue) | **102 passed** (52 + 17 + 28 + 1 + 4) |
| `uv run pytest tests/unit/test_ui_static.py tests/integration/test_ui_static_serving.py tests/unit/test_event_model.py tests/unit/test_view_descriptors.py tests/unit/test_ui_bridge.py tests/unit/test_ui_bridge_web.py tests/unit/test_admin_api_navigation.py tests/unit/test_app_state.py -q` | **63 passed** |
| `node --check core/src/orbit/core/ui/web_runtime/bridge.js` | OK |
| `scripts/run-tests.sh lint` (avant correction) | OK |
| `scripts/run-tests.sh` (suite complète, 1re exécution, avant correction) | **1 792 passed, 3 failed**, 4 warnings, 548,81 s |
| `scripts/run-tests.sh` (suite complète, exécution finale, avant correction) | **1 794 passed, 1 failed**, 4 warnings, 545,39 s |
| **Après correction** : suite ciblée 15-03 + câblage | **102 passed** (8,78 s) |
| **Après correction** : `test_crash_is_confined_and_publishes_process_killed` | **1 passed** (3,13 s) |
| **Après correction** : `scripts/generate-web-theme.py --check` | `theme.css is up to date` |
| **Après correction** : `scripts/run-tests.sh lint` | OK (`ruff check`, `ruff format --check`, `mypy` : 174 fichiers source) |

### 4.1 Correction de revue (orchestrateur)

Mon insertion des deux classes `UiWebSessionOpenedData`/`UiWebSessionClosedData` dans `core/src/orbit/core/events/model.py` avait été faite **au milieu** de `ProcessKilledData` : la ligne `details: dict[str, Any] = Field(default_factory=dict)`, qui appartient à `ProcessKilledData` (visible à HEAD), s'est retrouvée rattachée à `UiWebSessionClosedData`. C'était une **régression de mon travail**, pas un échec pré-existant : `test_crash_is_confined_and_publishes_process_killed` échouait avec `KeyError: 'details'`. Correction : `details` est remis dans `ProcessKilledData`, les deux nouvelles classes sont placées **après** lui. Le test de régression passe désormais (**1 passed**). Les deux exécutions complètes du tableau ont eu lieu avant cette correction.

Autres corrections de revue :

- `theme.css` n'est plus écrit à la main : il est généré depuis `documentation/design-system/tokens/tokens.json` par `scripts/generate-web-theme.py` (191 tokens sémantiques, primitives résolues en valeurs littérales, alias de densité inclus, mode `--check`).
- États de service : seuls `ACTIVE` et `PAUSED` servent les assets (spec §5.4/§5.10, déjà appliqué). Le cas `DEGRADED` (running + warning) n'est pas tranché par la spécification : une proposition **H18** a été ajoutée à `prompts/reports/documentation-corrections.md`, le contrat n'a pas été changé.

## 5. Divergences prompt ↔ spécification

La spécification 15-01 fait foi ; les points suivants méritent un arbitrage :

1. **CORP** : prompt `same-origin`, spéc. §5.7 `cross-origin`. Appliqué : `cross-origin` (obligatoire avec une origine opaque).
2. **Cache** : prompt HTML `no-store`, assets hashés `immutable`, sinon ETag ; spéc. §5.7/WEB-ASSET-004 `no-store` systématique. Appliqué : `no-store` partout, sans ETag.
3. **Saturation des quotas de sessions** : prompt « la plus ancienne inactive est fermée » ; spéc. WEB-SESSION-004 « 429, jamais d'éviction silencieuse ». Appliqué : 429 avec `Retry-After: 1`.

## 6. Critères d'acceptation

| # | Verdict | Preuve |
|---|---|---|
| 1 | **PASS** | Session ouverte seulement pour une vue web enregistrée, par un client au jeton loopback et à la permission accordée : `test_create_requires_the_loopback_token`, `test_create_returns_the_ticket_once_without_the_token`, `test_declarative_view_is_refused`, `test_permission_denied_is_403`, `test_inactive_plugin_is_409` ; le ticket d'un plugin ne lit pas les assets d'un autre : `test_other_plugin_cannot_use_the_ticket`. |
| 2 | **PASS** | 28 tests de sécurité nommés : traversée (`parent`, `parent-twice`, `double-encoding`, `nested-parent`, `absolute`, `backslash`, `nul`, `empty-segment`, `dot-segment`, `reserved-device`, `trailing-dot`), symlinks fichier et répertoire, autre plugin, fichiers du Core, ticket falsifié/expiré/révoqué, namespace réservé, MIME inconnu, méthode, listing, débit — tous en 404/405/429 avec corps uniforme. |
| 3 | **PASS** | `test_web_session_is_revoked_at_stop_and_recreated_after_start` : après Stop, `registry.resolve(ticket) is None`, asset → 404, nouvelle session refusée 409 `PLUGIN_INACTIVE` ; après réactivation, nouveau ticket servi. |
| 4 | **PASS** | `test_the_clear_ticket_is_never_stored` (aucun ticket en clair, digest SHA-256 seul), `test_ticket_is_redacted_from_logs`, `test_logging_filter_rewrites_the_record`, assertions d'absence du jeton loopback dans la réponse de session, l'URL et le HTML servis. |
| 5 | **PASS** | `test_entry_is_served_with_the_security_headers` : CSP avec la base d'assets du ticket, `connect-src 'none'`, `form-action 'none'`, `base-uri 'none'`, `frame-ancestors` du Host, `nosniff`, `no-referrer`, `no-store`, CORP, ACAO `null`, pas de `X-Frame-Options` ; `test_head_has_the_same_headers_without_a_body`. |
| 6 | **PASS** | `test_runtime_files_are_served_under_the_ticket` (bridge.js/theme.css/fonts.css) et `test_the_plugin_cannot_override_the_runtime` (faux `__orbit__/bridge.js` ignoré). |
| 7 | **PASS** | Quotas : `test_per_view_quota_is_four`, `test_per_plugin_quota_is_enforced`, `test_core_quota_is_enforced`, `test_served_bytes_quota_closes_the_session`, `test_token_bucket_exhausts_then_refills`, `test_repeated_invalid_tickets_are_rate_limited`. |
| 8 | **PASS** | `git status` : aucun fichier de `documentation/` modifié ; aucun commit, push, stash, checkout ou reset exécuté ; `next_step.md` non touché. |
| 9 | **PASS** | Après correction de revue : suite ciblée 15-03 + câblage **102 passed**, test de régression `test_crash_is_confined_and_publishes_process_killed` **1 passed**, lint vert, `theme.css --check` à jour. La dernière suite complète exécutée (avant correction) donnait **1 794 passed, 1 failed** ; l'unique échec était la régression `details` corrigée depuis. La suite complète est laissée à l'orchestrateur. |

## 7. Risques et limites

- **Liens durs** vers un fichier hors racine : non détectables par chemin (risque local de l'opérateur, déjà documenté par la spéc. §5.5) ; les symlinks, eux, sont refusés à chaque composant.
- **Thème statique** : `theme.css` fige les tokens Dark Hybrid par défaut ; la préférence utilisateur réelle n'est appliquée qu'au runtime par le pont (15-04/15-05), pas dans la feuille servie.
- **Polices** : aucun fichier de police n'est embarqué ; `fonts.css` utilise `local()` et les piles CSS de repli.
- **Runtime volontairement minimal** : handshake, requêtes, thème, événements, resize. Les services complets du pont (notifications, dialogues, API, config, presse-papiers, actions) sont de 15-05/15-06 ; `bridge.js` n'est pas une frontière de sécurité (la spec le dit explicitement).
- **Débit** : le seau est par session ; la fenêtre de tickets invalides est par adresse cliente, bornée à 1 024 clés.
- **Purge** : pas de tâche périodique ; les sessions expirées sont retirées à la prochaine création/résolution ou par `purge_expired()`.
- **Pas de Range ni d'ETag** : conformes à la spéc. (`Accept-Ranges` omis, ETag optionnel).
- **Rédaction des logs** : le log d'accès Uvicorn est déjà désactivé globalement ; le filtre est néanmoins installé et testé comme défense en profondeur.
- **`DEGRADED`** : la session n'est pas révoquée dans cet état (il reste dans les états serveur du prompt), mais les assets répondent 404 puisque seuls `ACTIVE`/`PAUSED` servent (spec §5.10). Le cas est soumis en H18.
- **Thème généré** : `theme.css` doit être régénéré (`scripts/generate-web-theme.py`) à chaque évolution de `tokens.json` ; `--check` permet de l'imposer en CI.

## 8. Points à décider

1. Arbitrer les trois divergences du §5 (CORP, politique de cache, comportement à saturation des quotas).
2. Trancher le service des assets en `DEGRADED` (proposition H18) ; en attendant, seuls `ACTIVE` et `PAUSED` servent, conformément à §5.10.
3. Confirmer l'emplacement de `scripts/generate-web-theme.py` et l'ajout de son mode `--check` à la CI (le fichier généré est committable, comme `ui/src/styles/tokens.css`).

L'agent s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.
