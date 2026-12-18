# PROMPT 08-01 — Exposition MCP : Orbit comme serveur MCP

| | |
|---|---|
| **Identifiant** | 08-01 |
| **Phase** | 08 — MCP Gateway |
| **Ordre** | 39 / 51 |
| **Prérequis** | 05-02 VALIDATED · 00-03 VALIDATED · décision OQ-05 disponible dans `prompts/reports/decisions-journal.md` |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins : il fournit les mécanismes (cycle de vie, permissions, stockage, événements, API HTTP, MCP, outils, supervision, UI) et n'implémente aucune logique métier (ARCH-001). Les plugins n'accèdent au Core qu'au travers du SDK (ARCH-002) et toute invocation de capacité est autorisée au moment de l'invocation, sans cache (ARCH-004, CAP-005, PERM-003). Le McpGateway est un **adaptateur** entre MCP et le système de capacités (DEC-V14, DEC-V15) : il n'invente pas un second modèle d'autorisation (MCP-001), une capacité exposée via MCP est d'abord une capacité Orbit (11). Un plugin n'héberge jamais son propre serveur MCP (MCP-002) ; tout est agrégé derrière l'identité MCP unique `orbit-mcp`. Le Core n'expose qu'un seul serveur HTTP (GLOB-001) : aucun port supplémentaire ne doit être ouvert.

## 2. Objectif

Implémenter le côté **exposition** du McpGateway : un serveur MCP `orbit-mcp`, bâti sur le SDK MCP officiel Python et monté sur l'ASGI du serveur central, qui agrège les tools / resources / prompts déclarés par les plugins actifs, filtre les découvertes par autorisation du client, route les invocations vers les proxys des plugins, mappe les erreurs MCP ↔ codes Orbit et journalise les invocations.

## 3. Prérequis à vérifier

