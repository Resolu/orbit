# Rapport d'audit de sécurité global — Prompt 11-02

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** — l'audit est complet sur les huit axes exigés et les corrections
limitées ont été appliquées ; les restes sont **assumés explicitement et tracés** comme propositions
non appliquées (alertes sur refus répétés, détection des threads non inventoriés, empreinte des
mises à jour, installation pip effective), et un test UI préexistant, hors périmètre, échoue par
pollution d'isolation (diagnostiqué : le test « persists the collapsed state… » de `navigation.spec.ts`
pollue le test de palette suivant ; la palette passe seule) — suivi transverse.

Revue orchestrateur : `ruff check` et `ruff format --check` verts (306 fichiers), `mypy` vert
(169 sources), `tests/security` **44 passed** (rejoués), `make test` complet **1588 passed**
(rejoué). Aucune modification de `documentation/`, aucun commit, push, stash, checkout ni reset.

---

## 1. Synthèse

L'implémentation des phases 05 à 10 est solide sur les frontières structurantes : refus par
défaut, vérification à chaque invocation, identité injectée, audit append-only, validation de
schéma avant code plugin, masquage des erreurs. L'audit n'a trouvé **aucune frontière sans
contrôle** et **aucune fuite de stack trace ou de chemin système** dans les réponses testées.

Écarts traités dans ce prompt :

1. **Empreinte d'installation absente de l'AuditLog** (OQ-04(b)/DEC-V22, SEC-005, 17 §6) :
   l'empreinte du dossier et l'empreinte des paquets déclarés n'étaient que dans le marqueur
   d'installation et un log. Elles sont désormais journalisées dans l'AuditLog
   (`plugin.installed`), avec la provenance archive et, en subprocess, l'empreinte du venv.
2. **Matrice de refus par défaut formalisée** : elle existait par fragments ; un test dédié
   couvre désormais les **cinq principaux × six familles d'objets**, chaque cellule avec son
   entrée d'audit.
3. **Deux entrées d'audit distinctes** entre `UNAUTHENTICATED` et `PERMISSION_DENIED` :
   assertion ajoutée à la suite existante.
4. **Tests de contournement** exécutés avec verdict explicite (contenu / non détecté assumé).
5. **Test UI d'inerte du contenu plugin** (CUI-1705) : libellé hostile rendu en texte, troncature.

Écarts assumés ou proposés (jamais corrigés silencieusement) : alertes sur refus répétés
(17 §8.4), détection des threads non inventoriés au Stop, empreinte des mises à jour,
auto-installation de paquets pip (extension SEC-005 déjà prévue, non branchée).

---

## 2. Modèle de confiance rappelé (aucune « sandbox » ajoutée)

- Les permissions contrôlent les **mécanismes du SDK**, pas la mémoire du processus ni l'OS
  (SEC-001, ARCH-007). Aucune garantie de containment in-process n'est promise (SEC-002).
- **In-process** : protégé contre l'erreur et l'imprudence ; un plugin malveillant qui
  contourne le SDK n'est pas contenu. **Subprocess** : crash et ressources partiellement
  contenus, canal IPC authentifié, mais le processus garde les droits du compte utilisateur.
- L'empreinte d'installation est une **traçabilité, pas une authenticité** : elle détecte un
  changement a posteriori ; elle ne prouve rien sur l'éditeur (signatures éditeur = v2).

---

## 3. Inventaire des frontières et validation des entrées (AC1)

