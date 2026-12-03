# PROMPT 04-07 — Intégration des vues de plugins dans l'UI Host

| | |
|---|---|
| **Identifiant** | 04-07 |
| **Phase** | 04 — Core UI |
| **Ordre** | 27 / 51 |
| **Prérequis** | 04-06 VALIDATED · **03-06 VALIDATED** (spécification du descriptif déclaratif des vues — décision de mécanisme `DEC-T10`, isolation Shadow DOM `DEC-J02`, journal `prompts/reports/decisions-journal.md` ; sans elle : BLOCKED) |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit permet à un plugin d'ajouter ses pages **sans aucune modification du Core UI** (ARCH-005) : le Core n'en connaît que les données de navigation (CUI-1502), fournit le conteneur, l'Error Boundary et les services (CUI-1508), et n'impose pas la conception métier des pages (CUI-1507). Le **mécanisme de rendu concret** est tranché (**DEC-T10**, journal `prompts/reports/decisions-journal.md`) : **descriptif déclaratif JSON servi via l'API, rendu par le Host avec les composants du design system, isolation CSS en Shadow DOM (DEC-J02)** — aucun HTML/CSS/JS arbitraire du plugin. La **spécification détaillée** du descriptif (`orbit.view/1`) est produite par le prompt **03-06** (`prompts/reports/view-descriptor-spec.md`) : ce prompt l'implémente, il ne la re-décide pas. L'isolation est bidirectionnelle (PLUGIN-ISO-001..008) : un plugin ne peut pas altérer l'hôte, et l'hôte ne peut pas casser un plugin.

## 2. Objectif

Implémenter le rendu des pages de plugins dans l'UI Host selon le mécanisme décidé : chargement/exécution du code de vue, injection de l'API `orbit.ui`, isolation, Error Boundary par plugin, entrées de navigation dynamiques dans la section PLUGINS, retrait en direct à la désactivation (CUI-504/CUI-1505), écrans de remplacement, mise à jour de l'index de recherche et liens croisés désactivés.

## 3. Prérequis à vérifier

- **04-06 VALIDATED** : pages de gestion des plugins opérationnelles.
- **Spécification de rendu disponible** : 03-06 VALIDATED — `prompts/reports/view-descriptor-spec.md` existe et spécifie le descriptif déclaratif (décisions DEC-T10 et DEC-J02 au journal). **Sans elle : BLOCKED.**
- Registre de vues du UiBridge (03-02) opérationnel avec ses événements de navigation ; fixture hello-world (03-03) enregistre une vue (`/plugins/hello-world/main`).

## 4. Documents à consulter

