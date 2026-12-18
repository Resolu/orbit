# PROMPT 05-02 — PermissionManager : moteur d'autorisation et proxys SDK

| | |
|---|---|
| **Identifiant** | 05-02 |
| **Phase** | 05 — Système de permissions |
| **Ordre** | 30 / 51 |
| **Prérequis** | 05-01 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) dont l'accès passe exclusivement par le SDK (ARCH-002). Le principe ARCH-004 impose que l'autorisation soit vérifiée **à chaque invocation**, jamais mise en cache au-delà de la durée de l'invocation (PERM-003, CAP-005, DEC-V12) : une révocation est effective à l'appel suivant. La politique est **refus par défaut, délégation humaine, granularité croissante** (PERM-001/002), avec des exceptions documentées (espace d'événements propre, UI locale). Tout service exposé à un plugin traverse un proxy qui applique la séquence identification → autorisation → encadrement → audit (CORE-006). Les permissions ne sont pas une sandbox (ARCH-007) : elles contrôlent les mécanismes exposés par le SDK.

## 2. Objectif

Implémenter le **PermissionManager** (`IPermissionManager.check()`) et brancher la séquence complète des proxys SDK sur les registres de 05-01 : toute invocation de surface SDK existante est désormais réellement autorisée, encadrée (timeout, quotas) et audité. Le mécanisme temporaire d'autorisation livré en 03-01 est remplacé.

## 3. Prérequis à vérifier

1. Prompt **05-01 VALIDATED** : CapabilityRegistry, AuthorizationRegistry et AuditLog existent et passent leurs tests.
2. Prompts **00-03 VALIDATED** et 03-01 VALIDATED : SDK en place avec son mécanisme temporaire d'autorisation, identifié comme tel dans le code et le compte rendu de 03-01.
3. Vérifier que `prompts/reports/decisions-journal.md` ne contredit pas la politique par défaut (PERM-001 est PROPOSED dans la documentation : si le journal l'a amendée, appliquer le journal — ARCH-008 s'il est VALIDATED).

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/architecture/12-permissions-and-authorization.md` — intégralement (§1 modèle, §3 politique par défaut, §4 identité/anti-usurpation, §5 déclaré ≠ accordé, §8 quotas).
2. `documentation/architecture/03-core-components.md` — §4 (séquence des proxys SDK : identification, autorisation, encadrement, audit), §3 (`IPermissionManager`).
3. `documentation/architecture/11-capability-system.md` — §5 (chaîne d'invocation, erreurs), §6 (CAP-005).
4. `documentation/architecture/07-plugin-sdk.md` — §2 (SDK-001), §7 (erreurs canoniques : `PermissionDenied`, `QuotaExceeded`…).
5. `documentation/architecture/17-security.md` — §4 (contrôles : refus par défaut, vérification à chaque invocation, identité injectée).
6. `documentation/architecture/16-monitoring-and-errors.md` — convention d'erreurs et corrélation (si utile au comptage des quotas).

## 5. Tâches à réaliser

1. **`IPermissionManager.check(consumer, capability) -> Decision`** : évalué à **chaque invocation, sans cache** (PERM-003, CAP-005) ; consulte l'AuthorizationRegistry, évalue la politique par défaut et les exceptions ; retourne une décision explicite, jamais un booléen ambigu.
2. **Politique par défaut (12 §3)** : refus par défaut pour tout accès inter-principaux ; exceptions documentées : publication dans l'espace d'événements propre du plugin (`plugin.<son-id>.*`), accès de l'UI locale selon le niveau de confirmation ; les options configurables (liste d'outils « sûrs », pré-autorisation par politique) sont câblées mais les valeurs par défaut respectent le tableau de 12 §3.
3. **Séquence des proxys SDK (CORE-006)** appliquée aux surfaces SDK existantes :
   - `ctx.events.publish` / `subscribe` (livré en 03-01) : vérification de la permission par type d'événement avant publication/abonnement ;
   - `ctx.capabilities.invoke` : identification → check → validation des payloads contre les schémas déclarés (des deux côtés, 11 §5) → encadrement (timeout, quota) → audit → proxy du fournisseur.
   - La séquence est la même pour in-process et subprocess (03 §4) ; pour subprocess, elle s'applique côté Core au Host Agent.
4. **Remplacement du mécanisme temporaire de 03-01** : retirer le stub, migrer ses points d'appel vers le PermissionManager, et **signaler le remplacement dans le compte rendu** (règle « modifications imprévues » de la feuille de route).
5. **Quotas (12 §8)** : quota de fréquence par (consommateur, capacité) et quota de taille de payload par type de capacité ; dépassement → `QuotaExceeded` + journalisation ; les quotas sont un mécanisme de **stabilité**, pas de sécurité — le documenter dans l'interface.
6. **Erreurs canoniques** : refus → `PermissionDenied` au consommateur **et** entrée d'audit (accès refusé) ; différencier `PermissionDenied` (grant absente/révoquée), `CapabilityNotFound` (fournisseur arrêté), `CapabilityUnavailable` (pause/stop en cours), `QuotaExceeded` (12 §8, 11 §5).
7. **Création de grants** : uniquement par décision humaine via l'API d'administration de 05-01 (PERM-002) ; le SDK n'expose **aucune** mutation de permissions (SDK-004) — vérifier par des tests qu'aucun chemin SDK ne crée, modifie ou révoque une grant.

## 6. Contraintes techniques

- Règles structurantes : PERM-001 à PERM-008, CAP-005, CORE-006, SDK-001, SDK-004, SEC-001.
- L'identité est **injectée par le proxy** (PERM-004, SDK-001) : le plugin ne transmet jamais son principal ; tout test d'usurpation doit échouer.
- Le PermissionManager évalue ; il ne **stocke** pas les grants (03 §1 : il délègue au Storage via l'AuthorizationRegistry).
- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est signalée, jamais appliquée.
- Si une tâche nécessite de modifier un composant d'une phase précédente (notamment le remplacement du mécanisme de 03-01) : expliquer pourquoi, identifier les conséquences, proposer la correction, et demander une validation humaine si une décision VALIDATED est remise en cause.
- **Aucun commit ni push git automatiques.**
- Les paramètres non tranchés (valeurs exactes des quotas, POLITIQUE de pré-autorisation) renvoient à `prompts/reports/decisions-journal.md` ; à défaut, implémenter les défauts documentés de 12 §8 et les rendre configurables.

## 7. Fichiers et composants concernés

- Core : `orbit.core.permissions` (PermissionManager) ; intégration dans les proxys du SDK et dans l'EventBus.
- SDK : mise à jour des proxys `ctx.events` et `ctx.capabilities` ; suppression du mécanisme temporaire de 03-01.
- Tests : nouveaux scénarios d'intégration permissions ; mise à jour des tests de 03-01 qui reposaient sur le mécanisme temporaire.

## 8. Tests attendus

Unitaires et d'intégration, au minimum :

1. **Refus par défaut** : un plugin sans grant invoque une capacité d'un autre plugin → `PermissionDenied` ; un plugin publie dans l'espace d'événements d'autrui → `PermissionDenied` ; publication dans son propre espace → autorisée.
2. **Révocation immédiate (PERM-005)** : grant active → invocation OK → révocation → l'invocation **suivante** échoue, sans redémarrage ni invalidation manuelle (cas d'échec : toute forme de cache rendant la révocation non effective).
3. **Quotas** : dépassement du quota de fréquence → `QuotaExceeded` + entrée d'audit ; payload surdimensionné → rejet avant le handler.
4. **Audit des refus** : chaque refus produit une entrée append-only avec principal, objet, décision, contexte ; les refus ne passent pas par le LoggingSystem seul.
5. **Usurpation impossible** : un plugin tentant de se présenter comme un autre principal (paramètre falsifié, identité déclarée) voit sa tentative rejetée et journalisée ; l'identité injectée par le proxy est toujours celle du Core.
6. **Encadrement** : handler dépassant le timeout → `OperationTimeout` ; exception interne du fournisseur → erreur SDK canonique, jamais l'exception brute.
7. **Aucune mutation SDK** : tentatives de création/révocation de grant depuis un plugin → rejet (SDK-004).

## 9. Critères d'acceptation

1. `check()` est appelé à chaque invocation des surfaces SDK couvertes, sans cache inter-invocations (vérifiable en révocation à chaud).
2. La politique par défaut de 12 §3 est appliquée telle quelle, exceptions comprises.
3. Les proxys SDK appliquent l'ordre CORE-006 complet : identification, autorisation, encadrement, audit.
4. Le mécanisme temporaire de 03-01 n'existe plus et son remplacement est signalé dans le compte rendu.
5. Un dépassement de quota produit `QuotaExceeded` et n'interrompt pas les autres consommateurs.
6. Tous les refus et tous les accès figurent dans l'AuditLog.
7. Aucun code plugin ne peut créer, modifier ou révoquer une grant.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés (y compris la liste exacte des points d'appel migrés depuis le mécanisme de 03-01), composants concernés, tests exécutés et résultats, critères d'acceptation validés avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. ajustement de la politique par défaut, calibration des quotas).

- **VALIDATED** : refus par défaut vérifié, révocation immédiate prouvée par test, séquence CORE-006 complète, audit des refus en place.
- **PARTIAL** : surfaces SDK partiellement couvertes — les restes sont listés nommément.
- **BLOCKED** : registres de 05-01 insuffisants ou incohérence avec une décision VALIDATED.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et les fichiers de prompts.
- Les registres de 05-01 au-delà de leur consommation (aucune restructuration de leurs interfaces sans validation).
- Les composants de la phase 04 (Core UI) : aucune modification d'UI dans ce prompt.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le piège classique est un cache « pour la performance » (dictionnaire de décisions, résultats mémorisés côté consommateur) : il viole PERM-003/CAP-005. Toute optimisation doit rester valable sous révocation à chaud.
- Ne pas confondre `PermissionDenied` et `CapabilityNotFound` : le premier décide d'une grant, le second d'une absence de fournisseur (11 §6) — l'UI et les plugins traitent les deux différemment.
- L'exception « espace d'événements propre » ne s'étend pas à l'abonnement aux événements d'autrui (12 §3 : abonnement = refus par défaut).
- Les quotas s'appliquent par (consommateur, capacité) : un consommateur saturé ne doit pas pénaliser les autres (stabilité du processus partagé, 12 §8).
- Attention aux chemins subprocess : le Host Agent applique la même séquence côté Core ; un appel proxifié via IPC ne doit pas court-circuiter le check.
