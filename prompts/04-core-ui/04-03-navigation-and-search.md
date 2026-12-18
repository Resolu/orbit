# PROMPT 04-03 — Navigation et recherche globale

| | |
|---|---|
| **Identifiant** | 04-03 |
| **Phase** | 04 — Core UI |
| **Ordre** | 23 / 51 |
| **Prérequis** | 04-02 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) dont le Core UI est organisé autour d'une navigation primaire à sections fixes (les plugins n'influencent jamais leur ordre — CUI-302) et d'une command palette unique (SEARCH-001). Les pages des plugins sont intégrées par le registre du UiBridge (03-02) : à ce stade, la section **PLUGINS** est alimentée par les événements de navigation publiés en 03-02 — le rendu des pages de plugins reste en 04-07. La recherche ne contourne jamais les permissions (CUI-309) ; en l'absence du système de permissions (phase 05), l'écran « Not authorized » est livré en placeholder. Les chaînes sont externalisées en anglais (I18N-001).

## 2. Objectif

Implémenter la navigation primaire (sidebar avec 5 sections Core fixes + section PLUGINS dynamique), le routage interne (conventions CUI-312, racines réservées CUI-313, deep-linking, Not found, breadcrumbs), la command palette `Cmd/Ctrl+K` (SEARCH-001..004, 4 groupes CUI-307, index reconstruit CUI-308), les raccourcis clavier (KEYB-001..004, aide « ? ») et l'écran « Not authorized ».

## 3. Prérequis à vérifier

- **04-02 VALIDATED** : catalogue de composants (Sidebar, Tabs, Breadcrumbs, Menu, command palette…).
- Le contrat d'événement de navigation publié par le UiBridge (03-02) est connu et stable ; sinon : **BLOCKED**.
- Les routes natives listées en CUI-312 peuvent pointer vers des pages encore inexistantes (Dashboard en 04-05, Plugins en 04-06) : les routes sont définies ici avec des vues placeholder conformes (état empty standard), à remplacer par les prompts suivants.

## 4. Documents à consulter

1. `documentation/ui/03-navigation.md` — **intégralement** (structure §1, nav secondaire §2, recherche §3, routage §4, breadcrumbs §5, entrées et permissions §6, registre CUI-301..318).
2. `documentation/design-system/components/navigation.md` — Sidebar (SIDEBAR-001..006), Navigation secondaire (NAV-001..003), Breadcrumbs (CRUMB-001..003), Tabs (TAB-001..004), Menu (MENU-001..006), COMP-NAV-001..003.
3. `documentation/design-system/patterns/keyboard-and-search.md` — liste canonique KEYB-001..004, spécification SEARCH-001..004.
4. `documentation/design-system/plugins/integration.md` §3 et `documentation/ui/15-plugin-ui-integration.md` §3 (organisation des entrées de plugins : section PLUGINS, seuil PLUGIN-NAV-002).
5. `documentation/ui/18-responsive-and-accessibility.md` §4 (navigation clavier, CUI-1804..1806).
6. `documentation/design-system/patterns/layouts.md` (LAYOUT-014/015 : persistance des préférences, régime compact) et `documentation/ui/17-security-and-permissions.md` §2 (écran « Not authorized », CUI-317).

## 5. Tâches à réaliser

1. **Sidebar** (composants de 04-02, conformes SIDEBAR-001..006) :
   - les **5 sections Core fixes** de CUI-301 (Vue générale, Écosystème, Accès & Interopérabilité, Système, Paramètres en bas — SIDEBAR-003), dans l'ordre fixe, toujours présentes même sans plugin (CUI-001) ;
   - groupes **collapsibles mémorisés** (CUI-303, LAYOUT-014) ;
   - **section PLUGINS dynamique** (CUI-305) : en-tête `type.label`/`color.text.muted`, alimentée par le registre de vues du UiBridge (événements de 03-02), absente si aucun plugin à vues ; items directs pour 1–2 vues, sous-section par plugin à ≥ 3 vues (PLUGIN-NAV-002, CUI-305) ; plugins triés alphabétiquement par nom affiché (CUI-302) ; même style d'item que le Core (VIS-ID-004) ;
   - **badges de compteur** (CUI-304, SIDEBAR-004) : structure en place (demandes en attente — alimentée réellement en phases 05/09) ;
   - état replié 56 px avec tooltips (SIDEBAR-005), bascule `Cmd/Ctrl+B` ;
   - logo + version du Core en en-tête de sidebar.
