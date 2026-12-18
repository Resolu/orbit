# PROMPT 15-03 — Ticket de session et service statique des assets de plugin

| | |
|---|---|
| **Identifiant** | 15-03 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 60 / 68 |
| **Prérequis** | 15-02 VALIDATED · 13-01 VALIDATED · 07-02 VALIDATED |
| **Statut** | À faire |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001), servi par un **serveur HTTP unique** (GLOB-001, DEC-T04) : le Core sert déjà l'UI web statique (`orbit/core/http/static_ui.py`, prompt 13-01) et l'API d'administration protégée par le jeton loopback (API-AUTH-001, 07-02). Une vue de plugin peut désormais être **web** (décision du commanditaire 2026-12-18, 15-01/15-02) : le plugin livre des assets statiques, montés par le Host dans une iframe sandboxée à origine opaque.

Le problème central de ce prompt : une iframe ne peut pas joindre ses sous-ressources (JS, CSS, images) avec un en-tête `Authorization`. Il faut un mécanisme d'accès dédié, sans jamais exposer le jeton loopback ni ouvrir l'API d'administration. La solution validée en 15-01 est un **ticket de session web** court-lived, lié à `(plugin_id, view_id)`, qui n'autorise que la lecture des assets de ce plugin.

## 2. Objectif

Implémenter côté Core : le registre des tickets de session web, l'émission authentifiée d'un ticket, le service statique confiné des assets de plugin, et le runtime web Orbit (pont JS + tokens CSS) versionné. Le tout avec un cycle de vie propre (révocation au Stop/désactivation) et des tests de sécurité réels.

## 3. Prérequis à vérifier