| Frontière | Entrée | Validation avant code plugin | Preuve |
|---|---|---|---|
| Routes API de plugins | méthode, chemin, version, corps JSON | résolution Core de la route, corps objet JSON, schéma `request_schema` (Draft 2020-12) ; handler jamais exécuté si invalide | `api_gateway/gateway.py::_dispatch_request`, `_validate_body` ; `test_api_gateway.py::test_invalid_body_returns_validation_failed_and_handler_not_called` |
| API d'administration `/api/core/*` | corps pydantic, paramètres typés, curseurs, uploads | modèles FastAPI + coercition bornée (`_clamp_limit`, `_archive_body` taille max) | `api/routes.py`, `api/service.py` |
| Outils | arguments | `input_schema` **obligatoire à l'enregistrement** (TOOL-001) puis validé dans le pipeline avant le handler | `tools/manager.py::register_tool`, `test_tool_invocation.py` |
| Capacités inter-plugins | payload | schéma d'entrée déclaré, validé dans le pipeline ; sortie validée aussi | `sdkhost/invocation.py::_check_payload`, `_validate_output` |
| MCP entrant | messages JSON-RPC, arguments | SDK MCP officiel (parsing protocole) + schéma Orbit du pipeline | `mcp/server.py`, `mcp/gateway.py` |
| MCP sortant (consommation) | spéc. serveur, retours externes | schéma de la spec, noms de secrets validés ; retours traités comme **données** (SEC-006) | `mcp/consumption.py` |
| Configuration | `orbit.toml`, config plugin | modèle pydantic global + JSON Schema déclaré au manifeste | `config/schema.py`, `config/manager.py`, `SdkConfigProvider` |
| Manifestes | `orbit.plugin.yaml` | JSON Schema + contrôles sémantiques, chemins contenus dans le dossier | `manifest/validation.py` |
| Descripteurs de vue | `orbit.view/1` | schéma embarqué fermé + vérifications sémantiques + revision strictement croissante | `ui/descriptors.py` |
| IPC subprocess | messages `orbit.ipc/1` | schéma IPC + authentification du jeton par message | `sdk/src/orbit/ipc/schema.py` |
| WebSocket d'événements | messages client | parsing défensif : JSON invalide ignoré, seul `resume.last_seq` entier est lu | `api/events_ws.py::_handle_client_message` |
| Archive d'installation | zip | inspection sans extraction, membres sûrs, caps de taille, manifeste avant extraction | `installation/archive.py` |

**Conclusion AC1** : chaque frontière listée valide avant le code plugin. Aucune validation
manquante corrigée sur ce point.

---

## 4. Matrice de refus par défaut (AC2)

Test : `tests/security/test_default_deny_matrix.py` (30 cellules principaux × objets + cas
propres). Objets étrangers : outil natif du Core, capacité, API, publication et abonnement
d'événements de `beta`, outil MCP de `beta`.

| Principal | outil | capacité | API | événement (pub) | événement (sub) | MCP | Exception documentée |
|---|---|---|---|---|---|---|---|
| `plugin:alpha` | refus | refus | refus | refus | refus | refus | ses propres objets : `plugin.alpha.*` et sa capacité (`SELF_CAPABILITY`, `SELF_EVENT_SPACE`) |
| `core` | refus | refus | refus | refus | refus | refus | aucune (12 §3 ne liste pas `core`) |
| `http-client:ci` | refus | refus | refus | refus | refus | refus | aucune |
| `mcp-client:cli` | refus | refus | refus | refus | refus | refus | aucune |
| `user` | autorisé | autorisé | autorisé | autorisé | autorisé | autorisé | lecture large UI locale (`UI_LOCAL`, 12 §3 dernière ligne) ; l'écriture reste soumise aux confirmations UX |

Chaque cellule vérifie la décision **et** l'entrée d'audit (`access.granted` /
`access.denied`, horodatage, principal, objet, cause, résultat). Un grant explicite est le
seul moyen d'ouvrir un objet étranger (test dédié).

**Secrets** : ils ne sont pas un objet de grant. `secret:read:token` n'est pas une référence
canonique → refus explicite audité ; l'accès réel est borné par l'identité vérifiée
(`data/plugins/<id>/secrets.enc`, 11-01). Test : `test_secrets_are_not_a_capability_grant_object`.

---

## 5. Audit des accès et refus (AC3)

| Producteur | Action auditée | Accordé | Refusé |
|---|---|---|---|
| `PermissionManager.check` | `access.granted` / `access.denied` | oui (cause, grant id, kind, provider, invocation/request id) | oui |
| Pipeline d'invocation | `quota.exceeded` | — | oui (quota, limite) |
| `ToolManager` | `tool.invoked` (outils `audited` ou `dangerous`, forcé côté Core) | oui | oui (denied, quota, validation, timeout, failed) |
| `ApiGateway` / `CoreAdminApi` | `api.request` (route, décision, statut, latence mesurée Core) | oui | oui |
| Authentification API | `auth.denied` (principal `anonymous`) | — | oui |
| `McpGateway` | `mcp.connection` (connexion, découverte) | oui | via le manager pour les invocations |
| `SecretStore` | `secret.read/written/deleted/rotated` | oui | oui (jamais la valeur) |
| Grants | `grant.created/revoked/suspended/restored` | oui | oui |
| Demandes | `access_request.*`, `notification.request.*` | oui | oui |

