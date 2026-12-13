# Rapport — Prompt 07-02 (Authentification et autorisation externes de l'API Gateway)

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)**

Tout le périmètre fonctionnel de 07-02 est implémenté et prouvé par tests (AC1–AC7, §8).
Le **stockage des clés reste provisoire** en attendant le prompt 11-01 (secrets chiffrés) :
seul un vérifieur non réversible (SHA-256 du secret) est persisté aujourd'hui. Aucune donnée
réversible ne fuit ; la migration vers le SecretStore chiffré est explicitement listée comme
reste (suivi 11-01). L’orchestrateur valide 07-02 sur cette base : le hash one-way n’est pas un
stockage en clair, le secret n’est jamais persisté, et le reste est tracé.

Revue orchestrateur : `ruff`/`format`/`mypy` projet verts (rejoués), `tests/unit/test_api_auth.py`
**21 passed** (rejoués), `make test` complet **1333 passed, 4 warnings** (rejoué), `documentation/`
intacte, aucun commit.

Un travail partiel existait dans l'arbre (non commité). Il a été audité ligne à ligne, corrigé
et complété : le code partiel ne passait ni `ruff` ni les tests (`_api_key_model` manquant,
routes de gestion des clés absentes, câblage `ApiKeyStore` absent, principal du gateway encore
codé en dur `LOCAL_PRINCIPAL`, doublon de nom qui répondait 500 au lieu de 409).

## Résumé des changements

- **Audit et correction du partiel** `core/src/orbit/core/api/keys.py` : le `INSERT` enveloppé par
  `_execute` levait `PermissionLayerError` (et non `sqlite3.IntegrityError`), si bien qu'un nom de
  clé actif en doublon produisait un 500. La cause racine (`IntegrityError`) est désormais
  détectée et convertie en `DuplicateApiKeyNameError` (→ 409). Formatage ruff corrigé.
- **Auth du boundary** `core/src/orbit/core/api_gateway/routes.py` : remplacement du garde
  loopback unique + principal codé en dur par une résolution de principal
  (`CoreAdminApi.authenticate_gateway_request`) : jeton local **loopback uniquement** → `user`,
  clé nommée valide → `http-client:<nom>`. Le principal résolu est passé au gateway ; aucune
  identité déclarée par le client n'est utilisée.
- **Audit par requête** : chaque requête authentifiée (découverte comprise) écrit une entrée
  `api.request` (principal, route, décision, latence mesurée côté Core). Les refus
  d'authentification (`auth.denied`) et les créations/révocations de clés (`api_key.created`,
  `api_key.revoked`) étaient déjà journalisés par le partiel ; complétés et branchés.
- **Quotas** : le dépassement produit `RATE_LIMITED` (429) avec `Retry-After` (fenêtre de 60 s)
  en plus du corps d'erreur standard ; les compteurs restent par couple
  (principal, capacité), donc un principal saturé n'affecte pas les autres.
- **Administration des clés** : `GET /api/core/api-keys`, `POST /api/core/api-keys`,
  `POST /api/core/api-keys/{key_id}/revoke` (surface locale loopback uniquement) ; création
  auditable, listage sans secret, révocation immédiate.
- **Câblage** `core/src/orbit/core/app.py` : `ApiKeyStore(storage)` passé à `CoreAdminApi`.
- **Tests** : nouvelle suite `tests/unit/test_api_auth.py` (21 tests).
- Aucune modification de `documentation/`. Aucun commit.

## Mécanisme d'authentification (OQ-05 / DEC-V23)

Conforme au tranchage du journal (`prompts/reports/decisions-journal.md` §OQ-05,
DEC-V23) :

1. **Jeton local** émis par le Core au premier lancement, persisté
   (`<orbit-home>/state/loopback-token`, mode 0600), **réservé au loopback** (une requête
   non-loopback présentant ce jeton est refusée) ; utilisé par l'UI locale.
2. **Clés d'API nommées** par consommateur externe, créées/révoquées via l'API d'administration,
   présentées une seule fois à la création, jamais relues.
3. **Pas d'OAuth/OIDC** en v1 (post-v1, DEC-V23).

Authentification (qui es-tu) et autorisation (as-tu le droit) restent distinctes : une clé
valide ne crée aucun droit. Le principal `http-client:<nom>` est évalué par le
`PermissionManager` à chaque invocation, sans cache ; sans grant, refus par défaut
(API-AUTH-001).

## Stockage des clés (provisoire)

- Table `api_keys` (migration 7 de `core_db.py`) dans la base interne du Core (CORE-003),
  **hors configuration** (jamais `orbit.toml`, SEC-004).
- Seul `secret_hash = SHA-256(secret)` est stocké (secret généré par
  `secrets.token_urlsafe(32)`, haute entropie) ; le secret n'est jamais persisté en clair.