1. `documentation/ui/15-plugin-ui-integration.md` — **intégralement** (vue d'ensemble §1, contrat d'enregistrement §2, organisation §3, validation §4, activation/désactivation en direct §5, cohérence graphique §6, non-impositions §7).
2. `documentation/design-system/plugins/component-api.md` — **intégralement** (contrat `orbit.ui` : tokens, components, icons, notify, dialogs, navigation, status, theme ; PLUGIN-API-001..006).
3. `documentation/design-system/plugins/isolation.md` — **intégralement** (PLUGIN-ISO-001..008, test de non-fuite §2).
4. `documentation/design-system/plugins/integration.md` — PLUGIN-001..003, PLUGIN-ARCH-001/002, PLUGIN-NAV-001/002.
5. `prompts/reports/view-descriptor-spec.md` (03-06) — spécification du descriptif déclaratif ; `prompts/reports/decisions-journal.md` — DEC-T10, DEC-J02.
6. `documentation/ui/03-navigation.md` §1.1/§3 (entrées de plugins dans la sidebar, index de recherche) et `documentation/ui/16-design-system.md` §3 (contrat d'usage appliqué par le Core UI, CUI-1604).
7. `documentation/design-system/patterns/error-handling.md` (ERR-006 : Error Boundary par plugin, shell interactif).

## 5. Tâches à réaliser

1. **Mécanisme de rendu** : implémenter l'option retenue dans le journal (chargement/exécution du code de vue du plugin dans l'UI Host) — conteneur de vue sous la zone de contenu de LAYOUT-010, chargement à la navigation, gestion du cycle de vie de la vue (montage/démontage propre, pas de DOM orphelin à la désactivation).
2. **Injection de l'API `orbit.ui`** : exposer au code de vue le contrat de `component-api.md` — `tokens` (lecture des sémantiques résolues, PLUGIN-API-004), `components` (catalogue de 04-02), `icons`, `notify`, `dialogs`, `navigation` (navigate/onNavigate), `status`, `theme` (lecture seule) ; API **en lecture seule** (PLUGIN-API-002) : un plugin ne mute jamais un token, un thème, une densité ou un composant du Core ; toute confirmation passe par `dialogs.confirm` (PLUGIN-API-006) ; superpositions via l'API uniquement (PLUGIN-ISO-005, LAYOUT-Z-001).
3. **Isolation** (PLUGIN-ISO-001..008) : CSS du plugin scopé sous sa racine (`[data-plugin="<plugin-id>"]` ou Shadow DOM selon la décision du journal), aucune redéfinition `--orbit-*` (PLUGIN-ISO-002), priorité hôte > core > plugin (PLUGIN-ISO-003), ressources tierces encapsulées (PLUGIN-ISO-004), aucune mutation du DOM hors racine ni listener global (PLUGIN-ISO-006) ; implémenter le **test de non-fuite** de `isolation.md` §2 comme test automatisé.
4. **Error Boundary par plugin** (ERR-006, CUI-1508) : l'échec d'une vue est confiné à sa zone — « <plugin> is not responding » + actions Recharger / Voir les logs ; le shell et les vues natives restent interactifs ; l'échec n'affecte ni la navigation ni les autres plugins.
5. **Entrées de navigation dynamiques** : consommation des événements de navigation de 03-02 — ajout/retrait dans la sidebar (section PLUGINS, CUI-305), items directs pour 1–2 vues, sous-section dédiée à partir de 3 vues (PLUGIN-NAV-002, CUI-305), tri alphabétique (CUI-302) ; rejet en amont des vues hors namespace (déjà validé en 03-02 côté Core ; validation complémentaire côté UI au rendu — double contrôle CUI-313/CUI-1604).
6. **Retrait en direct** (CUI-504, CUI-1505) : à la réception de `plugin.<id>.state.changed` (WebSocket de 04-04) signalant Stop/désactivation/désinstallation — pages retirées immédiatement de la sidebar et de la recherche (CUI-308), routes non résolues ; si l'utilisateur est **dans** la page du plugin : jamais de disparition brutale ni de freeze — bandeau « This view belongs to a plugin that has been disabled » + actions [Aller au détail du plugin] [Retour Dashboard], contexte de navigation préservé pour le retour (UX-004).
7. **Écrans de remplacement** (15 §5) : navigation vers une route de plugin non résolue → écran de remplacement (plugin désactivé/désinstallé : explication + actions) conforme aux états EMPTY/ERR ; notifications historiques restent consultables (UI-DEC-V05) ; données persistantes non supprimées (LC-008) signalées.
8. **Index de recherche** (CUI-308, CUI-311) : les pages de plugins entrent/sortent du groupe « Vues » à l'activation/désactivation ; résultat de plugin désactivé : disabled + tooltip + action « Activer le plugin » si autorisé.
9. **Liens croisés désactivés** (CUI-1506, CUI-106) : les liens internes des pages Core vers une page de plugin inactif sont rendus **disabled + tooltip** (« Plugin disabled — activate it to open this page », CUI-311) — jamais un lien mort.
10. **Thème/densité** : le plugin suit les changements de thème/densité sans code spécifique (PLUGIN-API-004) ; vérifier par le test de non-fuite (étape 3).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est proposée à la validation humaine.
- **Le mécanisme et la spécification viennent de DEC-T10/DEC-J02 et de 03-06** : si l'implémentation révèle une impossibilité, ne pas changer seul — expliquer, identifier les conséquences, proposer la correction au commanditaire.
- Toute modification imprévue de 03-02, 04-01..04-06 : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques.
- Règles : CUI-1501..1508, CUI-002, CUI-305, CUI-308, CUI-311, CUI-313, CUI-504, CUI-1604, PLUGIN-001..003, PLUGIN-API-001..006, PLUGIN-NAV-001/002, PLUGIN-ISO-001..008, ERR-006/007, LAYOUT-010/011, LAYOUT-Z-001, LC-006/007/008, V-32..V-37.
- Le Core UI n'héberge, ne versionne et ne modifie jamais le rendu des pages de plugin (CUI-1508) : il fournit conteneur, boundary et services.
- Ne pas implémenter les extensions UI-EVOL-02/03 (recherche de plugin, permissions de vue) tant qu'elles ne sont pas validées dans le journal.

## 7. Fichiers et composants concernés