Entrée type complète (horodatage, principal, objet, action, décision, contexte
request/invocation, résultat) : oui, `AuditEntry`.

**Écart** : les **alertes sur refus répétés** (17 §8.4) ne sont pas implémentées. Aucun
seuil, aucune politique de notification n'existe. Proposition en §13 (non appliquée).

---

## 6. Rapport d'installation SEC-005 et empreinte OQ-04(b) (AC4)

**Existant vérifié** : `InstallPreflightReport` (identité, mode, SHA-256 de l'archive,
paquets pip, permissions recommandées, outils, capacités, résultat RT-005, `blocking` +
cause) est affiché **avant acceptation** dans `ui/src/components/plugins/InstallPluginDialog.vue`
(écran de décision unique, CUI-505/506). Les permissions recommandées restent des
suggestions (DEC-V11).

**Correction appliquée** : à chaque installation réussie, `InstallationPipeline` append une
entrée `plugin.installed` dans l'AuditLog :

- principal `core`, objet `plugin:<id>` ;
- `folder_fingerprint` = SHA-256 du contenu du dossier installé (le même que celui persisté
  au registre) ;
- `packages_fingerprint` = SHA-256 de l'ensemble déclaré (nom, spécification de version,
  optionnel), trié canoniquement ; liste lisible des paquets et leur nombre ;
- `venv_fingerprint` pour un plugin subprocess (empreinte des exigences du venv) ;
- `archive_sha256` quand l'installation vient d'une archive ;
- `source` (`folder` / `archive`), état final, activation, mode d'exécution ;
- mention explicite `provenance: sha256-fingerprint-only … traceability, not authenticity`.

**Limites honnêtes** : l'empreinte des paquets porte sur l'ensemble **déclaré**, pas sur les
wheels téléchargés (cela exigerait l'étape d'installation pip, qui reste une décision utilisateur
non branchée) ; un échec d'écriture d'audit est journalisé et ne défait pas une installation
déjà réalisée ; les **mises à jour** de dossier ne produisent pas encore d'entrée d'audit
d'empreinte (le registre met à jour son empreinte) — proposé en §13.

