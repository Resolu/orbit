# PROMPT 08-03 — UI MCP : page /mcp

| | |
|---|---|
| **Identifiant** | 08-03 |
| **Phase** | 08 — MCP Gateway |
| **Ordre** | 41 / 51 |
| **Prérequis** | 08-02 VALIDATED · 04-06 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; la phase 08 a validé les deux rôles du McpGateway : **exposition** (Orbit est le serveur MCP `orbit-mcp`, 08-01) et **consommation** de serveurs MCP externes par les plugins (08-02). L'UI native du Core est construite sur le design system (framework frontend décidé en 00-02, tokens sémantiques, composants du catalogue) et ne doit pas créer de composants hors catalogue (COMP-USE-001, V-05). La page `/mcp` rend compréhensible les échanges sans détail technique inutile : qui expose quoi, qui consomme quoi, dans quel état — avec une séparation visuelle stricte des deux rôles (CUI-1001).

## 2. Objectif

Implémenter la page `/mcp` du Core UI : onglets Exposition / Serveurs externes / Clients / Erreurs, side panels de détail, états de connexion, secrets jamais affichés, actions confirmées et auditées, conformément à `documentation/ui/10-mcp.md` et à la checklist `V-01..V-37`.

## 3. Prérequis à vérifier

- 08-02 VALIDATED : le McpGateway expose une API d'administration complète (surfaces exposées, sessions externes et états, clients `mcp-client:*`, erreurs agrégées) et publie les changements d'état sur l'EventBus / le canal temps réel `/api/core/events` (04-04).
- 04-06 VALIDATED : pages Plugins en place (liens fournisseurs/consommateurs, CUI-106) ; socle UI 04-01 à 04-04 VALIDATED (tokens, composants, navigation, WebSocket).
- 00-03 VALIDATED. Si l'API d'administration nécessaire manque (08-02 PARTIAL sur un point), le traiter comme BLOCKED sur la partie concernée, pas comme une raison d'inventer des endpoints.

## 4. Documents à consulter

- `documentation/ui/10-mcp.md` — **intégralement** (wireframe, side panels, onglets Clients et Erreurs, états, permissions, registre CUI-1001 à 1006).
- `documentation/architecture/13-mcp-gateway.md` — §1–3 (exposition), §4 (consommation), §6 (clients MCP), §7 (mapping d'erreurs affiché dans l'onglet Erreurs).
- `documentation/design-system/components/monitoring.md` — Connection Status (CONN-001..003), Event Stream, Status Indicator.
- `documentation/design-system/components/data-display.md` et `tables.md` — tables, badges, colonnes primary/secondary.
- `documentation/design-system/validation/checklist.md` — V-01 à V-37.
- `documentation/ui/03-navigation.md` — entrée de navigation « MCP » dans la sidebar, liens croisés CUI-106.

## 5. Tâches à réaliser