- Les prompts 05-01 (registres de capacités et d'autorisations) et 05-02 (PermissionManager) sont VALIDATED : `CapabilityRegistry`, `AuthorizationRegistry`, `AuditLog` et le moteur de refus par défaut existent et sont testés.
- Le prompt 00-03 est VALIDATED (feuille de route consolidée).
- `prompts/reports/decisions-journal.md` existe et contient la décision **OQ-05** (authentification des clients externes, jetons nommés) : consulter l'option retenue avant toute implémentation de l'authentification MCP. Si la décision est RESTE-OPEN, s'arrêter avec **BLOCKED** et le signaler.
- Le ToolRegistry (06-01) peut ne pas être encore VALIDATED : dans ce cas, le routage `tools/call` s'appuie sur le mécanisme d'invocation de capacités de la phase 05 et sera re-branché sur le ToolRegistry lorsque 06-01 sera validé — le signaler dans le compte rendu.

## 4. Documents à consulter

- `documentation/architecture/13-mcp-gateway.md` — §1 (position, non-duplication), §2 (responsabilités), §3 (exposition : transports, surface, flux), §6 (authentification des clients MCP), §7 (mapping erreurs MCP ↔ codes Orbit), §8 (registre des règles).
- `documentation/architecture/11-capability-system.md` — §1–2 (registres, référence canonique `<kind>:<provider>:<name>@<major>`, kind `mcp`), §5 (encadrement d'invocation), §6 (vivacité : capacités retirées avant `on_stop`, LC-006).
- `documentation/architecture/12-permissions-and-authorization.md` — §1 (principaux, dont `mcp-client:<nom>`), §3 (politique par défaut : client MCP → outils en refus par défaut), §6 (cycle de vie des grants), §7 (AuditLog).
- `documentation/architecture/02-global-architecture.md` — GLOB-001 (serveur HTTP unique), GLOB-003 (garde-fou).
- `documentation/architecture/14-tool-system.md` — §1–4 (outils, schémas, timeouts) pour le mapping des tools.
- `documentation/architecture/05-plugin-manifest.md` — MANIFEST-001 (rapprochement déclarations manifeste ↔ inscriptions).
- `prompts/reports/decisions-journal.md` — décision OQ-05 (et toute décision influenceant les transports MCP).

## 5. Tâches à réaliser

1. **Composant McpGateway** : créer le composant Core `McpGateway` (arch. 03 §1) avec son interface, câblé sur `CapabilityRegistry`, `AuthorizationRegistry`, `AuditLog`, `PluginRegistry` et le bus d'événements ; démarré/arrêté par le bootstrap (01-02) sans port supplémentaire (GLOB-001).
2. **Serveur MCP `orbit-mcp`** : implémenter le serveur avec le SDK MCP officiel Python (`mcp`), monté sur l'ASGI du serveur central. Transports selon la décision OQ-05 du journal : **stdio v1 recommandé** ; HTTP/SSE (Streamable HTTP) uniquement si la décision le valide — sinon le code laisse une frontière claire pour un ajout post-v1, sans l'implémenter.
3. **Enregistrement des capacités MCP des plugins** : traiter les inscriptions `ctx.mcp.register_tool` / `register_resource` / `register_prompt` effectuées en Initialize, rapprochées du manifeste (`capabilities: [{kind: mcp, …}]`, MANIFEST-001) ; tout écart manifeste ↔ inscriptions suit la politique de la phase 02 (rétrogradation, LC-005).
4. **Découverte filtrée** : implémenter l'agrégation `tools/list`, `resources/list`, `prompts/list` sur tous les plugins **actifs** ; la liste retournée à un client est filtrée par les grants de son principal : chaque client MCP est un principal `mcp-client:<nom>` avec refus par défaut (MCP-AUTH-001, PERM-001) — deux clients voient des listes différentes. Une invocation d'objet non listé est vérifiée à nouveau à l'invocation (ARCH-004 : découverte ≠ autorisation, jamais de cache, CAP-005).
5. **Authentification des clients** : selon OQ-05 — client stdio local (confiance loopback, l'autorisation reste par outil) et, si validé, jeton révocable par client distant. Refuser tout client sans principal résoluble.
6. **Routage `tools/call`** (et équivalents resources/prompts) : résolution `server-name`/nom → plugin fournisseur → vérification `check(principal, capability_ref)` + audit (PERM-007) → invocation via le **proxy du plugin** (CORE-006) avec timeout → réponse format MCP. Le gateway n'appelle jamais le plugin en direct.
7. **Mapping des erreurs** : implémenter le tableau arch. 13 §7 — `MethodNotFound` → `NOT_FOUND`, `InvalidParams` → `VALIDATION_FAILED`, timeout interne → `INTERNAL` (timeout Orbit masqué), plugin arrêté/paused → `INTERNAL` + message `CAPABILITY_UNAVAILABLE`, permission refusée → `INTERNAL` + `PERMISSION_DENIED` **journalisée, jamais silencieuse**. Ne jamais fuiter de stack trace ni de chemin système (API-ERR-002).
8. **Audit et logs** : journaliser chaque requête MCP ; auditer connexions, découvertes (granularité raisonnable), invocations autorisées **et refusées** (12 §7).
9. **Vivacité** : à l'arrêt/pause d'un plugin, les objets MCP correspondants disparaissent de la découverte et renvoient `CAPABILITY_UNAVAILABLE` (LC-006, CAP-005) ; à la révocation d'une grant, la prochaine invocation échoue.

## 6. Contraintes techniques

- ARCH-001/002/003/004/005 ; MCP-001, MCP-002, MCP-AUTH-001 ; CAP-001, CAP-005 ; PERM-001, PERM-003, PERM-007 ; GLOB-001, GLOB-003 ; API-ERR-001/002.
- **Interdiction de modifier `documentation/`** (architecture, ui, design-system) : toute correction nécessaire est proposée dans le compte rendu, jamais appliquée.
- Si une tâche nécessite de modifier un composant d'une phase précédente : expliquer pourquoi, identifier les conséquences, proposer la correction, et demander une validation humaine si une décision VALIDATED est remise en cause.
- Aucun commit ni push git automatique ; vérifier l'état du dépôt avant de commencer.
- Le SDK MCP officiel Python est la seule dépendance MCP autorisée ; pas de sur-ingénierie (pas de pool de serveurs, pas de cache de découverte persistant).
- Type partout, erreurs via la taxonomie de la phase 01, tests TDD.

## 7. Fichiers et composants concernés

- Nouveau : paquet Core du McpGateway (ex. `orbit/core/mcp_gateway/` : gateway, transport, mapping d'erreurs, registre des sessions clients).
- Modifié : bootstrap du Core (câblage), SDK plugin (le sous-contexte `ctx.mcp` côté exposition, si non déjà posé par 03-01).
- Tests : `tests/mcp/` (unitaires, intégration, contrat MCP).

## 8. Tests attendus

- **Unitaires** : mapping d'erreurs MCP ↔ codes Orbit (chaque ligne du tableau arch. 13 §7) ; filtrage de découverte pour deux principaux différents ; résolution de capacité ref.
- **Intégration (client MCP factice)** :
  - découverte filtrée : un client autorisé voit l'outil d'un plugin actif ; un client sans grant ne le voit PAS dans `tools/list` (refus par défaut) ;
  - invocation autorisée : `tools/call` sur un outil de plugin actif renvoie le résultat du handler ;
  - invocation refusée : `tools/call` sans grant → erreur `PERMISSION_DENIED`, entrée d'audit (accès refusé) vérifiée, jamais de refus silencieux ;
  - plugin arrêté : arrêter le plugin puis appeler l'outil → `CAPABILITY_UNAVAILABLE`, objet absent de la découverte suivante ;
  - révocation : révoquer la grant, la prochaine invocation échoue immédiatement (PERM-005, CAP-005) ;
  - invalid params : payload hors schéma → `VALIDATION_FAILED`, handler jamais appelé.
- **Cas d'échec à couvrir explicitement** : double enregistrement d'un même nom de tool par deux plugins (rejet) ; écart manifeste ↔ inscription (rétrogradation) ; plugin en Pause ; client sans jeton valide (si transport HTTP validé) ; timeout du handler → `INTERNAL`, pas de hang.

## 9. Critères d'acceptation

1. `orbit-mcp` est joignable via le transport décidé (stdio v1) et fonctionne avec un client MCP standard de test, sans port HTTP supplémentaire (GLOB-001 vérifié).
2. Un outil, une ressource et un prompt déclarés par un plugin actif apparaissent dans les listes du client autorisé.
3. Deux clients `mcp-client:*` avec des grants différentes obtiennent des listes d'objets différentes.
4. Toute invocation traverse `check()` du PermissionManager avec audit, y compris les refus (preuve : entrées d'audit lisibles).
5. Le mapping d'erreurs du tableau arch. 13 §7 est implémenté et testé ligne par ligne.
6. L'arrêt d'un plugin retire immédiatement sa surface MCP de la découverte.
7. Aucune documentation n'a été modifiée ; aucun commit automatique n'a été fait.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, composants concernés, tests exécutés et résultats (y compris échecs restants), critères d'acceptation validés avec preuve, risques, décisions nécessitant une intervention humaine (notamment tout écart OQ-05 ou toute modification imprévue d'une phase précédente).

- **VALIDATED** : critères 1–7 remplis, tests verts, surface MCP conforme à arch. 13 §3.
- **PARTIAL** : transport HTTP/SSE reporté ou re-branchement ToolRegistry différé, identifiés et acceptés.
- **BLOCKED** : décision OQ-05 absente du journal, ou registres de permissions indisponibles.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- Les autres fichiers de `prompts/` (README et autres prompts) et le contenu de `prompts/reports/decisions-journal.md` (lecture seule).
- Les composants des phases 01–05 hors câblage strictement nécessaire ; toute modification plus large = procédure de la section 6.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas créer un second modèle d'autorisation côté MCP (MCP-001) : toute décision passe par `AuthorizationRegistry`, sinon incohérence avec les phases 05–07.
- Le refus d'permission en MCP doit rester **visible** (journalisé, message explicite) : un refus silencieux (objet simplement absent de la réponse d'erreur) est un défaut d'audit.
- Deux transports au comportement différent : ne pas laisser l'auth stdio (loopback) fuiter vers le transport HTTP si celui-ci est implémenté.
- Les plugins en `Paused` exposaient leurs capacités avant cette phase : vérifier le comportement MCP de pause, pas seulement d'arrêt.
- Ne pas implémenter la consommation de serveurs externes (13 §4) : c'est le périmètre de 08-02.
