# Rapport — Prompt 11-01 (Identité des plugins et gestion des secrets)

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** — AC1–AC6 couverts et prouvés
par des tests réels : `ruff check`, `ruff format --check` et `mypy` verts ;
`make test` complet **1542 passed, 4 warnings** (rejoué par l'orchestrateur ; le flake
connu `test_runtime_manager_subprocess::test_memory_rlimit_kill_is_detected` a échoué
sous charge puis **11 passed** isolément au second rejeu).

Aucune UI (pas de prompt UI ici) ; le masquage est fait à la source, les surfaces UI
existantes (page logs) ne lisent donc que des valeurs déjà masquées.

Décisions de l'orchestrateur :
1. **Clé maîtresse aléatoire en fichier 0600** (au lieu d'une clé « dérivée d'un secret
   machine ») : acceptée comme repli documenté tant que le keyring OS est disponible en
   priorité ; à réévaluer si un secret machine est introduit.
2. **SDK 1.9.0** (MINOR rétrocompatible : `SecretValue`, `get_secret`, `get()` inchangé) :
   accepté, `ORBIT_SDK_VERSION` aligné.
3. **Jeton dans le registre Core** plutôt que dans le `PluginContext` : accepté, plus strict
   que 12 §4 (« hors de portée des conventions normales d'usage du plugin »).
Limites suivies : le jeton in-process n'est pas une barrière anti-malice (ARCH-007) ;
keyring OS réel non exercé (double en mémoire, repli fichier testé en continu) ; le
masquage par correspondance exacte n'attrape pas une valeur transformée (`SecretValue`
est la voie sûre) ; en stdio v1, pas de jeton vérifié côté serveur externe.

## Résumé des changements

- **Jeton d'identité effectif (DEC-P08)** : nouveau `IdentityTokenRegistry` Core
  (`orbit.core.security.identity`) qui émet, vérifie et révoque un jeton opaque lié à
  `(plugin_id, instance_id)` à chaque activation. Le `LifecycleManager` émet la claim
  à l'Initialize, utilise le même `instance_id` pour le contexte in-process et pour
  l'Initialize du Host Agent subprocess, et révoque au Destroy, à la compensation et
  à l'exit inattendu.