- Métadonnées conservées : `key_id`, `name`, `principal`, `created_at`, `created_by`,
  `last_used_at`, `revoked_at`, `revoked_by`. Révocation = **état** (`revoked_at`), jamais
  suppression : l'historique et l'audit restent consultables.
- **Limite explicite** : la migration vers le stockage chiffré du prompt 11-01 n'est pas faite.
  Le vérifieur étant one-way, un dump de la base ne permet pas de rejouer une clé, mais ce
  n'est pas un chiffrement au repos.

## Fichiers créés / modifiés

### Créés cette passe
- `tests/unit/test_api_auth.py` — 21 tests (auth, authz, quotas, audit, séparation, secrets,
  cycle de vie des clés).
- `prompts/reports/07-02-api-auth-report.md` — ce rapport.

### Repris du partiel puis complété / corrigé
- `core/src/orbit/core/api/keys.py` (nouveau) — store des clés ; correction du mapping
  doublon → 409.
- `core/src/orbit/core/api/auth.py` (modifié) — helper `is_loopback_client` (jeton local
  loopback uniquement).
- `core/src/orbit/core/api/service.py` (modifié) — résolution de principal, refus audités,
  gestion des clés, helper `_api_key_model` ajouté, `journal_api_request` ajouté.
- `core/src/orbit/core/api/models.py` (modifié) — modèles `ApiKey*`.
- `core/src/orbit/core/api/routes.py` (modifié) — endpoints de gestion des clés.
- `core/src/orbit/core/api_gateway/routes.py` (modifié) — principal réel, audit par requête,
  `Retry-After` sur 429.
- `core/src/orbit/core/app.py` (modifié) — câblage `ApiKeyStore`.
- `core/src/orbit/core/storage/core_db.py` (modifié) — migration 7 `api_keys`.
- `core/src/orbit/core/permissions/audit.py` (modifié) — valeurs `AuditAction`
  (`api_key.created`, `api_key.revoked`, `auth.denied`, `api.request`).

> Le worktree contient de nombreuses modifications préexistantes d'autres phases
> (04-09..07-01) ; elles ont été laissées intactes. `prompts/README.md` porte une
> modification préexistante, non touchée par cette passe.

## Architecture

```text
HTTP /api/plugins/... ──► api_gateway.routes
   │  (dependency) authenticate_gateway_request
   │      ├─ jeton local + loopback ──► principal "user"
   │      └─ clé nommée (hash lookup) ─► principal "http-client:<nom>"
   ▼
ApiGateway.invoke_request(principal=...)
   └─ CapabilityInvocationPipeline (CORE-006, non réimplémenté)
        ├─ PermissionManager.check(principal, api:<plugin>:<name>@<major>)  (sans cache)
        ├─ liveness CapabilityRegistry
        ├─ quotas (fréquence/taille) ──► QuotaExceeded ──► RATE_LIMITED
        ├─ validation schéma puis handler
        └─ AuditLog (access.granted/denied, quota.exceeded)
   ▼
api_gateway.routes : audit `api.request` (principal, route, décision, latence Core)
```

Séparation externe/interne : `http-client:*` est un consommateur ordinaire de
l'`AuthorizationRegistry` ; un plugin ne peut ni créer de clé ni de principal externe
(l'administration des clés est réservée au jeton local loopback, et le SDK n'expose aucun
`ApiKeyStore`).

## Critères d'acceptation (preuve)

| AC | Statut | Preuve |
|---|---|---|
| AC1 mécanisme = OQ-05/DEC-V23 | PASS | jeton local loopback + clés nommées révocables, pas d'OAuth : `test_local_token_from_loopback_is_accepted`, `test_api_key_is_accepted_from_non_loopback`, `TestKeyLifecycle` |
| AC2 refus par défaut | PASS | `test_valid_key_without_grant_is_403` (403 `PERMISSION_DENIED`), `test_missing_credentials_is_401` (401 `UNAUTHENTICATED`) |
| AC3 principaux `http-client:*` et grants via les API d'admin | PASS | `test_valid_key_with_grant_is_200` ; `test_key_creation_creates_no_grant` (aucune grant auto) ; grants créées via `AuthorizationRegistry` existant |
| AC4 journalisation par requête + AuditLog | PASS | `test_each_request_is_audited_with_decision_and_latency` (entrées `api.request` allowed et denied, latence float, request_id), `test_unknown_key_is_401_and_audited` |
| AC5 quotas par principal | PASS | `test_rate_limit_is_per_principal` (429 + `Retry-After`, principal B non affecté, audit `quota.exceeded`) |
| AC6 clés créées/révoquées via l'admin, auditables, révélation unique, révocation immédiate | PASS | `test_key_creation_and_revocation_are_audited`, `test_secret_is_revealed_once_and_never_listed`, `test_key_revocation_is_immediate`, `test_grant_revocation_is_immediate` |
| AC7 aucun secret en clair | PASS | `test_secret_is_not_stored_in_clear` (dump de la table sans le secret), `test_secret_is_revealed_once_and_never_listed` (listage sans secret) |

