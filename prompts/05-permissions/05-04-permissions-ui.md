# PROMPT 05-04 — UI des permissions

| | |
|---|---|
| **Identifiant** | 05-04 |
| **Phase** | 05 — Système de permissions |
| **Ordre** | 32 / 51 |
| **Prérequis** | 05-03 VALIDATED · 04-06 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) dont le Core UI est l'interface native d'administration ; l'UI **n'est jamais une frontière de sécurité** (CUI-1701) : elle reflète les permissions vérifiées et appliquées par le Core (05-02/05-03), jamais l'inverse. Le principe ARCH-004 est rendu visible jusque dans l'interface (CUI-104 : disponibilité et autorisation toujours rendues séparément). La page `/permissions` est la page des **décisions humaines** : refus par défaut, délégation humaine, granularité croissante (PERM-001/002). Elle s'appuie sur la bibliothèque de composants (04-02), la navigation (04-03) et les pages Plugins (04-06) livrées en phase 04.

## 2. Objectif

Implémenter la page `/permissions` (liste des grants, détail en side panel, modale de grant, demandes en attente, historique d'audit), l'onglet **Permissions** du détail d'un plugin, et les badges de demandes en attente dans la sidebar — conformément à `documentation/ui/08-permissions.md`.

## 3. Prérequis à vérifier

1. Prompt **05-03 VALIDATED** : demandes d'accès, API d'administration (listage des demandes, grant/revoke), audit des décisions, `ctx.permissions` fonctionnels.
2. Prompt **04-06 VALIDATED** : page Plugins avec détail (`/plugins/{id}`), onglets et side panels ; le socle UI 04-01 à 04-04 (tokens, composants, navigation, API d'administration + temps réel) est VALIDATED.
3. Consulter `prompts/reports/decisions-journal.md` : état d'**UI-EVOL-03** (champ `ui.navigation[].permission`) et d'**UI-EVOL-04** (Shared Components : Consumer Access List, Ref Display) ; implémenter les branches prévues selon le tranchage (voir tâches 6 et 7).
4. Vérifier le mécanisme de temps réel de la phase 04 (UI-OQ-05, WebSocket `/api/core/events` ou variante tranchée) : les mises à jour de grants et compteurs doivent s'y brancher.

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/ui/08-permissions.md` — **intégralement** (wireframes, side panel de détail, modale de grant, onglets, états, responsive, règles CUI-801 à CUI-806).
2. `documentation/ui/17-security-and-permissions.md` — §1 (répartition des responsabilités), §2 (pages et actions non autorisées), §3 (sessions), §4 (confirmations sensibles) ; règles CUI-1701 à CUI-1704.
3. `documentation/ui/01-ux-principles.md` — CUI-104 (disponibilité ≠ autorisation), CUI-105, CUI-106 (liens croisés), CUI-107 (identifiants mono copiables), CUI-103.
4. `documentation/ui/03-navigation.md` — CUI-304 (badges de demandes en attente), CUI-317 (entrées non autorisées masquées), CUI-312 (route `/permissions`), CUI-306 (navigation secondaire/tabs).
5. `documentation/ui/05-plugins.md` — §3.1 (onglet Permissions du détail plugin), CUI-506.
6. `documentation/design-system/validation/checklist.md` — checklist V-01..V-37 (revue visuelle) ; `documentation/design-system/components/` pour Status, Badge, Table, Tabs, Side panel, Confirmations (CONFIRM-001/002).
7. Architecture de référence : `documentation/architecture/12-permissions-and-authorization.md` §1/§6 (états de grants), `documentation/architecture/11-capability-system.md` §1 (références affichées).

## 5. Tâches à réaliser

1. **Page `/permissions` — onglet Grants** : table des grants (consommateur, capacité avec version majeure, interface `kind`, état `active`/`suspended`/`revoked`, fournisseur, scope, accordée le/par qui) ; filtres état/interface/consommateur/fournisseur ; recherche (COMP-SEARCH-001) ; états `suspended` rendus `offline` avec explication, `revoked` rendus `cancelled` avec horodatage, **jamais supprimés de la liste** (CUI-801).
2. **Détail d'une grant (side panel)** : consommateur et fournisseur liés au détail plugin, capacité liée à `/capabilities` (CUI-106), état, raison, événements récents, bouton **Revoke** (danger, fin de zone) ; révocation = confirmation simple **nommant consommateur + capacité** avec mention explicite « Takes effect immediately — next invocation will be denied », effet immédiat vérifié (CUI-802, PERM-005).
3. **Modale de grant (niveau 4, un écran)** : sélection du consommateur (principaux connus + saisie libre), sélection de la capacité (registre des actives), scope optionnel, section **Conséquences** en langage domaine (CUI-803) ; info explicite « capacité non déclarée par le consommateur — accorder reste possible » (DEC-V11) ; cas `tool dangerous` : confirmation renforcée (CUI-604/CONFIRM-002).
4. **Onglet Demandes en attente** : liste des demandes (`pending`) issues de 05-03 ; décision Accorder / Refuser par la même modale (CUI-804 : deux journalisées, plugin notifié) ; compteur affiché dans l'onglet et reflété côté sidebar.
5. **Onglet Historique d'audit (lecture seule)** : entrées de l'AuditLog filtrées sur le domaine autorisation (Table virtualisée, DATA-001) : horodatage, principal, objet, décision, contexte (`invocation_id`), résultat ; aucun bouton d'édition ou de suppression (CUI-805, PERM-007).
6. **Onglet Permissions du détail plugin** (05 §3.1) : grants du plugin consommateur avec états, demandes en attente en tête, révocation (confirmation simple), accès à l'historique d'audit ; liens croisés vers `/permissions` (CUI-106).
7. **Badges sidebar (CUI-304)** : l'entrée « Permissions » affiche le nombre de demandes d'accès en attente, alimenté par le temps réel de la phase 04 ; aucun autre compteur.
8. **Entrées de navigation non autorisées (CUI-317)** : si **UI-EVOL-03 est VALIDATED dans `prompts/reports/decisions-journal.md`**, brancher le champ `ui.navigation[].permission` du manifeste : masquer les entrées non satisfaites de la sidebar et de la recherche, écran « Not authorized » sur URL directe (CUI-1702), le Core revalidant à chaque navigation ; sinon, implémenter le mécanisme de masquage derrière un feature flag inactif et le signaler dans le compte rendu.
9. **États de la page** : Loading (skeletons), Empty (« No permissions granted » + description du refus par défaut + bouton « Grant permission »), Error (Error State + Retry), Success (toast + mise à jour en ligne, jamais une modale de succès — STATE-004).

## 6. Contraintes techniques

- Règles structurantes : CUI-801..806, CUI-104, CUI-1701..1704, CUI-304, CUI-317, CUI-106/107 ; CONFIRM-001/002 ; écritures via l'API d'administration du Core uniquement (CUI-105, CUI-806).
- Toute écriture (grant/revoke/décision) est **appliquée et journalisée côté Core** ; l'UI n'implémente aucune logique d'autorisation (CUI-1701) et n'affiche jamais un `PERMISSION_DENIED` comme une erreur technique brute (CUI-1703).
- Respecter le design system : tokens sémantiques (TOKEN-*), 9 états canoniques (COLOR-STATE-*), checklist V-01..V-37 ; contenu de plugin en texte pur (CUI-1705).
- **Interdiction de modifier `documentation/`** (y compris `documentation/ui/`) ; toute divergence constatée est signalée dans le compte rendu.
- Si une tâche nécessite de modifier un composant d'une phase précédente (ex. sidebar de 04-03, détail plugin de 04-06) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander une validation si une décision VALIDATED est remise en cause.
- **Aucun commit ni push git automatiques.**
- Les branches conditionnelles (UI-EVOL-03/04) suivent strictement le tranchage enregistré dans `prompts/reports/decisions-journal.md` ; en cas d'absence de décision, appliquer la variante de repli documentée ci-dessus et le signaler.

## 7. Fichiers et composants concernés

- UI Host : nouvelle page `/permissions` (grants / demandes / historique), composants réutilisables (modale de grant, side panel de détail), onglet Permissions du détail plugin (04-06, étendu), badge sidebar (04-03, étendu).
- Core : consommation des endpoints d'administration de 05-03 ; aucun changement du moteur d'autorisation.
- Tests : tests E2E du parcours permissions ; mise à jour des tests de navigation de 04-03/04-06.

## 8. Tests attendus

Unitaires (composants) et E2E, au minimum :

1. **Liste** : affichage des trois états de grants (active/suspended/revoked) avec rendus CUI-801 ; filtres et recherche ; pagination.
2. **Révocation** : confirmation nommée affichée, mention d'effet immédiat présente, l'invocation suivante du plugin échoue réellement après confirmation (test E2E croisé UI/Core, pas seulement un test d'affichage).
3. **Décision de demande** : accord → grant créée + audit + plugin notifié ; refus → demande consultable en état refusé + audit + plugin notifié (les deux branches).
4. **Cas d'échec** : rejet du Core (`PERMISSION_DENIED` ou validation) → toast erreur + état explicite, jamais une erreur brute ; échec réseau pendant une décision → demande toujours `pending`, pas de double grant à la répétition (idempotence).
5. **Sidebar** : le badge de demandes en attente s'incrémente/décrémente sans rechargement de page.
6. **Lecture seule de l'audit** : aucun chemin d'UI ne modifie l'historique (CUI-805).
7. **A11y et design system** : passage de la checklist V-01..V-37 sur les nouvelles vues.

## 9. Critères d'acceptation

1. La page `/permissions` liste toutes les grants avec états et filtres conformes à `documentation/ui/08-permissions.md` §2.
2. Une révocation depuis l'UI est effective à la prochaine invocation, après confirmation nommante (CUI-802).
3. Une demande en attente peut être accordée ou refusée depuis l'UI ; les deux décisions sont journalisées et le plugin est notifié (CUI-804).
4. L'onglet Historique est en lecture seule et reflète l'AuditLog (CUI-805).
5. Le détail plugin expose l'onglet Permissions conforme à `documentation/ui/05-plugins.md` §3.1.
6. La sidebar affiche le nombre de demandes en attente (CUI-304) et masque les entrées non autorisées selon le tranchage UI-EVOL-03 (CUI-317).
7. Aucun contrôle d'UI ne produit un effet que le Core interdirait (CUI-1701) — vérifié par un test simulant une action non autorisée.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, composants concernés, tests exécutés et résultats (E2E compris), critères d'acceptation validés avec preuve (captures ou traces), résultats de la checklist V-01..V-37, risques identifiés, décisions nécessitant une intervention humaine (ex. branches UI-EVOL-03/04 appliquées ou différées).

- **VALIDATED** : les vues sont conformes à `documentation/ui/08-permissions.md`, la checklist design system passe, l'E2E révocation passe.
- **PARTIAL** : vues livrées avec restes identifiés (ex. variante UI-EVOL-03 différée) listés.
- **BLOCKED** : socle UI ou backend de 05-03 insuffisant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et les fichiers de prompts.
- Le moteur d'autorisation (05-02) et les registres (05-01) : l'UI les consomme, elle ne les modifie pas.
- Les pages natives existantes au-delà des extensions listées (sidebar, détail plugin).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas fusionner les indicateurs de disponibilité et d'autorisation : CUI-104 impose deux informations distinctes pour tout objet « exposé » — c'est la règle la plus souvent violée dans les implémentations de ce type de page.
- La révocation « effet immédiat » doit être prouvée côté Core (test E2E), pas seulement annoncée dans la modale : PERM-005 est une garantie Core, l'UI n'en est que le reflet.
- Ne pas supprimer les lignes de grants `suspended`/`revoked` « pour nettoyer » : CUI-801 l'interdit ; la purge n'existe pas dans ce prompt.
- Attention à la provenance des libellés : les descriptions de capacités viennent des plugins — texte pur, échappé, tronqué (CUI-1705, TYPO-007) ; jamais de rendu interprété.
- Le badge sidebar (CUI-304) compte uniquement les **demandes d'accès** en attente pour Permissions ; ne pas y ajouter d'autres compteurs.
- Si UI-EVOL-03 n'est pas tranchée, ne pas implémenter le champ `ui.navigation[].permission` « au cas où » : appliquer la variante de repli et le documenter.