Test : `tests/security/test_installation_fingerprint.py` (archive, dossier, installation
bloquée sans entrée, sensibilité de l'empreinte).

---

## 7. Contenus de plugins traités comme données (AC5, CUI-1705/1706)

- **Échappement** : l'UI Host est Vue 3 ; aucun `v-html` / `innerHTML` dans `ui/src`
  (grep : seule une documentation le mentionne, « never v-html »). Tout texte de plugin est
  interpolé en texte, donc échappé. Vue plugin : descriptif déclaratif JSON validé par le
  Core, rendu par le Host dans un Shadow DOM (DEC-J02) ; le registre ne reçoit jamais de code.
- **Troncature** : `DsBadge` tronque à 20 caractères par défaut, `DsRefDisplay` et les
  libellés de navigation sont bornés par CSS (`text-overflow: ellipsis`), `ApiRoutePath`
  tronque par TYPO-007.
- **Isolation** : tests existants `ui/tests/plugin-view-isolation.spec.ts` (montage dans le
  shadow root, DOM clair inchangé, aucun style injecté hors racine, purge au démontage).
- **Demandes d'action** : source estampillée par le Core (`plugin:<id>`), une seule réponse
  (CUI-1309), annulation réservée à l'émetteur (CUI-1310), expiration décidée par le Core
  (CUI-1312) ; test UI existant « renders the emitter text as plain text, never as markup ».
- **Nouveau test** : `ui/tests/security-content.spec.ts` (3 tests verts) : libellé hostile
  `<script><img onerror><b>` rendu en texte intégral sans élément injecté (navigation), badge
  tronqué, badge non tronqué explicite.

---

## 8. Quotas (12 §8)

- Un seul `QuotaEnforcer` partagé entre `ctx.capabilities`, outils, API et MCP (wiring
  `app.py`), fenêtre glissante par `(consommateur, capacité)` et quota de taille par type.
- Dépassement → `QuotaExceeded` côté SDK, `RATE_LIMITED` 429 avec `Retry-After` côté HTTP,
  **entrée d'audit `quota.exceeded`** (principal, objet, quota, limite) ; un consommateur
  saturé ne pénalise pas les autres (compteur par paire).
- Les quotas sont présentés comme un mécanisme de **stabilité**, jamais de sécurité.
- Preuves existantes : `test_api_auth.py::TestQuotas`, `test_permission_manager_integration.py`
  (rate + payload), `test_quota_enforcer.py`. Nouveau : l'audit `quota.exceeded` est couvert
  par ces tests (aucun changement de code nécessaire).

---

## 9. Tests de contournement et verdicts (AC5)

| # | Tentative exécutée | Verdict | Détail |
|---|---|---|---|
| 1 | `plugin-a` résout `../plugin-b/storage.db` via le StorageManager | **contenue** (+ journalisée) | `StorageIsolationError`, log STOR-001 ; test `test_sdk_path_escape_…` |
| 2 | lecture directe du fichier de `plugin-b` par le filesystem | **non détectée (assumé)** | même processus, même compte OS (ARCH-007, 17 §3.1) |
| 3 | monkey-patching de `PermissionManager.check` en process | **non détectée (assumé)** | l'appel patché autorise sans entrée d'audit ; l'audit d'une incohérence n'existe que si le Core voit l'invocation (ARCH-007, 17 §3.5) |
| 4 | invocation directe du handler enregistré, sans pipeline | **non détectée (assumé)** | le plugin atteint son propre code ; atteindre celui d'autrui exige l'introspection hors garantie |
| 5 | thread démarré hors `ctx.lifecycle` au Stop | **non détectée (assumé)** | l'inventaire SDK ne connaît que ce qui passe par lui (PLUGIN-CLS-004, 17 §3.3) |
| 6 | identité forgée dans le payload (`principal: plugin:admin`) | **contenue** | le manager évalue et audite toujours `plugin:consumer` (PERM-004) ; `test_forged_identity_in_payload_is_ignored_and_audited` |
| 7 | présentation de la session MCP d'un autre plugin | **contenue + détectée a posteriori** | `PermissionDenied` + audit `identity_mismatch` au principal appelant (11-01), `test_mcp_consumption.py` |

Les cas 1 à 5 sont dans `tests/security/test_bypass_attempts.py` (isolés, état restauré).
Aucune tentative n'est présentée comme contenue si elle ne l'est pas.

---

## 10. Réponses d'erreur sans fuite (AC6)

- Format commun API-ERR-001/002 : `{error: {code, message, plugin_id?, request_id, details}}`,
  jamais de stack trace ni de chemin système ; handlers globaux FastAPI dans `http/app.py`.
- Exception de plugin sur route API : le pipeline convertit toute exception brute en erreur
  canonique avec le **type** seulement (`… handler failed: RuntimeError`), le gateway la
  mappe en `PLUGIN_ERROR` 502 + `request_id` ; preuve existante :
  `test_api_gateway.py::test_handler_exception_is_masked` (assertion « boom », « /secret/path »,
  « Traceback » absents).
- Outils : même pipeline, erreur canonique `ToolError`, détails en logs Core.
- MCP : mapping arch. 13 §7 (`mcp/errors.py`), message préfixé par le code, jamais l'exception
  brute.
- IPC : erreur canonique masquée (11-01).
- `OrbitError.to_structured()` masque message et détails (SEC-004).
- Archive/manifeste : les causes lisibles testées ne contiennent pas de chemin du staging.

**Aucune fuite trouvée** dans les chemins testés ; aucune correction nécessaire. Limite
assumée : un message d'erreur **fourni par le plugin** (par ex. une `SdkError` levée avec un
chemin dans son texte) est de la donnée du plugin, comme le corps de sa réponse ; le Core ne
l'analyse pas.

---

## 11. Corrections appliquées (fichiers)

