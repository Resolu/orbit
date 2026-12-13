# PROMPT 06-03 — UI des outils

| | |
|---|---|
| **Identifiant** | 06-03 |
| **Phase** | 06 — Système d'outils |
| **Ordre** | 35 / 51 |
| **Prérequis** | 06-01 VALIDATED · 04-06 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) dont le Core UI reflète les mécanismes du Core sans jamais les remplacer (CUI-1701 : l'interface n'est jamais une frontière de sécurité). Le principe ARCH-004 est rendu visible dans la page Outils : un outil peut être **disponible** sans être **autorisé** pour un consommateur donné (CUI-104, CUI-603). La page `/tools` présente le catalogue centralisé — outils natifs (fournisseur virtuel `core`, DEC-P12) et outils de plugins — et permet de gérer les accès par plugin, chaque écriture étant appliquée et journalisée côté Core (PERM-002/007). Elle s'appuie sur le socle UI (04-01..04-04) et les pages Plugins (04-06).

## 2. Objectif

Implémenter la page `/tools` : catalogue avec état de risque et état `withdrawn`, détail d'outil avec section « Accès par consommateur », confirmation renforcée pour les outils `dangerous`, onglet « Accès par plugin » (outils activés et recommandés), historique d'audit lié — conformément à `documentation/ui/06-tools.md`.

## 3. Prérequis à vérifier