2. **Routage interne** (CUI-312) : table de routes natives (`/dashboard`, `/plugins`, `/plugins/{id}`, `/tools`, `/capabilities`, `/permissions`, `/api`, `/mcp`, `/monitoring`, `/logs`, `/notifications`, `/settings`) + namespace plugins `/plugins/{plugin_id}/{...view}` ; **racines natives réservées** (CUI-313) : une vue de plugin sur une racine native ne peut jamais résoudre (double validation avec le Core de 03-02) ; **deep-linking** (CUI-314) : toute page atteignable par URL directe, contexte (filtres, onglet, scroll) persisté/restauré (LAYOUT-014) ; **route inconnue → page « Not found »** native (CUI-315, état empty standard avec lien Dashboard, jamais un écran vide).
3. **Breadcrumbs** (CUI-316, CRUMB-001..003) : fil d'Ariane dans le header pour les vues imbriquées ; pour les pages de plugins, le nom du plugin comme niveau intermédiaire (lien vers le détail) ; niveau courant non cliquable, `aria-current`.
4. **Command palette** (SEARCH-001..004) : `Cmd/Ctrl+K` + bouton du header, niveau 4 (640 px, overlay, `z.overlay`), recherche fuzzy, **5 groupes de CUI-307** (Vues — pages natives + pages de plugins enregistrées ; Actions — commandes globales ; Objets — plugins installés avec état en sous-ligne ; Écosystème — outils, capacités, notifications non lues, objets des plugins, UI-DEC-V11 ; Paramètres), 5 résultats par groupe, intégralement opérable au clavier (SEARCH-003), navigation directe avec mise en évidence de la cible (SEARCH-004 : scroll + flash 1,5 s + sélection, ajustement de filtre si besoin) ; **index reconstruit à chaque changement d'écosystème** (CUI-308) : activation/désactivation d'un plugin → ses pages entrent/sortent de l'index, au travers des événements de 03-02 ; résultat de plugin désactivé : disabled + tooltip + action « Activer le plugin » (CUI-311).
5. **Raccourcis clavier** (KEYB-001..004) : liste canonique (`Cmd/Ctrl+K`, `Cmd/Ctrl+P`, `?`, `Escape` en cascade, `Cmd/Ctrl+F`, `Cmd/Ctrl+B`, séquences `g` + touche) ; aide « ? » listant tous les raccourcis actifs groupés par domaine (KEYB-003) ; séquences figées `g d` Dashboard, `g p` Plugins, `g l` Logs (UI-EVOL-05, VALIDATED — KEYB-002) ; aucun raccourci de plugin réattribué (CUI-1806).
6. **Écran « Not authorized »** (CUI-317) : page d'erreur dédiée avec lien retour, livrée en **placeholder** — l'évaluation des permissions arrive en phase 05 ; l'URL directe d'une page non autorisée y aboutit dès que la mécanique existe.
7. **Navigation secondaire / Tabs** (CUI-306, NAV-001, LAYOUT-012) : mécanisme disponible pour les vues à sous-vues (≥ 3 sous-vues = nav secondaire, sinon tabs) ; onglet actif restauré au retour (UX-004).
8. **I18N** (I18N-001) : toutes les chaînes de navigation (sections, labels, palette, aides) externalisées, anglais.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est proposée à la validation humaine.
- Toute modification imprévue du socle 04-01/04-02 ou du contrat d'événement de 03-02 : expliquer, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques.
- Règles : CUI-301..318, CUI-1804..1806, SIDEBAR-001..006, NAV-001..003, CRUMB-001..003, TAB-001..004, MENU-001..006, SEARCH-001..004, KEYB-001..004, PLUGIN-NAV-001/002, COMP-NAV-001..003, LAYOUT-014/015, I18N-001, V-05/V-17.
- La recherche ne filtre ni ne révèle rien sur la base de permissions inexistantes : en l'absence de permissions (phase 05), tout est visible — le mécanisme de filtrage est prévu mais inactif, et le marqué comme tel.
- Les routes non encore implémentées (tools, permissions, api, mcp, monitoring, notifications) rendent un placeholder conforme (état empty, CUI-315) : pas de pages inventées. Les pages capabilities (04-09), logs (04-10) et settings (04-11) sont implémentées.

## 7. Fichiers et composants concernés

- Créés : composants de navigation (Sidebar câblée, command palette, breadcrumbs, aide clavier), routeur interne + tables de routes, pages placeholder « Not found » et « Not authorized », service d'index de recherche, service de persistance des préférences de navigation.
- Modifiés : header de 04-01 (branchement du slot recherche et du breadcrumb) ; abonnement aux événements de navigation du UiBridge.
- Aucun composant backend modifié (la source des données de navigation est le registre de 03-02, lu via la couche prévue à cet effet).