- Créés : mécanisme de rendu des vues (conteneur, chargement, API `orbit.ui` injectée), couche d'isolation (scoping), Error Boundary par plugin, écrans de remplacement, intégration sidebar/index de recherche aux événements de navigation, service de liens croisés.
- Modifiés : sidebar (04-03) pour la section PLUGINS dynamique ; client WebSocket de 04-04 (consommation des événements d'état) ; routes de 04-03 (résolution `/plugins/{plugin_id}/{...view}`).

## 8. Tests attendus

- **Rendu** : hello-world activé → sa vue se rend sous `/plugins/hello-world/main` dans le conteneur LAYOUT-010 ; l'API `orbit.ui` injectée fournit tokens/composants/services (vérifier au minimum tokens résolus au rendu et `dialogs.confirm`).
- **Isolation (test de non-fuite, isolation.md §2)** : vue native rendue identique avant/après le chargement du plugin ; changement de thème/densité suivi par le plugin sans code spécifique ; déchargement sans rémanence de style, listener ou DOM orphelin ; scan CSS — aucun sélecteur hors racine, aucune redéfinition `--orbit-*` (échec de l'un des quatre points = défaut bloquant).
- **Error Boundary** : vue de plugin qui lève au montage → zone d'erreur confinée avec actions, shell et autres vues interactifs (cas d'échec : erreur qui débord sur le shell) ; erreur récurrente non bouclante.
- **Retrait en direct** : désactivation du plugin pendant que l'utilisateur est dans sa page → bandeau + actions, pas de disparition brute ni de freeze (CUI-1505) ; retour au détail plugin fonctionnel ; sidebar et index mis à jour immédiatement (CUI-504/308) ; route demandée ensuite → écran de remplacement (15 §5).
- **Navigation dynamique** : 1 vue = item direct ; fixture multi-vues (≥ 3) = sous-section dédiée (PLUGIN-NAV-002) ; vue sur racine native → jamais résolue (double validation Core + UI — cas d'échec).
- **Liens croisés** : lien vers page de plugin inactif → disabled + tooltip (CUI-1506 — cas d'échec : lien mort sans explication).
- **A11y** : l'erreur confinée est annoncée (aria-live), le bandeau de désactivation est annoncié, focus géré à la redirection proposée.

## 9. Critères d'acceptation

1. Le mécanisme de rendu implémenté est celui du journal, et le hello-world s'affiche dans l'UI Host sans modification du Core UI.
2. L'API `orbit.ui` injectée est conforme à `component-api.md`, lecture seule, versionnée (PLUGIN-API-001..004).
3. L'isolation est vérifiée par le test de non-fuite automatisé (PLUGIN-ISO-001..006, V-34).
4. L'échec d'une vue est confiné à sa zone avec Error Boundary et actions (ERR-006, CUI-1508).
5. Les entrées de navigation apparaissent/disparaissent en direct (CUI-504), avec le seuil PLUGIN-NAV-002 respecté.
6. La désactivation pendant la consultation produit bandeau + redirection proposée, jamais de disparition brutale (CUI-1505, UX-004).
7. Les routes de plugin non résolues affichent les écrans de remplacement ; l'index de recherche suit (CUI-308) ; les liens croisés inactifs sont disabled + tooltip (CUI-1506).
8. Checklist V-32..V-37 côté hôte verte ; aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, référence précise de la décision de rendu appliquée, fichiers créés/modifiés, tests et résultats (y compris le test de non-fuite et le retrait en direct), critères validés avec preuve (captures), résultat de la checklist, risques, décisions à arbitrer.

- **VALIDATED** : rendu conforme au mécanisme retenu, isolation et retrait en direct démontrés par tests.
- **PARTIAL** : par exemple écrans de remplacement partiels — restes listés.
- **BLOCKED** : 03-06 non VALIDATED, ou prérequis manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement) ; `prompts/` (hors rapports produits) ; les décisions VALIDATED — en particulier DEC-T10 (mécanisme de rendu) et DEC-J02 (Shadow DOM).
- Le UiBridge et le SDK (phases 03) hors corrections justifiées du contrat d'événement ; les registres de permissions (phase 05).
- Le mécanisme d'enregistrement des vues (03-02) : ici on consomme, on ne le refonde pas.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le retrait en direct (CUI-1505) est l'exigence la plus visible de la vertical slice : scénario « je regarde la page, quelqu'un désactive le plugin » doit être testé en conditions réelles (WebSocket), pas simulé.
- L'isolation CSS est le piège classique : un sélecteur « pratique » qui dépasse la racine du plugin passe inaperçu jusqu'à ce qu'un second plugin arrive ; le test de non-fuite doit faire partie de la suite régulière, pas d'un audit ponctuel.
- Ne pas laisser l'Error Boundary masquer un problème de contrat (ex. vue enregistrée jamais rendue n'est pas une « erreur de vue » mais un défaut d'intégration à signaler).
- La double validation des racines réservées (Core en 03-02 + UI ici) doit rester cohérente : en cas de divergence des deux validations, le refus Core fait foi — le signaler si constaté.
- Ne pas pré-implémenter les extensions du contrat `orbit.ui` (demandes d'action, enregistrement de recherche — UI-EVOL-02) sans décision validée : le contrat livré ici doit rester celui de `component-api.md`.