1. Prompt **06-01 VALIDATED** : ToolRegistry, ToolManager, activation par (consommateur, outil), découverte avec statut d'autorisation, recommandations `recommends.tools` exposées, audit des invocations.
2. Prompt **04-06 VALIDATED** : pages Plugins avec détail et onglets (lien croisé vers les outils du plugin, CUI-106) ; socle UI 04-01..04-04 VALIDATED (tokens, composants, navigation, temps réel).
3. Consulter `prompts/reports/decisions-journal.md` : état d'**UI-EVOL-04** (Shared Components : Consumer Access List, Ref Display) ; si VALIDATED et livrée, utiliser le composant partagé, sinon l'implémenter localement comme composition standard (voir tâche 3).
4. Vérifier l'état d'OQ-09 dans le journal : la présence des outils natifs (06-02) conditionne le contenu du catalogue.

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/ui/06-tools.md` — **intégralement** (wireframes catalogue et détail, onglet Accès par plugin, états, responsive, règles CUI-601 à CUI-605).
2. `documentation/ui/01-ux-principles.md` — CUI-104, CUI-106 (liens croisés), CUI-107 (identifiants mono copiables), §3.1 (confirmations).
3. `documentation/ui/03-navigation.md` — CUI-312 (route `/tools`, `/tools/{provider}/{name}`), CUI-306 (tabs/nav secondaire).
4. `documentation/ui/17-security-and-permissions.md` — §1 (responsabilités), §4 (confirmations sensibles, CONFIRM-002).
5. `documentation/ui/08-permissions.md` — §4 (modale de grant avec conséquences, CUI-803) : la confirmation d'accès à un outil réutilise cette sémantique.
6. `documentation/design-system/validation/checklist.md` (V-01..V-37) ; `documentation/design-system/components/` (Badge, Status, Table, Tabs, Side panel, Confirmations) ; `documentation/design-system/patterns/` si Consumer Access List y est décrit.
7. Architecture de référence : `documentation/architecture/14-tool-system.md` §2/§4/§5 (états, cycle de vie, activation), `documentation/architecture/12-permissions-and-authorization.md` §6 (révocation immédiate).

## 5. Tâches à réaliser

1. **Page `/tools` — onglet Catalogue** : table des outils (nom mono copiable, fournisseur avec badge `core` distinct, version, risque, état) ; filtres fournisseur/risque/état ; recherche (COMP-SEARCH-001) ; **CUI-601** : risque rendu par Badge (`safe`/`effectful`/`dangerous`) + tooltip descriptif, icône `triangle-alert` pour `dangerous` (jamais la couleur seule) ; **CUI-602** : un outil retiré (fournisseur arrêté/désinstallé) reste listé en état `withdrawn` (STATUS : `offline`, tooltip « Provider stopped ») et disparaît du catalogue actif après traitement — jamais un fantôme actif.
2. **Détail d'un outil** (side panel ou page `/tools/{provider}/{name}`) : état, risque, `audited`, timeout, version, description, schéma d'entrée en Code Block replié (CUI-904/CAP-002 : seuls les contrats déclarés sont affichés) ; lien vers le fournisseur (détail plugin ou mention `core`) ; **section « Accès par consommateur » (CUI-603)** : consommateurs ayant demandé ou utilisé l'outil + consommateurs actifs connus, état granted/denied explicite, dernières invocations, lien vers l'historique d'audit de 08 §5 ; accorder = confirmation avec conséquences (CUI-803) ; révoquer = confirmation simple, effet immédiat annoncé et réel (PERM-005).
3. **Shared Components (UI-EVOL-04)** : si VALIDATED dans `prompts/reports/decisions-journal.md` et livrée, utiliser **Consumer Access List** et **Ref Display** du catalogue partagé ; sinon implémenter les mêmes compositions localement en suivant `documentation/design-system/components/` et le signaler dans le compte rendu.
4. **Confirmation renforcée `dangerous` (CUI-604)** : aucun accord d'un outil `dangerous` sans confirmation renforcée (CONFIRM-002) et rappel explicite « Tool is marked dangerous — invocations are always audited ».
5. **Onglet « Accès par plugin »** : vue inversée par plugin consommateur — outils activés, outils recommandés non activés (`recommends.tools` du manifeste) ; action d'activation = grant en un écran (CUI-506/06-01) ; action de retrait d'accès ; lien croisé vers le détail du plugin (CUI-106).
6. **Historique d'audit lié** : depuis le détail d'outil et l'accès par consommateur, liens vers les entrées d'audit (lecture seule, CUI-805) ; aucune donnée d'audit recopiée localement.
7. **États de la page** : Loading (skeletons), Empty (« No tools available » + renvoi à la configuration du Core si outils natifs absents), Partial (tooltip « n of m tools resolved », EMPTY-007), Error (Error State + Retry) ; état du gateway/tooling rendu dans le header le cas échéant (CONN-001).

## 6. Contraintes techniques

- Règles structurantes : CUI-601..605, CUI-104, CUI-106/107, CUI-1701/1703, CUI-803 (sémantique des confirmations de grant), CONFIRM-001/002.
- Toute écriture (grant/revoke/activation) passe par l'API d'administration du Core et est journalisée côté Core (CUI-105, PERM-002/007) ; l'UI ne modifie jamais localement un état d'autorisation.
- Respecter le design system : tokens sémantiques, 9 états canoniques (COLOR-STATE-*), triade feedback pour les risques ; descriptions d'outils = texte pur de plugin, échappé/tronqué (CUI-1705, TYPO-007).
- **Interdiction de modifier `documentation/`** ; toute divergence constatée est signalée dans le compte rendu.
- Si une tâche nécessite de modifier un composant d'une phase précédente (ex. sidebar 04-03, détail plugin 04-06, temps réel 04-04) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander une validation si une décision VALIDATED est remise en cause.
- **Aucun commit ni push git automatiques.**
- Les branches conditionnelles (UI-EVOL-04) suivent le tranchage de `prompts/reports/decisions-journal.md` ; à défaut de décision, appliquer la variante de repli et le signaler.

## 7. Fichiers et composants concernés

- UI Host : page `/tools` (catalogue, accès par plugin), composants (detail panel d'outil, confirmation renforcée, badge de risque), routes `/tools/{provider}/{name}`.
- Core : consommation des endpoints ToolManager d'administration ; aucun changement du ToolManager lui-même.
- Tests : tests E2E du parcours outils ; mise à jour des tests de navigation 04-03/04-06 (nouvelle entrée « Outils » déjà présente).

## 8. Tests attendus

Unitaires (composants) et E2E, au minimum :

1. **Catalogue** : rendu du risque par Badge + tooltip pour les trois niveaux ; icône `triangle-alert` sur `dangerous` ; badge `core` distinct pour les outils natifs.
2. **État `withdrawn`** : Stop du fournisseur → l'outil passe en `withdrawn` (tooltip « Provider stopped »), puis disparaît du catalogue actif après traitement ; jamais rendu actif.
3. **Accès par consommateur** : granted/denied explicites par consommateur (CUI-104) ; accorder un outil `safe` passe par la confirmation avec conséquences ; accorder un outil `dangerous` **exige** la confirmation renforcée (test : la confirmation simple est refusée/absente).
4. **Révocation avec effet réel** : confirmation simple → révocation → la prochaine invocation du plugin échoue (test E2E croisé UI/Core, PERM-005).
5. **Accès par plugin** : les outils recommandés non activés apparaissent pour un plugin avec `recommends.tools` ; l'activation crée une grant explicite ; le retrait la révoque.
6. **Cas d'échec** : rejet Core (`PERMISSION_DENIED`, validation) → toast erreur + état explicite (CUI-1703) ; échec réseau pendant une décision → pas de double grant à la répétition.
7. **Liens croisés et a11y** : liens détail plugin ↔ outil ↔ audit fonctionnels (CUI-106) ; checklist V-01..V-37 passée.

## 9. Critères d'acceptation

1. La page `/tools` affiche le catalogue complet avec risque (CUI-601), états (CUI-602) et filtres conformes à `documentation/ui/06-tools.md` §2.
2. Le détail d'un outil expose le schéma déclaré, l'accès par consommateur (CUI-603) et les liens d'audit.
3. Aucun outil `dangerous` ne peut être accordé sans confirmation renforcée (CUI-604).
4. L'onglet « Accès par plugin » permet d'activer les outils recommandés et de retirer des accès, chaque action créant/révoquant une grant réelle.
5. Une révocation depuis l'UI est effective à la prochaine invocation du consommateur.
6. Aucun contenu de plugin n'est rendu interprété ; aucune écriture d'autorisation n'est appliquée côté UI.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, composants concernés, tests exécutés et résultats (E2E compris), critères d'acceptation validés avec preuve (captures ou traces), résultats de la checklist V-01..V-37, risques identifiés, décisions nécessitant une intervention humaine (ex. Shared Components UI-EVOL-04 appliquées ou compositions locales).

- **VALIDATED** : vues conformes à `documentation/ui/06-tools.md`, confirmation `dangerous` vérifiée, E2E révocation effectif.
- **PARTIAL** : restes identifiés (ex. vue inversée partielle) listés.
- **BLOCKED** : ToolManager (06-01) ou socle UI insuffisant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et les fichiers de prompts.
- ToolRegistry/ToolManager (06-01), outils natifs (06-02), PermissionManager (05-02) : consommation uniquement.
- Les pages natives existantes au-delà des extensions listées (navigation, détail plugin).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas confondre disponibilité et autorisation dans les états affichés : `available` (fournisseur actif) et `granted` (accès consommateur) sont deux axes (CUI-104) ; un outil disponible peut être denied pour un consommateur, et inversement un outil withdrawn reste visible avec sa grant sans effet.
- La confirmation renforcée `dangerous` doit être **invérifiable côté UI** : même si l'UI est contournée, le Core refuse toute grant `dangerous` non issue d'une confirmation tracée — vérifier ce refus serveur dans les tests (CUI-1701).
- Les descriptions et noms d'outils viennent des plugins : texte pur, échappé, tronqué ; ne jamais rendre un nom d'outil comme du HTML (CUI-1705).
- L'onglet « Accès par plugin » ne duplique pas la page `/permissions` : il offre la vue inversée des outils ; les grants restent portées et journalisées par l'AuthorizationRegistry.
- Ne pas oublier le cas « outil de plugin consommé par un client MCP » (affiché dans l'accès par consommateur) : les principaux `mcp-client:*` apparaissent dès qu'ils existent, sans traitement spécial côté UI.