- **Injection par les proxys** : audit statique du SDK (test AST) de toutes les classes
  proxys exposées au plugin. Une vraie faille PERM-004 a été trouvée et corrigée :
  `McpClientSession.__init__(plugin_id=...)` acceptait une identité en paramètre ; il
  la dérive désormais de `ContextState` (jamais d'un paramètre).
- **Sessions IPC** : le jeton du registre est celui du canal `orbit.ipc/1` ; chaque
  message est authentifié (déjà en place), et tout échec d'authentification est
  désormais **journalisé** (`orbit.ipc`, sans jamais le jeton). `PluginIdentity.token`
  est exclu du `repr` et enregistré auprès du redactor au spawn.
- **Sessions MCP** : une session externe présentée par un autre plugin lève
  `PermissionDenied` (au lieu d'un simple « session inexistante ») et l'incohérence
  d'identité est auditée avec le **caller** comme principal. Les jetons de session
  restent Core-side, jamais renvoyés au plugin.
- **`ctx.secrets` durci (OQ-07/DEC-V25)** : store Fernet inchangé sur disque (migration
  transparente), keyring OS prioritaire avec repli `data/core/secrets.key` 0600, plus
  rotation par plugin et rotation de clé maîtresse avec ré-encryption atomique.
- **Masquage** : le texte des exceptions rendues (fichier et console) est masqué, comme
  les messages et champs structurés déjà couverts ; `OrbitError.to_structured()` masque
  aussi `message` (les `details` l'étaient), et l'erreur IPC canonique est masquée.
- **Audit des secrets** : chaque lecture/écriture/suppression/rotation est appendue à
  l'AuditLog (principal, opération, nom, résultat, jamais la valeur) via de nouvelles
  `AuditAction.SECRET_*`.
- **Type dédié** : `SecretValue` (SDK) dont `str`/`repr`/f-string affichent
  `[REDACTED]`, seul `.reveal()` rend la valeur ; `ctx.secrets.get_secret()` l'expose.
  SDK passé de **1.8.0 à 1.9.0** (MINOR rétrocompatible, `get()` inchangé).

## Fichiers créés / modifiés

**Créés**

- `core/src/orbit/core/security/__init__.py`
- `core/src/orbit/core/security/identity.py` (`IdentityClaim`, `IdentityTokenRegistry`)
- `tests/unit/test_identity_tokens.py`
- `tests/unit/test_sdk_identity_surface.py` (audit statique du SDK)
- `tests/unit/test_secret_masking.py`
- `tests/integration/test_identity_and_secrets.py`
- `prompts/reports/11-01-identity-and-secrets-report.md`

**Modifiés**

- `core/src/orbit/core/plugins/lifecycle/manager.py` — claim à l'activation, `instance_id`
  partagé avec le contexte SDK, jeton IPC du subprocess, révocation au Destroy/compensation/
  exit inattendu.
- `core/src/orbit/core/runtime/manager.py` — enregistrement du jeton d'identité au redactor.
- `core/src/orbit/core/runtime/model.py` — `PluginIdentity.token` en `repr=False`.
- `core/src/orbit/core/runtime/ipc_bridge.py` — message d'erreur IPC masqué.
- `core/src/orbit/core/secrets/manager.py` — audit, rotation, backends, masquage, format versionné.
- `core/src/orbit/core/permissions/audit.py` — `SECRET_READ/WRITTEN/DELETED/ROTATED`.
- `core/src/orbit/core/logging/formatters.py` — masquage du texte d'exception (fichier + console).
- `core/src/orbit/core/errors.py` — masquage de `message` dans la représentation structurée.
- `core/src/orbit/core/mcp/consumption.py` — refus + audit d'une session d'un autre plugin.
- `core/src/orbit/core/app.py` — registre d'identité partagé, `AuditLog` injecté au SecretStore.
- `core/src/orbit/core/version.py` — `ORBIT_SDK_VERSION = "1.9.0"`.
- `sdk/src/orbit/ipc/connection.py` — incident d'authentification IPC journalisé.
- `sdk/src/orbit/sdk/secrets.py` — `SecretValue`, `get_secret`, `SECRETS_VERSION 1.1.0`.
- `sdk/src/orbit/sdk/mcp.py` — suppression du paramètre `plugin_id` de `McpClientSession`.
- `sdk/src/orbit/sdk/__init__.py` — export réel de `SECRETS_VERSION`, `SecretsAccess`, `SecretValue`.
- `sdk/src/orbit/sdk/version.py`, `sdk/pyproject.toml`, `sdk/CHANGELOG.md` — SDK 1.9.0.
- `tests/fixtures/ipc_core.py` — `in_memory_pair(core_token=..., host_token=...)`.
- `tests/unit/test_ipc_connection.py` — jeton périmé refusé + journalisé.
- `tests/unit/test_secrets_manager.py` — rotation, backends, disque, audit, masquage.
- `tests/integration/test_mcp_consumption.py` — session d'un autre plugin refusée + auditée.
- `tests/unit/test_sdk_context.py`, `tests/unit/test_admin_api_settings.py` — versions épinglées 1.9.0.

> Les fichiers déjà modifiés par les phases 01–10 (notamment `app.py`,
> `lifecycle/manager.py`, `sdk/__init__.py`, `version.py`) conservent leurs changements
> antérieurs ; la liste ci-dessus ne décrit que les delta de 11-01.

## Architecture

### Jeton d'identité

`IdentityTokenRegistry` est un composant Core en mémoire, thread-safe (threads de service
IPC + boucle lifecycle). `issue(plugin_id, instance_id)` génère un `secrets.token_urlsafe(32)`
et **remplace** la claim précédente : un redémarrage invalide donc l'ancien jeton. `verify`
compare en temps constant (`hmac.compare_digest`), uniquement contre la claim courante, avec
filtrage optionnel `(plugin_id, instance_id)`. `revoke` ne révoque qu'une claim d'une
instance précisément identifiée (un Destroy tardif d'une ancienne activation ne casse pas la
nouvelle). `IdentityClaim.__repr__` masque toujours le jeton.

Le jeton n'est **jamais** exposé sur `PluginContext` : le contexte SDK ne reçoit que
`instance_id` (champ d'identité public, read-only). En subprocess, le jeton part dans
l'argv/environnement du Host Agent et authentifie chaque message `orbit.ipc/1` ; in-process,
il reste dans le registre Core, hors des conventions d'usage du plugin.

### Vérification IPC / MCP

- IPC : chaque message porte `(protocol, token, session)` ; `IpcConnection._authenticate`
  refuse tout mismatch et journalise l'incident côté Core et côté Host. Un processus
  relancé avec l'ancien jeton est donc refusé (test avec deux tokens différents sur une
  paire en mémoire).
- MCP : les sessions externes sont indexées par `(plugin_id, session_id)`. Un plugin qui
  présente l'id d'une session étrangère reçoit `PermissionDenied` et l'essai est audité
  (`event: identity_mismatch`, principal = caller). Les clients `mcp-client:*` restent
  authentifiés par `McpGateway` (inchangé) ; aucun jeton de session n'est renvoyé au plugin.

### SecretStore

Format sur disque inchangé (`version: 1`, JSON d'items Fernet) : les secrets de 08-02 sont
relus sans migration. Clé maîtresse : keyring OS si disponible, sinon
`data/core/secrets.key` (0600, aléatoire, local à la machine). Le fichier de secrets reste
dans l'espace plugin `data/plugins/<id>/secrets.enc` (0600, écriture atomique, jamais de
temporaire en clair). `rotate(plugin_id)` ré-encrypte un espace ; `rotate_master_key()`
déchiffre tout en mémoire, écrit la nouvelle clé dans **le même** backend, puis ré-écrit
chaque store. En cas d'échec avant ré-écriture, l'ancienne clé reste en place.

### Masquage

Deux niveaux, à la source :

1. `SecretValue` : le type dédié masque `str`/`repr`/format ; seul `.reveal()` rend la valeur.
2. `Redactor` partagé : clés sensibles + **valeurs de secrets enregistrées**. Le SecretStore
   enregistre chaque valeur lue ou écrite ; le RuntimeManager enregistre le jeton d'identité.
   Les formateurs masquent message, `**fields` structurés, et désormais le texte d'exception ;
   `OrbitError.to_structured()` masque `message` et `details` ; l'erreur IPC canonique est
   masquée.

Limite honnête : le redactor est à correspondance exacte de sous-chaîne. Une valeur
transformée (encodée, tronquée) par un plugin avant d'être loggée échappe au masquage ; c'est
pourquoi `SecretValue` (masquage par type, pas par post-traitement) est la voie recommandée.

### Audit

Le SecretStore append une entrée par opération : `principal=plugin:<id>`,
`object=secret:<name>`, `action=secret.read|written|deleted|rotated`, `result=allowed|missing|failed`,
`details={"operation": ...}`. La valeur n'apparaît jamais. La transmission de secrets à un
serveur MCP externe était déjà auditée par noms (`secret_transmission`) ; aucune
transmission implicite n'existe côté RuntimeManager (l'environnement du Host Agent ne porte
que le jeton d'identité, désormais masqué, et le log de spawn ne journalise ni argv ni env).

## Respect de OQ-07 (DEC-V25)

- **Keyring OS prioritaire** : oui, `keyring.get_password` avec service `orbit`.
- **Repli fichiers chiffrés par le Core** : oui, `secrets.enc` Fernet + clé maîtresse 0600.
- **Frontière SDK `ctx.secrets`** : oui, contrat inchangé (ajout MINOR `get_secret`).
- **Vault hors échelle v1** : aucun backend Vault.
- **Écart documenté** : la doc parle de « clé dérivée d'un secret machine » pour l'option
  fichier. L'implémentation utilise une clé **aléatoire** stockée 0600 plutôt qu'une clé
  dérivée d'un identifiant machine (hostname/MAC) : un identifiant est devinable, un aléa 0600
  est plus fort. À confirmer humainement si une dérivation machine explicite est exigée.
- **SEC-004** (PROPOSED) : implémenté conformément à la recommandation ; pas de valeur dans
  manifeste/configuration/logs/erreurs.

## Tests exécutés et résultats exacts

| Commande | Résultat |
|---|---|
| `uv run ruff check core/src sdk/src tests` | All checks passed |
| `uv run ruff format --check core/src sdk/src tests` | 303 files already formatted |
| `uv run mypy` | Success: no issues found in 169 source files |
| `make test` (complet, final) | **1542 passed, 4 warnings** (509,71 s) |
| `test_memory_rlimit_kill_is_detected` isolé (1er run complet : échec) | **1 passed** (2,81 s) |
| Nouveaux + impactés (`identity_tokens`, `sdk_identity_surface`, `secret_masking`, `secrets_manager`, `ipc_connection`, `identity_and_secrets`, `runtime_manager_subprocess`) | **50 passed** |
| `test_host_agent_ipc` + `test_hello_world_plugin` + `test_sdk_context` | **22 passed** |
| `test_mcp_consumption` (dont nouvelle session étrangère) | **12 passed** |

Aucun test annoncé sans exécution réelle.

## Mapping AC1–AC6 et tests §8

| Critère | Preuve |
|---|---|
| **AC1** jeton généré à chaque activation, lié à `(plugin_id, instance_id)`, invalidé au Destroy | `test_identity_tokens.py` (issue/verify/reissue/revoke) ; `test_in_process_activation_issues_and_revokes_identity` (claim = `context.instance_id`, révoquée au Stop) |
| **AC2** aucune API SDK ne transmet/déclare l'identité | `test_sdk_identity_surface.py` (AST sur tous les proxys, propriétés read-only, aucun champ token) ; faille `McpClientSession(plugin_id=...)` corrigée |
| **AC3** sessions IPC/MCP vérifient le jeton, invalide refusé et journalisé | `test_stale_token_of_a_restarted_plugin_is_refused_and_logged` (AuthenticationError + log) ; `test_foreign_plugin_cannot_use_another_session` (PermissionDenied + audit) |
| **AC4** `ctx.secrets` conforme OQ-07, aucune valeur en clair | `test_keyring_backend_is_preferred_when_available`, `test_keyfile_fallback_when_no_keyring`, `test_no_secret_value_in_clear_anywhere_on_disk`, `test_master_key_rotation_reencrypts_every_store` |
| **AC5** aucun secret dans logs/exceptions/réponses d'erreur | `test_secret_masking.py` (message, champs structurés, exception fichier+console, `OrbitError`, erreur IPC) ; `test_read_secret_is_registered_for_masking` |
| **AC6** tous les accès/transmissions audités, sans valeur | `test_accesses_are_audited_without_the_value` ; `test_ctx_secrets_is_audited_and_unloaded_after_destroy` ; audit `secret_transmission` existant de `test_mcp_consumption` |

Tests §8 supplémentaires :

- cycle du jeton → `test_identity_tokens.py` ;
- SecretStore par backend et repli, rotation, disque → `test_secrets_manager.py` ;
- masquage logs/exceptions → `test_secret_masking.py` ;
- in-process et subprocess même chemin d'identité → les deux tests d'intégration lifecycle ;
- session IPC refusée (jeton périmé / étranger) → `test_ipc_connection.py` ;
- après Destroy, `ctx.secrets` lève `PluginUnloadedError` (SDK-002) →
  `test_ctx_secrets_is_audited_and_unloaded_after_destroy` ;
- subprocess relancé avec l'ancien jeton → `test_reissue_invalidates_the_previous_token`
  + `test_stale_token_of_a_restarted_plugin_is_refused_and_logged` ;
- usurpation → `test_foreign_plugin_cannot_use_another_session` et l'audit
  `identity_mismatch` ; le cas « lire le jeton d'un autre plugin » est structurellement
  impossible par le SDK (AC2) et documenté comme limite in-process (ARCH-007).

## Risques restants

1. **ARCH-007** : en in-process, le jeton n'est pas une barrière anti-malice ; l'introspection
   reste possible. La détection a posteriori (audit principal/invocation) est ce qui est offert.
2. **Keyring OS réel** non exercé sur cette machine : les tests utilisent un double en mémoire ;
   le repli fichier est testé en continu. Un échec de keyring verrouillé retombe proprement.
3. **Masquage exact** : seules les valeurs enregistrées sont masquées ; les transformations
   (base64, découpage) ne le sont pas. `SecretValue` réduit ce risque à la source.
4. **Clé maîtresse** : aléa local 0600, non dérivé d'un identifiant machine (voir écart OQ-07).
5. **Jeton de session MCP** : le protocole stdio v1 ne transporte pas de jeton de session
   vérifié par le serveur externe ; l'isolation repose sur le processus dédié et la
   propriété `(plugin_id, session_id)` côté Core. À traiter si le transport HTTP post-v1 arrive.

## Divergences documentaires éventuelles

- `12-permissions-and-authorization.md` §4 dit que le jeton « vit dans le PluginContext ».
  Ici le jeton vit dans le registre Core `IdentityTokenRegistry` ; le contexte SDK ne reçoit
  que `instance_id` (le jeton en est absent par construction, ce qui renforce PERM-004).
  Précision d'interprétation, pas contradiction de la règle.
- `OQ-07` mentionne une clé « dérivée d'un secret machine » : voir l'écart documenté
  ci-dessus (clé aléatoire 0600).

## Décisions humaines

1. Confirmer que la clé maîtresse aléatoire locale (0600) satisfait l'esprit de
   « secret machine » d'OQ-07, ou demander une dérivation explicite.
2. Confirmer le bump SDK 1.9.0 (`SecretValue`, `get_secret`) comme MINOR rétrocompatible.
3. Confirmer l'interprétation « jeton hors du PluginContext, dans le registre Core ».

## Contraintes de dépôt

- `documentation/` **intacte** (aucune modification).
- Aucun commit, push, stash, checkout ou reset : tous les changements restent non commités
  (`git status` conserve les 210+ entrées antérieures plus les nouveaux fichiers de 11-01).
- Aucune modification de `prompts/README.md`, des prompts ou de `prompts/reports/decisions-journal.md`.
