# PROMPT 15-03 — Ticket de session et service statique des assets de plugin

| | |
|---|---|
| **Identifiant** | 15-03 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 60 / 68 |
| **Prérequis** | 15-02 VALIDATED · 13-01 VALIDATED · 07-02 VALIDATED |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : régression `ProcessKilledData.details` trouvée puis corrigée, 99 tests ciblés rejoués dont le test de régression, `theme.css` généré depuis la source des tokens, lint vert) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001), servi par un **serveur HTTP unique** (GLOB-001, DEC-T04) : le Core sert déjà l'UI web statique (`orbit/core/http/static_ui.py`, prompt 13-01) et l'API d'administration protégée par le jeton loopback (API-AUTH-001, 07-02). Une vue de plugin peut désormais être **web** (décision du commanditaire 2026-12-18, 15-01/15-02) : le plugin livre des assets statiques, montés par le Host dans une iframe sandboxée à origine opaque.

Le problème central de ce prompt : une iframe ne peut pas joindre ses sous-ressources (JS, CSS, images) avec un en-tête `Authorization`. Il faut un mécanisme d'accès dédié, sans jamais exposer le jeton loopback ni ouvrir l'API d'administration. La solution validée en 15-01 est un **ticket de session web** court-lived, lié à `(plugin_id, view_id, session_id)`, qui n'autorise que la lecture des assets de ce plugin.

## 2. Objectif

Implémenter côté Core : le registre des sessions web et de leurs tickets, les routes d'ouverture/renouvellement/fermeture, le service statique confiné des assets de plugin, et le runtime web Orbit (`__orbit__/bridge.js`, `theme.css`, `fonts.css`) servi sous le ticket. Cycle de vie propre (révocation au Stop/désactivation) et tests de sécurité réels.

## 3. Prérequis à vérifier

