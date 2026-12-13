# PROMPT 11-01 — Identité des plugins et gestion des secrets

| | |
|---|---|
| **Identifiant** | 11-01 |
| **Phase** | 11 — Sécurité et durcissement |
| **Ordre** | 47 / 51 |
| **Prérequis** | 00-03, 05-02, 08-02 VALIDATED ; décision OQ-07 disponible dans `prompts/reports/decisions-journal.md` |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins : les mécanismes (cycle de vie, permissions, stockage, API, MCP, outils, supervision, UI) sont dans le Core, aucune logique métier (ARCH-001) ; les plugins n'accèdent au Core qu'au travers du SDK (ARCH-002). Le système de permissions n'est pas une sandbox (ARCH-007, SEC-001/002) : il contrôle les mécanismes exposés par le SDK, pas la mémoire ni l'OS. L'identité d'un plugin est émise par le Core et injectée par les proxys, jamais auto-déclarée (PERM-004, DEC-P08, SDK-001). Les permissions sont vérifiées à chaque invocation, sans cache (PERM-003). Les plugins subprocess communiquent par IPC JSON-RPC authentifiée (RT-003, DEC-P07) ; un plugin peut consommer des serveurs MCP externes dont les sessions sont arrêtées au Stop.

## 2. Objectif

Rendre effectifs les mécanismes d'identité et de protection des secrets restés partiels dans les phases précédentes : jeton d'identité réellement généré, injecté et vérifié (DEC-P08), stockage chiffré des secrets via `ctx.secrets` selon la décision OQ-07, masquage systématique des secrets dans les logs et les erreurs, audit des accès et transmissions de secrets.

## 3. Prérequis à vérifier

- 00-03, 05-02 (PermissionManager et proxys vérifiant à chaque invocation) et 08-02 (consommation MCP externe, sessions par plugin) sont VALIDATED.
- `prompts/reports/decisions-journal.md` existe et contient la décision OQ-07 (gestion des secrets) avec l'option retenue.
- Les composants PluginContext (07 §2), proxys SDK (CORE-006), AuditLog (12 §7), LoggingSystem (03 §6) et sessions MCP externes (13 §4) existent et sont opérationnels.

Si la décision OQ-07 est absente ou encore RESTE-OPEN : s'arrêter avec **BLOCKED** (demander son tranchage au commanditaire, jamais l'inventer).

## 4. Documents à consulter