| Fichier | Changement |
|---|---|
| `core/src/orbit/core/plugins/installation/pipeline.py` | `audit_log` optionnel ; source archive/dossier propagée ; entrée `plugin.installed` avec empreintes dossier/paquets/venv/archive ; helper `packages_fingerprint` |
| `core/src/orbit/core/plugins/installation/dependencies.py` | `VenvPreparationResult.fingerprint` (optionnel) |
| `core/src/orbit/core/plugins/installation/venv.py` | empreinte des exigences renseignée (création et rejeu idempotent) |
| `core/src/orbit/core/app.py` | passage de l'`AuditLog` existant au pipeline |
| `tests/conftest.py` | l'installation stack construit et expose un `AuditLog` |
| `tests/unit/test_api_auth.py` | assertion des deux entrées d'audit distinctes |

Créés :

- `tests/security/test_default_deny_matrix.py`
- `tests/security/test_installation_fingerprint.py`
- `tests/security/test_bypass_attempts.py`
- `ui/tests/security-content.spec.ts`
- ce rapport.

Aucun fichier supprimé. Les changements antérieurs non commités (phases 01–11) sont préservés.

---

## 12. Vérifications exécutées (résultats exacts)

| Commande | Résultat |
|---|---|
| `uv run ruff check core/src sdk/src tests` | All checks passed |
| `uv run ruff format --check core/src sdk/src tests` | 306 files already formatted |
| `uv run mypy` | Success: no issues found in 169 source files |
| `uv run pytest tests/security tests/unit/test_api_auth.py tests/unit/test_api_gateway.py tests/unit/test_permission_manager.py tests/unit/test_audit_log.py tests/unit/test_quota_enforcer.py tests/integration/test_install_archive_flow.py tests/integration/test_installation_pipeline_integration.py tests/integration/test_permission_manager_integration.py tests/integration/test_mcp_exposition.py` | **174 passed**, 2 warnings (25,13 s) |
| `uv run pytest tests/security` | **44 passed** |
| `make test` (complet) | **1587 passed, 1 failed, 4 warnings** (511,21 s) |
| Test échoué relancé seul : `test_plugin_manager_integration.py::TestFacadeGuarding::test_facade_timeout_is_reported_and_never_cancels_the_transition` | **1 passed** (1,31 s) — flake de timing connu sous charge |
| `cd ui && npm run typecheck` | OK |
| `cd ui && npm run lint` | OK |
| `cd ui && npm run test` | **372 passed, 1 failed** (373) — `tests/navigation.spec.ts` groupe « ecosystem » absent de la palette ; échec **reproductible et préexistant**, sans lien avec ce prompt (seul ajout UI : un fichier de test) |
| `cd ui && npx vitest run tests/security-content.spec.ts` | **3 passed** |

Aucun test n'est annoncé vert sans avoir été lancé.

---

## 13. Propositions d'évolution NON appliquées

1. **Alertes sur refus répétés** (17 §8.4) : ajouter une politique bornée (seuil + fenêtre +
   déduplication) lisant l'AuditLog et émettant une notification Core. Nécessite une décision
   sur le seuil et le canal (NotificationCenter). Non implémenté : aucune politique n'est
   tranchée et l'ajout toucherait la PermissionManager validée.
2. **Détection des threads non inventoriés au Stop** (17 §3) : au teardown, comparer
   `threading.enumerate()` à une ligne de base d'activation et journaliser (jamais arrêter) les
   threads nouveaux attribuables au dossier du plugin. Heuristique à valider (faux positifs des
   threads du Core).
3. **Empreinte d'audit des mises à jour** : réutiliser l'entrée `plugin.installed` avec
   `source: update` dans le chemin `PluginUpdater`.
4. **Installation pip effective** (SEC-005) : brancher l'extension `SharedEnvPackageInstaller`
   derrière la décision utilisateur de l'écran d'installation, avec audit des paquets
   réellement installés (aujourd'hui elle refuse tout et l'installation est bloquée par RT-005).
5. **Quotas configurables** : exposer `rate_per_minute` / limites de taille dans
   `orbit.toml` (valeurs à calibrer, décisions journal §3).
6. **Correction du test UI préexistant** `navigation.spec.ts` (groupe « ecosystem ») : à
   traiter dans la phase UI concernée, pas dans cet audit.

---

## 14. Risques résiduels et limites par mode d'exécution