## 8. Tests attendus

- **Navigation** : l'ordre et le contenu des 5 sections Core sont fixes quel que soit l'état des plugins (CUI-302 — cas d'échec : section dupliquée ou réordonnée) ; l'état collapsible est restauré après rechargement ; la section PLUGINS apparaît/disparaît avec l'écosystème.
- **Routage** : deep-linking sur chaque route native (restauration du contexte) ; route inconnue → « Not found » ; tentative de résolution d'une vue de plugin sur une racine native → refus (CUI-313, cas d'échec obligatoire).
- **Palette** : ouverture `Cmd/Ctrl+K` + bouton ; fuzzy ; 4 groupes ordonnés, 5 résultats max/groupe ; navigation clavier complète (wrap-around, Enter, Escape) ; sélection et requête conservées à la réouverture (SEARCH-003) ; navigation directe avec mise en évidence (SEARCH-004).
- **Index** : activation d'un plugin (fixture 03-03) → sa vue entre dans le groupe Vues ; désactivation → sortie immédiate (CUI-308, via événement de 03-02) ; résultat disabled avec tooltip pour un plugin désactivé (CUI-311).
- **Clavier** : `?` liste tous les raccourcis actifs (toute action accessible au clavier absente de l'aide = défaut, KEYB-003) ; Escape ferme un seul niveau (ordre tooltip → menu → side panel → palette — cas d'échec : tout fermer d'un coup) ; `g` + touche fonctionne.
- **A11y** : sidebar palette de navigation = landmark, focus visible, aria-current sur breadcrumb, reduced-motion sur les animations de section.

## 9. Critères d'acceptation

1. La sidebar reproduit la structure de référence CUI-301 avec sections Core fixes, PLUGINS dynamique (CUI-305) et paramètres en bas, conformément à SIDEBAR-001..006.
2. Les routes natives suivent CUI-312 ; les racines natives sont réservées (CUI-313) ; deep-linking et restauration de contexte fonctionnent (CUI-314).
3. Route inconnue → « Not found » native (CUI-315) ; breadcrumbs conformes avec le plugin comme niveau intermédiaire (CUI-316).
4. La command palette respecte SEARCH-001..004 avec les 4 groupes de CUI-307 et l'index reconstruit à chaque changement (CUI-308).
5. Les raccourcis canoniques fonctionnent, l'aide « ? » est complète (KEYB-001..004) ; Escape ferme en cascade un niveau à la fois.
6. L'écran « Not authorized » existe en placeholder documenté (CUI-317).
7. Toutes les chaînes sont externalisées (I18N-001).
8. Aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés, tests et résultats, critères validés avec preuve (captures des trois régimes, palette), table `g` + touche proposée pour UI-EVOL-05, liste des routes placeholder, risques, décisions à arbitrer.

- **VALIDATED** : navigation, routage et palette conformes aux spécifications, tests verts.
- **PARTIAL** : par exemple palette fonctionnelle mais aide clavier incomplète — restes listés.
- **BLOCKED** : 04-02 non validé ou contrat d'événement de 03-02 incompatible.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement) ; `prompts/` (hors rapports produits) ; les décisions VALIDATED.
- La liste canonique des raccourcis (KEYB-001) : toute extension passe par le processus d'évolution du design system.
- Les pages réelles du Core UI (dashboard, plugins, intégration des vues : 04-05 à 04-07) et le backend Python (l'API d'administration est 04-04).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas implémenter le filtrage par permissions « en anticipation » (CUI-309) : le mécanisme d'évaluation n'existe pas avant la phase 05 ; livrer l'écran et l'emplacement du contrôle, pas une imitation.
- Le seuil PLUGIN-NAV-002 (≥ 3 vues) doit être testé avec des fixtures multi-vues, pas seulement avec hello-world (1 vue = items directs).
- La reconstruction de l'index (CUI-308) dépend du contrat d'événement de 03-02 : toute divergence constatée doit être signalée, pas contournée par un polling.
- Les routes placeholder ne doivent pas ressembler à des pages réelles incomplètes : état empty standard explicite, sinon la revue de la vertical slice sera trompée.
- Attention à Escape en cascade : c'est un test récurrent d'échec — implémenter la pile de superposés comme un service partagé du shell (réutilisé par 04-05..04-07).