- `documentation/architecture/17-security.md` — §4 (contrôles API/outils/secrets), §5 (processus externes), §7 (identité et anti-usurpation).
- `documentation/architecture/12-permissions-and-authorization.md` — §1 (principaux), §4 (identité et protection contre l'usurpation, DEC-P08), §7 (AuditLog).
- `documentation/architecture/09-runtime-and-dependencies.md` — §4.1 (protocole IPC v1 : sécurité du canal, jeton transmis à l'init et re-signé à chaque session).
- `documentation/architecture/07-plugin-sdk.md` — §2 (PluginContext, SDK-001), §3.3 (stockage et SecretStore).
- `documentation/architecture/19-open-questions.md` — OQ-07 (options et recommandation : keyring OS avec repli fichier chiffré).
- `prompts/reports/decisions-journal.md` — entrée OQ-07 (option retenue, seule faisant foi pour l'implémentation).

## 5. Tâches à réaliser

1. **Jeton d'identité effectif (DEC-P08)** : vérifier ou implémenter la génération du jeton `PluginIdentity` par le LifecycleManager à chaque activation, lié au couple `(plugin_id, instance_id)`, conservé hors de portée des conventions normales d'usage du plugin, émis à l'Initialize et invalidé au Destroy (SDK-002).
2. **Injection par tous les proxys SDK** : passer en revue chaque service du PluginContext (`ctx.api`, `ctx.tools`, `ctx.mcp`, `ctx.capabilities`, `ctx.events`, `ctx.storage`, `ctx.secrets`, `ctx.ui`, `ctx.permissions`) et vérifier que chaque appel porte l'identité injectée par le proxy. Interdire toute API SDK permettant à un plugin de transmettre ou déclarer son identité (PERM-004) : un audit statique du SDK MUST le confirmer, toute API d'identité en paramètre est corrigée.
3. **Vérification à l'init des sessions IPC** : le jeton est transmis à l'initialisation de la session subprocess et re-signé à chaque session ; le Core refuse tout message d'un processus dont le jeton ne correspond pas au `(plugin_id, instance_id)` attendu (09 §4.1, RT-003). Un jeton expiré (plugin redémarré) est rejeté avec incident journalisé.
4. **Vérification des sessions MCP** : les connexions MCP externes par plugin (08-02) vérifient l'identité du plugin à l'établissement et à chaque opération ; les clients `mcp-client:*` restent authentifiés par le McpGateway (13 §6) ; les jetons de session ne fuient jamais vers le plugin consommateur.
5. **`ctx.secrets` chiffré (OQ-07)** : implémenter le SecretStore selon l'option retenue dans `prompts/reports/decisions-journal.md` (recommandation de la documentation : keyring OS — macOS Keychain, Windows Credential Manager, secret-service — avec repli fichier chiffré `data/plugins/<id>/secrets.enc`, clé dérivée d'un secret machine). Les secrets ne sont jamais dans les manifestes ni la configuration (SEC-004). L'implémentation reste encapsulée : un changement ultérieur de backend ne casse pas le contrat SDK.
6. **Masquage des secrets** : le LoggingSystem masque toute valeur de secret dans les messages et champs structurés (SEC-004) ; les réponses d'erreur — y compris les erreurs structurées du SDK et les formats API-ERR-001/002 — ne contiennent jamais un secret ni un fragment ; masquage applicable aussi côté UI (CUI-1203).
7. **Audit des accès aux secrets** : chaque lecture/écriture du SecretStore est journalisée dans l'AuditLog (PERM-007) avec principal, opération, résultat — jamais la valeur du secret.
8. **Transmission tracée aux subprocess/MCP externes** : quand un plugin transmet explicitement un secret à l'environnement d'un subprocess ou à un serveur MCP externe (17 §5), l'opération est journalisée dans l'audit (destinataire, horodatage, nom de la clé — jamais la valeur). Aucune transmission implicite.

## 6. Contraintes techniques

- Aucune modification de `documentation/` (intégralement). Toute correction nécessaire est proposée dans le compte rendu, jamais appliquée.
- En cas de modification imprévue d'un composant d'une phase précédente (proxys, LifecycleManager, LoggingSystem, sessions MCP) : expliquer pourquoi, identifier les conséquences, proposer la correction, et demander validation si une décision VALIDATED (PERM-004, DEC-P08, SDK-001/002, SEC-004) est remise en cause.
- Respecter les statuts de règles : SEC-001/002 sont VALIDATED (limites documentées telles quelles) ; SEC-004 est PROPOSED — l'implémenter conformément à la recommandation, signaler au compte rendu si la décision OQ-07 la contredit.
- Le masquage des secrets s'applique à la source (LoggingSystem, sérialisation d'erreurs), pas par post-traitement approximatif : les objets secrets sont d'un type dédié dont la représentation textuelle est masquée par défaut.
- Pas de commit ni de push git automatiques ; vérifier l'état du dépôt avant modification.
- Code typé, gestion explicite des erreurs, TDD.

## 7. Fichiers et composants concernés

- `orbit/core/security/` (ou emplacement équivalent de la phase 11) : génération et validation du jeton d'identité, intégration SecretStore.
- `orbit/sdk/` : sous-contexte `ctx.secrets`, durcissement des proxys (aucune fuite d'identité).
- Modifications ciblées : LifecycleManager (émission/invalidation du jeton), Host Agent et RuntimeManager (authentification IPC), LoggingSystem (masquage), AuditLog (événements secrets), McpGateway (sessions externes).
- `data/plugins/<id>/secrets.enc` (repli fichier chiffré) — jamais dans `plugins/` ni dans la configuration.

## 8. Tests attendus

- **Unitaires** : cycle de vie du jeton (génération à l'activation, liaison `(plugin_id, instance_id)`, invalidation au Destroy) ; SecretStore sur chaque backend disponible et sur le repli (écriture, lecture, rotation, absence de valeur en clair sur disque) ; masquage de secrets dans les logs et les exceptions.
- **Intégration** : un plugin in-process et un plugin subprocess passent par le même chemin d'identité ; session IPC refusée avec un jeton périmé ou d'un autre plugin ; audit des accès aux secrets correctement peuplé.
- **Cas d'échec obligatoires** :
  - usurpation : un plugin tente d'invoquer une capacité « au nom de » un autre plugin — échec `PermissionDenied` + entrée d'audit (17 §7) ;
  - un plugin tente de lire le jeton d'un autre plugin ou de contourner le proxy — l'incohérence principal/invocation est visible dans l'audit ;
  - un secret est volontairement présent dans un message de log, une exception et une réponse d'erreur : il est masqué dans les trois cas (aucun test ne s'arrête au cas nominal) ;
  - après Destroy, `ctx.secrets` lève `PluginUnloadedError` (SDK-002) ;
  - un subprocess relancé avec l'ancien jeton est refusé.

## 9. Critères d'acceptation

1. Un jeton d'identité est généré à chaque activation, lié à `(plugin_id, instance_id)`, et invalidé au Destroy.
2. Aucune API SDK ne permet à un plugin de transmettre ou déclarer son identité (vérifié par revue et par test).
3. Les sessions IPC subprocess et MCP externes vérifient le jeton ; un jeton invalide est refusé et journalisé.
4. `ctx.secrets` chiffre selon l'option OQ-07 du journal des décisions ; aucune valeur de secret n'apparaît en clair dans les fichiers de données ni en mémoire des logs.
5. Aucun secret n'apparaît dans les logs, les exceptions ou les réponses d'erreur (tests de masquage verts).
6. Tous les accès et transmissions de secrets figurent dans l'AuditLog, sans jamais contenir la valeur.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé ; résumé des changements ; fichiers créés/modifiés ; résultats des tests (y compris cas d'échec) ; confirmation du respect de l'option OQ-07 ; écarts éventuels entre recommandation SEC-004 et implémentation ; risques restants ; décisions nécessitant une intervention humaine.

- **VALIDATED** : tous les critères d'acceptation sont démontrés, tests verts, aucune documentation modifiée.
- **PARTIAL** : une partie du périmètre (ex. un backend keyring indisponible sur l'environnement) est couverte par le repli documenté, avec restes listés.
- **BLOCKED** : décision OQ-07 absente, ou composant prérequis manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- `prompts/README.md` et les fichiers de prompts (y compris `prompts/reports/decisions-journal.md` : lecture seule).
- Les décisions VALIDATED : DEC-P08, PERM-003/004, SDK-001/002, SEC-001/002, RT-003.
- Les composants hors périmètre (ToolRegistry, ApiGateway, UI Host) au-delà du raccordement des proxys existants.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le jeton d'identité in-process n'est pas une barrière anti-malice (ARCH-007) : ne pas sur-vendre la protection ; les tests de contournement délibéré documentent la détection a posteriori (17 §3), pas l'impossibilité.
- Ne pas casser le contrat SDK existant : les plugins écrits pour les phases 03–08 MUST continuer de fonctionner sans modification ; toute rupture SDK est signalée et justifiée.
- L'implémentation keyring OS dépend de l'environnement de test : prévoir le repli fichier chiffré testé en continu (CI et machine sans keyring).
- Attention aux valeurs de secrets transitant par les champs structurés du logger : le masquage doit couvrir les champs libres (`**fields`), pas seulement les messages.
- La transmission des secrets aux subprocess passe par l'environnement du processus : vérifier qu'elle n'est pas journalisée par le RuntimeManager (spawn logs).