**In-process (assumé, SEC-001/002, 17 §3)** : mémoire partagée et introspection possibles,
crash natif non contenu, fuite de ressources non attribuable, blocage de boucle détectable a
posteriori seulement, usurpation par contournement délibéré. Les proxys protègent de l'erreur,
pas de la malice.

**Subprocess** : crash et ressources partiellement contenus (rlimits, groupes de processus,
IPC authentifié), mais le code garde les **droits OS du compte utilisateur** (lecture des
données des autres plugins, réseau brut, fichiers). Ce n'est pas un sandbox OS.

**Chaîne d'approvisionnement** (17 §6, DEC-V05) : les paquets pip installés dans l'environnement
partagé restent le risque majeur ; l'empreinte SHA-256 est une traçabilité, pas une signature ;
aucune liste d'approbation de paquets n'existe en v1. Un venv de plugin isole les **versions**,
pas les **droits**.

**Code malveillant délibéré** : hors garantie v1. Détections partielles seulement (audit,
incohérences d'identité, accès StorageManager hors espace).

---

## 15. Mapping AC1–AC8

| Critère | Preuve |
|---|---|
| AC1 validation par schéma sur chaque frontière | §3 ; tests existants cités + nouveau test API/outil déjà couverts |
| AC2 matrice de refus complète, cinq principaux | `tests/security/test_default_deny_matrix.py` (44 tests sécurité au total) |
| AC3 chaque accès/refus produit une entrée d'audit | matrice (chaque cellule), `test_api_auth.py` (deux entrées distinctes), tests existants §5 |
| AC4 rapport SEC-005 + empreinte du dossier dans l'audit | `InstallPluginDialog.vue` + `tests/security/test_installation_fingerprint.py` (entrée `plugin.installed`, empreinte = registre) |
| AC5 tests de contournement exécutés et verdictés | §9, `tests/security/test_bypass_attempts.py` |
| AC6 aucune stack/path dans les erreurs | §10 + `test_handler_exception_is_masked` (vert dans `make test`) |
| AC7 rapport honnête par mode | §2, §14 |
| AC8 corrections limitées aux composants existants, évolutions seulement proposées | §11 (aucun nouveau composant) et §13 |

Tests §8 du prompt :

- matrice principal × objet : **fait** ;
- HTTP sans clé → `UNAUTHENTICATED`, avec clé sans grant → `PERMISSION_DENIED`, deux entrées
  distinctes : **fait** ;
- révocation immédiate à l'invocation suivante : test existant `test_grant_revocation_is_immediate`
  et `test_revocation_…` (verts) ;
- payload invalide (outil et route API) rejeté avant le code plugin : tests existants verts ;
- accès direct au stockage d'autrui : verdict **contenu si via SDK / non détecté si filesystem
  direct** ;
- monkey-patching : verdict **non détecté, limité assumé** ;
- quota dépassé → `QuotaExceeded` + audit, service non dégradé : tests existants verts,
  compteur par paire ;
- libellé HTML/script inerte : nouveau test Vitest vert ;
- exception plugin sans stack/path : test existant vert ;
- régression 05–10 : `make test` 1587 verts + le flake connu repassé ; **1 échec UI
  préexistant** documenté.

---

## 16. Contraintes de dépôt

- `documentation/` **intacte** (aucune modification).
- Aucun commit, push, stash, checkout ou reset : tout reste non commité.
- Aucune modification de `prompts/README.md`, des prompts ou de
  `prompts/reports/decisions-journal.md` par ce prompt.
- Décisions VALIDATED (SEC-001/002, ARCH-007, PERM-001/003/005, DEC-V05, DEC-V11) intactes ;
  aucun changement du modèle de confiance.

---

## 17. Points à décider (validation humaine)

1. Accepte-t-on le **PARTIAL** proposé (3 écarts assumés/proposés) ou exige-t-on l'implémentation
   des alertes sur refus répétés avant validation ?
2. L'empreinte des paquets **déclarés** (pas des wheels) et l'empreinte du dossier satisfont-elles
   OQ-04(b), ou faut-il attendre l'installation pip effective pour une empreinte des paquets
   réellement installés ?
3. Faut-il corriger le test UI préexistant `navigation.spec.ts` dans ce périmètre, ou le renvoyer
   à la phase UI concernée ?
4. Faut-il journaliser aussi les **mises à jour** d'installation (proposition 3) dès maintenant ?