1. **Structure de la page** : route `/mcp`, header de vue avec état global `orbit-mcp` (Connection Status), recherche et filtres ; quatre onglets — **Exposition**, **Serveurs externes**, **Clients**, **Erreurs** — avec compteurs dans les libellés.
2. **Onglet Exposition** : table des interfaces MCP exposées par les plugins actifs (interface, fournisseur avec lien vers le détail plugin, compteurs tools/resources/prompts, état) ; side panel de détail d'une interface : outils/ressources/prompts déclarés (nom + description, schémas en replié, CODE-001), clients autorisés (grants `mcp-client:*` / `plugin:*`, lien vers `/permissions`), derniers appels (audit) ; rappel affiché : « La surface visible dépend du client : deux clients voient des listes différentes (refus par défaut, MCP-AUTH-001) ».
3. **Onglet Serveurs externes** : table par session de plugin (serveur, consommateur, transport, état, outils, erreurs 24 h) ; side panel de détail (11 §4 de la spec UI) : consommateur, transport/commande déclarée, état + uptime, permission de consommation, avertissement code tiers (MCP-CONS-004, SEC-006), outils/ressources/prompts dépliables, dernières erreurs (format ERR-002/003 + lien logs), actions **[Reconnect]** et **[Stop session]**.
4. **États de connexion et secrets** : Connection Status `connected` / `disconnected` / `reconnecting` + compteur de tentatives (CONN-001..003) ; à la déconnexion les données restent visibles et marquées stale, jamais effacées (CUI-1002, CONN-002) ; les secrets d'environnement ne sont **jamais** affichés — seule leur présence et leur date de mise à jour sont visibles (CUI-1003, SEC-004).
5. **Onglet Clients** : principaux `mcp-client:<nom>` — transport (stdio local / HTTP distant), jeton **masqué et révocable** (OQ-05), grants avec lien vers la page permissions, dernier usage ; rappel du refus par défaut par outil.
6. **Onglet Erreurs** : erreurs MCP agrégées avec le mapping arch. 13 §7 affiché (`MethodNotFound` → NOT_FOUND, `InvalidParams` → VALIDATION_FAILED, plugin arrêté → CAPABILITY_UNAVAILABLE, permission refusée → PERMISSION_DENIED, jamais silencieuse) ; chaque ligne : lien vers plugin, connexion et logs.
7. **Actions et confirmations** : « Stop session » confirmé par Confirmation Dialog (CONFIRM-001) précisant que l'arrêt coupe la session du plugin consommateur (MCP-CONS-002) ; reconnexion et révocation confirmées et auditées (CUI-1006) ; aucune écriture sans confirmation.
8. **Temps réel et états** : mises à jour via `/api/core/events` (nouvelles erreurs, changements d'état de session) ; états loading (skeletons), empty (« No MCP interface exposed and no external server consumed » + description des deux rôles + lien Plugins), partial (tooltip « n of m sessions responded », EMPTY-007), error (Error State + Retry, header en `failed`, CONN-001).
9. **Navigation et responsive** : entrée « MCP » dans la section Core de la sidebar (04-03) ; compact : tabs conservés, tables à colonnes primary, détail en overlay (NAV-001).
10. **Validation checklist** : passer la checklist `V-01..V-37` sur la page, corriger, et joindre le résultat au compte rendu.

## 6. Contraintes techniques

- CUI-1001 (séparation exposition/consommation), CUI-1002 (Connection Status + stale), CUI-1003 (secrets jamais affichés), CUI-1004 (arrêt confirmé), CUI-1005 (résumé de flux en `type.mono.sm`, pas de payload), CUI-1006 (écritures confirmées et auditées) ; CONN-001..003 ; CONFIRM-001/003 ; CUI-106 (liens croisés) ; COMP-USE-001 (V-05) ; COLOR-STATE-001/003 (états canoniques, aucune couleur locale) ; LAYOUT-BP-001 (V-21).
- **Interdiction de modifier `documentation/`** (architecture, ui, design-system) : toute correction ou évolution de règle est proposée dans le compte rendu, jamais appliquée.
- Modification imprévue d'un composant d'une phase précédente (UI Host, composants, API d'administration) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Aucun commit ni push git automatiques ; vérifier l'état du dépôt avant de commencer.
- La page ne reproduit pas les payloads des échanges MCP : les détails vont aux logs (CUI-1005).

## 7. Fichiers et composants concernés

- Nouveau : page `/mcp` dans l'UI Host (vues des quatre onglets, deux side panels de détail), composants de table/ligne si manquants au catalogue (justifiés en compte rendu, COMP-USE-001).
- Modifié : navigation de la sidebar (nouvelle entrée Core), client de l'API d'administration MCP.
- Tests : tests unitaires des vues, tests E2E de la page, tests de rendu des états.

## 8. Tests attendus

- **E2E** : navigation vers `/mcp` depuis la sidebar ; deux serveurs externes en états distincts rendus avec Connection Status corrects ; « Stop session » → confirmation → état `disconnected` et données restées visibles avec bandeau stale (jamais vidées) ; révocation d'un jeton client → le client disparaît/est marqué révoqué.
- **États** : page vide (aucune interface, aucun serveur) ; erreur d'API (Error State + Retry, header `failed`) ; partiel (« n of m sessions responded ») ; déconnexion du WebSocket → données figées marquées stale, jamais vidées (CUI-1104 par analogie, CONN-002).
- **Cas d'échec à couvrir explicitement** : tentative d'affichage d'un secret (le champ n'expose jamais la valeur, ni en clair ni en clair inversé via « copier ») ; clic sans confirmation sur « Stop session » (impossible) ; fournisseur désactivé (lien vers plugin en écran de remplacement 15) ; aucun refus d'erreur masqué dans l'onglet Erreurs (chaque ligne montre le mapping).
- **Accessibilité** : navigation clavier des tables et side panels (V-27), aria-live sur changements d'état (V-29), contrastes (V-26).

## 9. Critères d'acceptation

1. `/mcp` présente les quatre onglets et sépare visuellement exposition et consommation (CUI-1001 vérifiable sur capture).
2. Les états de session externes suivent CONN-001..003 et les données stale ne sont jamais effacées (CUI-1002).
3. Aucun secret n'est affichable depuis la page (CUI-1003) : test E2E négatif inclus.
4. « Stop session » et « Reconnect » sont confirmés, auditées, et l'effet est visible dans la page (CUI-1004, CUI-1006).
5. L'onglet Erreurs montre le mapping arch. 13 §7 pour chaque type d'erreur, avec liens plugin/connexion/logs.
6. La checklist V-01..V-37 est passée avec résultat joint ; aucun MUST échoué.
7. Aucune documentation modifiée ; aucun commit automatique.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés, composants concernés, tests exécutés et résultats, critères validés avec preuves (captures d'écran des quatre onglets, résultats de checklist), risques, décisions nécessitant une intervention humaine (ex. CUI-1006 PROPOSED appliquée telle quelle ou ajustée).

- **VALIDATED** : critères 1–7 remplis, revue visuelle conforme à `documentation/ui/10-mcp.md`.
- **PARTIAL** : un onglet ou une action différée, identifié et accepté.
- **BLOCKED** : API d'administration MCP incomplète (08-02), ou socle UI manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- Les autres fichiers de `prompts/` ; les pages des phases 04–07 hors navigation et liens croisés.
- Le comportement du McpGateway (08-01/08-02) : l'UI consomme l'API d'administration, elle ne la redéfinit pas.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas fusionner les deux tables exposition/consommation « pour simplifier » : c'est l'exigence CUI-1001.
- Le jeton client doit être masqué ET révocable ; l'afficher même partiellement (préfixe long) est un défaut si cela permet la réutilisation (OQ-05).
- La confirmation de « Stop session » doit expliquer la conséquence sur le plugin consommateur (MCP-CONS-002), pas seulement arrêter un « processus ».
- Les erreurs d'audit (refus) doivent être visibles dans l'onglet Erreurs : un refus invisible serait un refus silencieux.
- Ne pas implémenter ici les réglages de notifications liés à MCP : hors périmètre de la spec UI 10.
