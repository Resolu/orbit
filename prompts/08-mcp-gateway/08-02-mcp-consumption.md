# PROMPT 08-02 — Consommation de serveurs MCP externes

| | |
|---|---|
| **Identifiant** | 08-02 |
| **Phase** | 08 — MCP Gateway |
| **Ordre** | 40 / 51 |
| **Prérequis** | 08-01 VALIDATED · 05-03 VALIDATED (demandes d'accès) · 00-03 VALIDATED · décision OQ-07 disponible dans `prompts/reports/decisions-journal.md` |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; les plugins n'accèdent au Core qu'au travers du SDK (ARCH-002) et toute invocation est autorisée au moment de l'invocation, sans cache (ARCH-004, PERM-003). La phase 08-01 a validé Orbit comme **serveur** MCP ; ce prompt traite le rôle symétrique : un plugin peut **consommer des serveurs MCP externes** (GitHub MCP, Drive…). Un serveur MCP externe est du **code tiers non approuvé** : lancé dans un processus séparé avec rlimits, son retour est traité comme une donnée, jamais comme une instruction (MCP-CONS-004, SEC-006, 17 §5). Les secrets ne transitent jamais par le manifeste ni la configuration (MCP-CONS-003, CFG-003) : ils passent par `ctx.secrets`.

## 2. Objectif

Implémenter la consommation MCP : `ctx.mcp.connect_external(McpServerSpec)` côté SDK, sessions dédiées par plugin consommateur, autorisation `mcp:consume:*` vérifiée à chaque connexion, processus séparés avec rlimits, stockage chiffré minimal des secrets (`ctx.secrets`) selon la décision OQ-07, reconnexion et états de connexion, arrêt des sessions au Stop du plugin.

## 3. Prérequis à vérifier

- 08-01 VALIDATED (McpGateway en place, mapping d'erreurs, audit) ; 05-03 VALIDATED (`request_access`, consultation `ctx.permissions`).
- 00-03 VALIDATED ; 03-05 VALIDATED si disponible (RuntimeManager : réutiliser son mécanisme de spawn/rlimits/process groups) — sinon s'appuyer sur le socle subprocess existant et le signaler.
- `prompts/reports/decisions-journal.md` contient la décision **OQ-07** (stockage des secrets chiffré). Si OQ-07 est RESTE-OPEN, s'arrêter avec **BLOCKED** : la consommation MCP sans secrets chiffrés exposerait des jetons en clair.
- Le cycle de vie (02-04) expose bien un point d'ancrage au Stop du plugin (retrait des ressources, LC-006).

## 4. Documents à consulter

- `documentation/architecture/13-mcp-gateway.md` — **§4 intégralement** (exemple `connect_external`, MCP-CONS-001 à 004), §8 (registre des règles).
- `documentation/architecture/17-security.md` — **§5** (risques des processus externes : rlimits, secrets, zombies), §4 (contrôles : secrets jamais loggés), §1 (franchise sur les limites).
- `documentation/architecture/07-plugin-sdk.md` — §3.8 (sous-contexte `ctx.mcp`), §3.2 (`ctx.secrets`), §7 (erreurs canoniques du SDK).
- `documentation/architecture/09-runtime-and-dependencies.md` — §1, §3 (RuntimeManager, rlimits), §4.1 (canal authentifié, timeouts).
- `documentation/architecture/12-permissions-and-authorization.md` — §3 (consommation MCP externe en refus par défaut), §6 (cycle des grants), §7 (audit).
- `documentation/architecture/15-configuration-and-storage.md` — §5 (CFG-003, secrets hors configuration), §6 (données internes du Core).
- `prompts/reports/decisions-journal.md` — décisions OQ-07 (et OQ-05 le cas échéant).

## 5. Tâches à réaliser

1. **`McpServerSpec` et API SDK** : implémenter `ctx.mcp.connect_external(McpServerSpec)` (nom, transport `stdio`/`http`, commande, env, timeouts) et l'objet session retourné (`list_tools`, `call_tool`, états). Le plugin ne touche jamais directement au processus (ARCH-002).
2. **Autorisation à chaque connexion** : vérifier `mcp:consume:external` (ou `mcp:consume:<serveur>`) via le PermissionManager à **chaque** connexion, et à chaque appel si la politique l'exige (MCP-CONS-001, PERM-003) ; refus par défaut (PERM-001), décision journalisée dans l'audit (PERM-007).
3. **Session dédiée au plugin consommateur** : chaque plugin possède ses propres connexions et secrets ; un serveur MCP externe n'est **jamais** partagé entre plugins (MCP-CONS-002) ; la session est arrêtée au Stop du plugin (et invalidée au Destroy) — brancher sur le LifecycleManager comme retrait des autres capacités (LC-006).
4. **Processus séparé et rlimits** : lancer le serveur externe dans un processus séparé (mode stdio : commande du `McpServerSpec`) avec rlimits (mémoire, CPU, fichiers ouverts, processus enfants — 16 §6, 17 §5) et terminaison du processus **et de ses enfants** (process groups, anti-zombie) ; timeouts sur chaque appel.
5. **Secrets** : implémenter dans `ctx.secrets` le **stockage chiffré minimal** selon la décision OQ-07 du journal (clé/keystore choisis par le commanditaire) : set/get/delete, chiffrement au repos dans l'espace du plugin, jamais en clair dans `orbit.toml`, le manifeste ou les logs (CFG-003, SEC-004) ; transmission au serveur externe uniquement via l'env explicite du `McpServerSpec`, tracée dans l'audit. Le durcissement complet (masquage global, rotation) reste en **11-01** : le signaler dans le compte rendu.
6. **Retours = données** : tout résultat d'un serveur externe est traité comme une donnée, jamais interprétée comme une instruction (SEC-006) ; validation des entrées/sorties contre les schémas déclarés par le plugin consommateur.
7. **MCP-CONS-003 et états de connexion** : implémenter les états `connected` / `disconnected` / `reconnecting` (avec compteur de tentatives et backoff, annulable), les événements de changement d'état sur l'EventBus (pour l'UI de 08-03), la reconnexion automatique bornée, et les erreurs SDK canoniques (`CapabilityUnavailable`, `OperationTimeout`, `PermissionDenied`) en cas d'échec.
8. **Audit** : journaliser chaque connexion, reconnexion, arrêt de session et appel `call_tool` (principal plugin, serveur, outil, résultat) ; journaliser les transmissions de secrets sans jamais en logger la valeur.

## 6. Contraintes techniques

- ARCH-002, ARCH-004, ARCH-007 (franchise : rlimits ≠ sandbox OS, à documenter tel quel) ; MCP-CONS-001 à 004 ; SEC-004, SEC-006 ; PERM-001, PERM-003, PERM-007 ; CFG-003 ; RT-003 (opérations IPC bornées et authentifiées).
- **Interdiction de modifier `documentation/`** : toute correction est proposée dans le compte rendu, jamais appliquée.
- Modification imprévue d'un composant d'une phase précédente : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Aucun commit ni push git automatiques ; vérifier l'état du dépôt avant de commencer.
- Pas de mécanisme de partage de sessions entre plugins, même à la demande : c'est une interdiction, pas une optimisation future (MCP-CONS-002).
- Un serveur externe en échec ne doit jamais bloquer le Stop du plugin : l'arrêt de session est forcé après timeout.

## 7. Fichiers et composants concernés

- Nouveau : partie consommation du paquet `orbit/core/mcp_gateway/` (gestionnaire de sessions externes, spawn/rlimits, états de connexion) ; extension SDK `orbit.sdk` (`ctx.mcp.connect_external`, `McpServerSpec`, session) ; stockage `ctx.secrets` minimal.
- Modifié : LifecycleManager (hook d'arrêt des sessions), PermissionManager (politique `mcp:consume:*`), AuditLog (nouveaux types d'événements).
- Tests : `tests/mcp/consumption/`.

## 8. Tests attendus

- **Intégration — serveur MCP factice (fourni par les tests, script stdio minimal)** :
  - connexion stdio réussie après grant `mcp:consume:external` ; `list_tools` et `call_tool` renvoient les résultats du serveur factice ;
  - session coupée au Stop : arrêter le plugin → le processus du serveur factice est terminé (pid inexistant, enfants inclus) ; au redémarrage du plugin, une nouvelle session est créée ;
  - refus sans permission : sans grant, `connect_external` lève `PermissionDenied` **avant** tout spawn, entrée d'audit vérifiée ;
  - revocation en cours d'usage : révoquer la grant puis `call_tool` → échec si la politique exige la vérification par appel ;
  - crash du serveur externe : tuer le processus → état `disconnected` + incident journalisé + reconnexion bornée ;
  - timeout d'appel : serveur factice qui ne répond pas → `OperationTimeout`, processus terminé selon la politique.
- **Secrets** : un secret défini via `ctx.secrets` n'apparaît en clair ni dans `orbit.toml`, ni dans le manifeste, ni dans les logs (scan automatique des logs de test) ; la transmission au subprocess est tracée en audit sans valeur.
- **Cas d'échec à couvrir** : deux plugins demandant le même serveur externe (deux processus distincts, aucune session partagée) ; commande de serveur invalide (échec propre, état `disconnected`, pas de hang) ; serveur qui écrit une sortie illisible (traitée comme donnée/erreur, jamais exécutée).

## 9. Critères d'acceptation

1. `ctx.mcp.connect_external` connecte un plugin à un serveur MCP stdio factice et permet `list_tools` / `call_tool`.
2. Aucune connexion n'est établie sans grant `mcp:consume:*` valide, vérifiée à chaque connexion (preuve d'audit).
3. Le Stop du plugin termine le processus du serveur externe et ses enfants ; aucune session ne survit au plugin.
4. Chaque serveur externe tourne dans un processus séparé avec rlimits effectives ; deux plugins consommant le même serveur n'ont aucun processus partagé.
5. Les secrets transitent par `ctx.secrets` chiffré (OQ-07), jamais par la configuration ou les logs.
6. Les états `connected`/`disconnected`/`reconnecting` sont publiés sur l'EventBus et consommables par l'UI.
7. Toutes connexions, appels et arrêts sont audités ; aucune documentation modifiée ; aucun commit automatique.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, composants concernés, tests exécutés et résultats (y compris échecs), critères validés avec preuve (notamment preuves d'audit et de terminaison de processus), risques (17 §5 : limites à documenter honnêtement), décisions nécessitant une intervention humaine (écart OQ-07, durcissement reporté à 11-01).

- **VALIDATED** : critères 1–7 remplis, session coupée au Stop prouvée, refus sans permission prouvé.
- **PARTIAL** : durcissement secrets ou reconnexion avancée partiellement traités et explicitement reportés.
- **BLOCKED** : OQ-07 non tranchée dans le journal, ou mécanisme subprocess/rlimits indisponible.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- Les autres fichiers de `prompts/` et `prompts/reports/decisions-journal.md` (lecture seule).
- Le McpGateway côté exposition de 08-01 hors extensions explicitement nécessaires à la consommation ; toute autre modification = procédure de la section 6.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne jamais traiter la sortie d'un serveur MCP externe comme exécutable (SEC-006) : c'est le piège principal de la consommation.
- Les secrets : implémenter le **minimum** chiffré d'OQ-07 ici ; ne pas réimplémenter le durcissement de 11-01, mais ne pas non plus laisser un stockage en clair « temporaire ».
- Vérifier la terminaison des **enfants** du processus serveur (npx spawns des sous-processus) : un orphelin qui survit au Stop est un échec.
- La vérification d'autorisation « à chaque connexion » ne dispense pas du refus par défaut initial : un plugin sans aucune grant ne doit même pas tenter de spawn.
- Ne pas exposer les serveurs externes consommés via la surface `orbit-mcp` : ce sont deux rôles distincts (13 §1, CUI-1001).