- 15-02 VALIDATED : déclaration `renderer`/`web.assets`/`web.entry`/`web.bridge`/`web.bridge_version`, `web_entry` dans le payload de navigation, ensemble fermé des capacités partagé.
- 13-01 VALIDATED : service statique de l'UI (`static_ui.py`) et scripts de déploiement.
- 07-02 VALIDATED : authentification loopback (`admin.authenticate_request`).
- `prompts/reports/15-01-plugin-web-ui-spec.md` VALIDATED : contrats exacts (routes, TTL, quotas, en-têtes, erreurs).
- Dépôt propre (hors `next_step.md`).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/reports/15-01-plugin-web-ui-spec.md` §5 (service des assets et ticket), §6.1 (runtime), §7 (thème) — source de vérité.
- `documentation/architecture/10-api-gateway.md` §4, §8, §9 (namespace, auth, format d'erreur).
- `documentation/architecture/17-security.md` (validation d'entrée, pas une sandbox).
- `documentation/technology/09-build-and-deployment.md` (CSP, cache, fichiers statiques).
- `documentation/design-system/plugins/isolation.md` (PLUGIN-ISO-001..008).
- Code : `core/src/orbit/core/api/plugin_ui_routes.py`, `core/src/orbit/core/ui/descriptors.py`, `core/src/orbit/core/http/static_ui.py`, `core/src/orbit/core/app.py` (câblage), `core/src/orbit/core/paths.py`, `core/src/orbit/core/security/` (audit), `core/src/orbit/core/api/auth.py`.

## 5. Tâches à réaliser

### 5.1 Registre des sessions (`core/src/orbit/core/ui/web_assets.py`)

1. `WebSessionRegistry` (thread-safe, en mémoire) :
   - `create(plugin_id, view_id) -> WebSession` : `session_id` aléatoire, ticket `secrets.token_urlsafe(32)` (≥ 256 bits), **seul le hash SHA-256 du ticket est stocké** au repos, `expires_at` (TTL 15 min), `renew_after_seconds`, `last_activity_at` ;
   - `resolve(ticket) -> WebSession | None` : hash du ticket, recherche à clé, contrôle expiration, inactivité (30 min) et plafond absolu (8 h) ;
   - `renew(session_id)` : prolonge de 15 min sans dépasser le plafond de 8 h ;
   - `revoke(session_id)`, `revoke_plugin(plugin_id)`, `purge_expired()` ;
   - quotas : 4 sessions/vue, 16/plugin, 64/Core (la plus ancienne inactive est fermée) ; octets servis par session (100 Mio) → fermeture avec raison `quota` ;
   - aucune journalisation du ticket en clair.
2. Cycle de vie : abonnement à `plugin.*.state.changed` (mêmes états serveur que `_SERVING_STATES` de `descriptors.py`) pour révoquer les sessions d'un plugin qui quitte ses états serveur, et révocation au retrait d'une vue.

### 5.2 Routes (`plugin_ui_routes.py`)

3. `POST /api/plugins/{plugin_id}/ui/views/{view_id}/web-session` (jeton loopback) :
   - `plugin_id`/`view_id` existants, même plugin, `renderer: web`, plugin `ACTIVE` ou `PAUSED` (sinon `409 PLUGIN_INACTIVE` ou `404 NOT_FOUND`) ;
   - permission de navigation CUI-317 évaluée sans cache pour le principal `user` (refus → `403 PERMISSION_DENIED`) ;
   - réponse `201 { session_id, ticket, expires_at, renew_after_seconds, entry_path, bridge_version }`, `Cache-Control: no-store` ; audit (session_id, plugin, vue, jamais le ticket).
4. `POST …/web-session/{session_id}/renew` (jeton loopback) → `200 { expires_at }` ; session inconnue/expirée → 404 uniforme.
5. `DELETE …/web-session/{session_id}` (jeton loopback) → `204`, idempotent.
6. `GET/HEAD /api/plugins/{plugin_id}/ui/web/{ticket}/{asset_path:path}` (**ticket seul**, pas de jeton) :
   - résoudre le ticket ; inconnu/expiré/révoqué → **404 uniforme** (`Not found.`), sans distinguer les cas ;
   - confiner `asset_path` sous `<plugins_dir>/<plugin_id>/<web.assets>/` : décodage URL unique, refus de `..`, `\\`, NUL, chemin absolu, double encodage ; `resolve()` + `is_relative_to` ; refus des liens symboliques ; profondeur ≤ 16, chemin ≤ 512 ;
   - extensions MIME en liste blanche (§5.6 de la spec) ; type inconnu → 404 ; un répertoire → 404 ; pas de listing ;
   - chemin vide ou nom exact de l'entrée → servir `entry` ;
   - en-têtes : CSP explicite définie en 15-01 (§4.5 : origine et chemin du ticket, `connect-src 'none'`, `form-action 'none'`, `base-uri 'none'`, `frame-ancestors` limité aux origines du Host), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, cache conforme (HTML no-store, assets hashés immutables sinon ETag) ;
   - débit : 200 req/s, rafale 400 → 429 `RATE_LIMITED` + `Retry-After` ;
   - plugin arrêté/désactivé → 404 (session révoquée).
7. Namespace réservé `__orbit__` sous le ticket :
   - `GET …/__orbit__/bridge.js` : runtime enfant `orbit.ui.bridge/1` (handshake, `orbit.request`, helpers, application du thème), `text/javascript`, sans dépendance tierce ;
   - `GET …/__orbit__/theme.css` : tokens sémantiques du thème courant ;
   - `GET …/__orbit__/fonts.css` : `@font-face` du design system.
   Un plugin ne peut pas fournir ces fichiers (validation 15-02 interdit `__orbit__` à la racine des assets).
8. Aucune route d'assets ne passe par l'authentification d'administration ; aucun principal n'est créé pour le ticket.

### 5.3 Câblage et configuration

9. Câbler le registre dans `app.py` comme composant Core (démarrage/arrêt, abonnement au cycle de vie, `server.app.state.web_sessions`), avec `plugins_dir` résolu (`OrbitPaths`).
10. Quotas et limites en constantes partagées, documentées ; section de configuration optionnelle si 15-01 le prévoit (valeurs sûres par défaut).

## 6. Contraintes techniques

- `documentation/` intouchable (DEC-J05).
- Le ticket n'est **pas** un jeton d'identité : il n'ouvre ni l'API d'administration, ni les routes d'un autre plugin, ni les fichiers du Core.
- Refus par défaut, erreurs uniformes, pas de fuite de chemin absolu ni de ticket dans les logs/erreurs.
- Aucune écriture sur disque (lecture seule des assets).
- Ne pas réimplémenter le service statique existant : réutiliser les utilitaires de `static_ui.py` quand c'est pertinent, sans changer son comportement (tests 13-01 verts).
- Code typé, testé, sans sur-ingénierie.

## 7. Fichiers et composants concernés

- Nouveaux : `core/src/orbit/core/ui/web_assets.py`, `core/src/orbit/core/ui/web_runtime/bridge.js`, `.../theme.css`, `.../fonts.css` (et sources/tests associés).
- Modifiés : `core/src/orbit/core/api/plugin_ui_routes.py`, `core/src/orbit/core/app.py`, constantes de `core/src/orbit/core/ui/`, `pyproject.toml` si package-data nécessaire.
- Tests : `tests/unit/test_web_assets.py`, `tests/unit/test_plugin_ui_routes.py` (ou existant), `tests/security/test_web_assets_security.py`, `tests/integration/test_web_view_serving.py`.

## 8. Tests attendus

Tests réels, exécutés :
- **Unitaire** : create/resolve/renew/revoke/purge, expiration, inactivité, plafond 8 h, quotas de sessions et d'octets, hash au repos (le ticket brut n'est pas dans le registre), thread safety simple.
- **Routes** : émission sans jeton → 401 ; avec jeton → 201 ; vue déclarative → refus ; permission de navigation refusée → 403 ; plugin inactif → 409/404 ; renew/DELETE (dont idempotence) ; réponse sans ticket loggé.
- **Sécurité** (chaque tentative doit échouer, cas réel) : `../`, `%2e%2e%2f`, double encodage, chemin absolu, `\\`, NUL, lien symbolique sortant, asset d'un autre plugin avec le ticket du premier, accès à `orbit.db` ou à un fichier du Core, `__orbit__` fourni par le plugin, ticket falsifié/expiré/révoqué, méthode autre que GET/HEAD, listing de répertoire, MIME inconnu, dépassement de débit.
- **Cycle de vie (intégration)** : session valide pendant l'activité, révoquée après Stop/désactivation → 404 ; nouvelle session après redémarrage du plugin.
- **En-têtes** : CSP, nosniff, Referrer-Policy, cache attendus sur HTML et asset.
- **Runtime** : `bridge.js`, `theme.css`, `fonts.css` servis sous ticket ; le plugin ne peut pas les écraser.
- `scripts/run-tests.sh lint` vert ; suite complète à la fin.

## 9. Critères d'acceptation

1. Une session n'est ouverte que pour une vue web existante, par un client authentifié et autorisé, et son ticket n'ouvre que les assets de ce plugin.
2. Toutes les tentatives d'évasion listées en §8 échouent en 404, avec un test nommé par cas.
3. Le plugin désactivé ne sert plus rien ; la session est révoquée et le ticket rejeté.
4. Le jeton loopback n'apparaît ni dans l'URL de l'iframe, ni dans les assets, ni dans les logs ; le ticket n'est jamais stocké en clair.
5. Les en-têtes de sécurité et de cache sont conformes à 15-01.
6. Le runtime web (`__orbit__`) est servi sous ticket et non écrasable par le plugin.
7. Les quotas (sessions, débit, octets) sont appliqués et testés.
8. `documentation/` est intacte ; aucun commit n'est fait.
9. Tous les tests passent (résultats exacts dans le rapport).

## 10. Validation humaine

L'agent produit `prompts/reports/15-03-web-asset-serving-report.md` (statut proposé, résumé, fichiers, décisions, tests exacts, AC PASS/FAIL/PARTIAL avec preuve, risques). L'orchestrateur rejoue les tests de sécurité et la suite ciblée avant validation. L'agent s'arrête : aucun prompt ultérieur sans validation.

## 11. Ne pas modifier

- `documentation/` (divergences → section H).
- `next_step.md`.
- `prompts/README.md`, prompts validés, `prompts/reports/decisions-journal.md`.
- Le service statique de l'UI existant (`static_ui.py`) au-delà d'une factorisation sans changement de comportement.
- L'API d'administration et son authentification.
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables : registre de sessions, routes, runtime web, câblage, tests, rapport.

Pièges :
- Une origine opaque ne rend pas les en-têtes `'self'` triviaux : suivre exactement la CSP écrite en 15-01.
- Ne jamais construire un chemin de fichier avec une chaîne concaténée non résolue ; toujours `resolve()` puis `is_relative_to`.
- Ne pas mettre le ticket dans un log, une erreur ou un événement ; le stocker haché.
- Un ticket dans l'URL peut fuiter par le `Referer` : `Referrer-Policy: no-referrer` obligatoire.
- Le renouvellement ne doit pas permettre de garder une session éternellement (plafond 8 h).
- `HEAD` doit renvoyer les mêmes en-têtes que `GET`, sans corps.