## Tests §8 (mapping)

| §8 | Statut | Tests |
|---|---|---|
| 1 accès autorisé / sans grant | PASS | `test_valid_key_with_grant_is_200`, `test_valid_key_without_grant_is_403` |
| 2 refus d'authentification journalisé | PASS | `test_missing_credentials_is_401`, `test_unknown_key_is_401_and_audited` |
| 3 révocation immédiate (clé et grant) | PASS | `test_key_revocation_is_immediate`, `test_grant_revocation_is_immediate` |
| 4 quotas | PASS | `test_rate_limit_is_per_principal` |
| 5 audit requête + création/révocation | PASS | `test_each_request_is_audited_with_decision_and_latency`, `test_key_creation_and_revocation_are_audited` |
| 6 séparation des modèles | PASS | `test_external_key_cannot_use_the_admin_surface`, `test_key_creation_creates_no_grant`, `test_external_principal_cannot_use_a_plugin_reserved_capability`, `test_plugin_has_no_key_management_api` |
| 7 secrets | PASS | `test_secret_is_revealed_once_and_never_listed`, `test_secret_is_not_stored_in_clear` |
| 8 format d'erreur + `request_id` | PASS | `test_missing_credentials_is_401`, `test_valid_key_without_grant_is_403` (codes canoniques + `request_id` préfixé `req_`) |
| + jeton local loopback / hors loopback | PASS | `test_local_token_from_loopback_is_accepted`, `test_local_token_is_refused_from_non_loopback` |
| + listage sans secret | PASS | `test_secret_is_revealed_once_and_never_listed` |

## Résultats exacts

```text
uv run ruff check core/src sdk/src tests
  → All checks passed!

uv run ruff format --check core/src sdk/src tests
  → 250 files already formatted

uv run mypy
  → Success: no issues found in 146 source files

uv run pytest tests/unit/test_api_auth.py -q
  → 21 passed

uv run pytest tests/unit/test_api_gateway.py tests/unit/test_admin_api_auth.py \
    tests/unit/test_admin_api_permissions_ui.py tests/unit/test_permission_manager.py \
    tests/unit/test_authorization_registry.py tests/unit/test_storage_core_db.py \
    tests/unit/test_audit_log.py tests/unit/test_admin_api_access_requests.py -q
  → 111 passed, 2 warnings

make test
  → 1333 passed, 4 warnings in 369.72s (0:06:09)
```

Aucun test flaky n'a été observé sur ce run complet.

## Écarts / limites

- **Stockage des clés provisoire** : migration vers le SecretStore chiffré de 11-01 à faire
  (voir section dédiée). C'est le seul reste identifié.
- **Quotas** : le compteur du `QuotaEnforcer` est indexé par `(consommateur, capacité)` et non
  globalement par principal (comportement issu de 05-02, non modifié). Un principal réparti sur
  plusieurs capacités a donc un plafond agrégé plus élevé. Les valeurs par défaut
  (100 invocations/min, 64 Ko pour l'API) restent à calibrer.
- **Cohérence documentaire** : `documentation/architecture/10-api-gateway.md` §8 décrit les
  clés « définis dans la config du Core », alors que le prompt 07-02 et le journal exigent
  qu'elles soient hors configuration. Le code suit le prompt/le journal ; la documentation
  n'a pas été modifiée (proposition de correction à valider si souhaité).
- **UI** : aucun écran de connexion (UI-OQ-02) ni page de gestion des clés : la page UI est le
  périmètre de 07-03.
- **Découverte** : les endpoints de découverte sont authentifiés et audités `api.request` mais
  restent des lectures larges (découverte ≠ autorisation, ARCH-004).
- `last_used_at` est mis à jour à chaque authentification réussie (écriture courte sur la base
  Core, autocommit).

## Décisions nécessitant une intervention humaine

1. **Statut** : VALIDATED si le hash one-way est jugé suffisant, PARTIAL si la migration
   chiffrée vers 11-01 doit rester un reste explicite (proposé : PARTIAL).
2. **Migration 11-01** : planifier la bascule du stockage des clés vers le mécanisme de
   secrets chiffrés une fois livré.
3. **Calibration des quotas** par défaut (fréquence/taille) et éventuel plafond agrégé par
   principal.
4. **Correction documentaire** éventuelle de 10 §8 (clés hors configuration) — soumise à
   validation humaine, non appliquée.

## Conformité aux règles de la mission

- `documentation/` : intacte (aucune modification).
- `prompts/README.md` et fichiers de prompts : non modifiés par cette passe.
- Aucun commit / push / stash / checkout / reset ; tout reste non commité.
- PermissionManager / AuthorizationRegistry / AuditLog / quotas : consommation seule ;
  aucune retouche de leur logique (seules des valeurs d'énumération `AuditAction` ont été
  ajoutées par le partiel, de façon additive et rétrocompatible).