- 15-02 VALIDATED : déclaration `renderer`/`web.entry`/`web.bridge` au manifeste, `web_entry` dans le payload de navigation, ensemble fermé des méthodes du pont partagé.
- 13-01 VALIDATED : service statique de l'UI (`static_ui.py`) et scripts de déploiement.
- 07-02 VALIDATED : authentification loopback (`admin.authenticate_request`).
- `prompts/reports/15-01-plugin-web-ui-spec.md` VALIDATED : contrats exacts (noms de routes, TTL, limites, erreurs).
- Dépôt propre (hors `next_step.md`).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/reports/15-01-plugin-web-ui-spec.md` § service des assets et ticket (source de vérité).
- `documentation/architecture/10-api-gateway.md` §4, §8, §9 (namespace, auth, format d'erreur).
- `documentation/architecture/17-security.md` (validation d'entrée, pas une sandbox).
- `documentation/technology/09-build-and-deployment.md` (CSP, cache, fichiers statiques).
- `documentation/design-system/plugins/isolation.md` (PLUGIN-ISO-001..008).
- Code : `core/src/orbit/core/api/plugin_ui_routes.py`, `core/src/orbit/core/ui/descriptors.py`, `core/src/orbit/core/http/static_ui.py`, `core/src/orbit/core/app.py` (câblage), `core/src/orbit/core/paths.py`, `core/src/orbit/core/security/` (audit), `core/src/orbit/core/api/auth.py`.

## 5. Tâches à réaliser

### 5.1 Registre des tickets (`core/src/orbit/core/ui/web_assets.py`)

1. `WebSessionRegistry` (thread-safe, en mémoire) :
   - `issue(plugin_id, view_id, ttl=…) -> WebSession` : ticket `secrets.token_urlsafe(32)` (≥ 256 bits), `expires_at`, `plugin_id`, `view_id` ;
   - `resolve(ticket) -> WebSession | None` : recherche en temps constant si praticable, expiration appliquée à la lecture ;
   - `revoke(ticket)`, `revoke_plugin(plugin_id)`, `purge_expired()` ;
   - bornes : ≤ 4 sessions actives par vue (la plus ancienne révoquée), nettoyage à chaque émission ;
   - aucune journalisation du ticket en clair.
2. Cycle de vie : s'abonner à `plugin.*.state.changed` (ou être appelé par le bootstrap/`ViewDescriptorRegistry`) pour révoquer les tickets d'un plugin qui quitte ses états serveur (mêmes états que `_SERVING_STATES` de `descriptors.py`), et au retrait d'une vue.

### 5.2 Routes (`plugin_ui_routes.py`)

3. `POST /api/plugins/{plugin_id}/ui/views/{view_id}/web-session` (jeton loopback requis) :
   - vérifier que la vue existe au descripteur/registre de navigation et que son `renderer = "web"` (sinon 404/409 typé) ;
   - répondre `{ ticket, url, expires_at, bridge: [...], runtime_url, tokens_url }` ; `url` est le chemin d'entrée de l'iframe (`/api/plugins/{id}/ui/web/{ticket}/{entry}`) ; `bridge` est la liste effective des méthodes autorisées (intersection déclaration manifeste ∩ supportées) ;
   - audit de l'émission (plugin, vue, principal) sans ticket.
4. `GET /api/plugins/{plugin_id}/ui/web/{ticket}/{asset_path:path}` (**ticket seul**, pas de jeton) :
   - résoudre le ticket ; inconnu/expiré/révoqué → `404` uniforme, sans distinguer les cas ;
   - confiner `asset_path` sous `<plugins_dir>/<plugin_id>/ui/` : décodage URL unique, refus de `..`, `\\`, NUL, chemin absolu, double encodage ; `resolve()` + `is_relative_to` ; refus des liens symboliques sortants ;
   - extensions MIME en liste blanche (celle de 15-02) ; type `text/html` pour `.html`, `text/css`, `text/javascript`/`application/javascript`, `application/json`, `image/svg+xml` (servi comme donnée, jamais exécuté dans l'origine du Host), etc. ; type inconnu → 404 ;
   - en-têtes : CSP stricte définie en 15-01 (`default-src 'none'`, scripts/styles bornés à l'origine Core, `connect-src 'none'` par défaut, `img-src` borné, `frame-ancestors` limité au Host), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, `Cache-Control` conforme (HTML no-store, assets hashés immutables sinon ETag) ;
   - aucune réponse de listing ; un répertoire → 404 ;
   - plugin arrêté/désactivé → 404 (ticket révoqué).
5. `GET /api/ui-runtime/{version}/orbit-ui-bridge.js` et `GET /api/ui-runtime/{version}/orbit-tokens.css` : assets publics versionnés servis depuis les ressources du paquet Core (`core/src/orbit/core/ui/web_runtime/`), cache immutable, `nosniff`, `text/javascript`/`text/css`, aucun secret. Une version inconnue → 404. Le runtime JS expose l'API `orbit.ui` documentée en 15-01 (handshake, `request`, `on`, helpers `navigate`/`notify`/`confirm`/`invoke`/`subscribe`/`config`) sans dépendance tierce.
6. Les routes d'assets ne sont **pas** dans `/api/core` et ne passent jamais par l'authentification d'administration ; aucun principal n'est créé pour le ticket.

### 5.3 Câblage et configuration

7. Câbler le registre dans `app.py` comme composant Core (démarrage/arrêt, abonnement au cycle de vie, accès `server.app.state.web_sessions`), avec `plugins_dir` résolu (`OrbitPaths`).
8. Quotas et limites en constantes partagées (taille totale, nombre de fichiers, taille maximale d'un fichier servi, TTL, sessions max), documentées ; section de configuration optionnelle si 15-01 le prévoit (valeurs sûres par défaut).

## 6. Contraintes techniques

- `documentation/` intouchable (DEC-J05).
- Le ticket n'est **pas** un jeton d'identité : il n'ouvre ni l'API d'administration, ni les routes d'un autre plugin, ni les fichiers du Core.
- Refus par défaut, erreurs uniformes, pas de fuite de chemin absolu ni de ticket dans les logs/erreurs.
- Aucune écriture sur disque (lecture seule).
- Ne pas réimplémenter le service statique existant : réutiliser les utilitaires de `static_ui.py` quand c'est pertinent, sans changer son comportement (tests 13-01 verts).
- Code typé, testé, sans sur-ingénierie.

## 7. Fichiers et composants concernés

- Nouveau : `core/src/orbit/core/ui/web_assets.py`, `core/src/orbit/core/ui/web_runtime/orbit-ui-bridge.js`, `.../orbit-tokens.css` (et sources/tests associés).
- Modifiés : `core/src/orbit/core/api/plugin_ui_routes.py`, `core/src/orbit/core/app.py`, constantes de `core/src/orbit/core/ui/`, `pyproject.toml` si package-data nécessaire.
- Tests : `tests/unit/test_web_assets.py`, `tests/unit/test_plugin_ui_routes.py` (ou existant), `tests/security/test_web_assets_security.py`, `tests/integration/test_web_view_serving.py`.

## 8. Tests attendus

Tests réels, exécutés :
- **Unitaire** : `issue`/`resolve`/`revoke`/`purge`, expiration, borne de sessions, résolution constante, thread safety (accès concurrents simples).
- **Routes** : émission sans jeton → 401 ; avec jeton → ticket ; vue déclarative → refus ; plugin inconnu → 404 ; réponse conforme (pas de ticket loggé).
- **Sécurité** (chaque tentative doit échouer, cas réel) : `../`, `%2e%2e%2f`, double encodage, chemin absolu, `\\`, NUL, lien symbolique sortant, asset d'un autre plugin avec le ticket du premier, accès à `orbit.db` ou à un fichier du Core, ticket falsifié/expiré/révoqué, méthode autre que GET, listing de répertoire, MIME inconnu.
- **Cycle de vie (intégration)** : ticket valide pendant l'activité, révoqué après Stop/désactivation → 404 ; régénéré après redémarrage du plugin.
- **En-têtes** : CSP, nosniff, Referrer-Policy, cache attendus sur HTML et asset.
- **Runtime** : `orbit-ui-bridge.js` et `orbit-tokens.css` servis, version inconnue → 404.
- `scripts/run-tests.sh lint` vert ; suite complète à la fin.

## 9. Critères d'acceptation

1. Un ticket n'est émis que pour une vue web existante, par un client authentifié, et n'ouvre que les assets de ce plugin.
2. Toutes les tentatives d'évasion listées en §8 échouent en 404, avec un test nommé par cas.
3. Le plugin désactivé ne sert plus rien ; le ticket est révoqué et rejeté.
4. Le jeton loopback n'apparaît ni dans l'URL de l'iframe, ni dans les assets, ni dans les logs.
5. Les en-têtes de sécurité et de cache sont conformes à 15-01.
6. Le runtime web versionné est servi et testé.
7. `documentation/` est intacte ; aucun commit n'est fait.
8. Tous les tests passent (résultats exacts dans le rapport).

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

Livrables : registre de tickets, routes, runtime web versionné, câblage, tests, rapport.

Pièges :
- Une origine opaque ne rend pas les en-têtes `'self'` triviaux : suivre exactement la CSP écrite en 15-01.
- Ne jamais construire un chemin de fichier avec une chaîne concaténée non résolue ; toujours `resolve()` puis `is_relative_to`.
- Ne pas mettre le ticket dans un log, une erreur ou un événement.
- Un ticket dans l'URL peut fuiter par le `Referer` : `Referrer-Policy: no-referrer` obligatoire.
- Le runtime JS ne doit pas contenir de secret et doit être versionné avec le paquet Core.
