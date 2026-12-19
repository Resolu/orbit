# PROMPT 15-09 — Rendu UI de `orbit.view/2` et composants du design system

| | |
|---|---|
| **Identifiant** | 15-09 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 66 / 68 |
| **Prérequis** | 15-08 VALIDATED · 04-07 VALIDATED · 04-02 VALIDATED |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : typecheck/lint verts, 638 tests UI rejoués, aucun `v-html` de contenu plugin, `documentation/` intacte) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). L'UI Host est une application Vue 3 (DEC-T01) qui rend les descriptifs déclaratifs de plugins dans un Shadow DOM (DEC-T10, DEC-J02) : `ViewNodeRenderer.vue` mappe les treize nœuds d'`orbit.view/1` sur le catalogue de composants du design system. Le Core vient d'ajouter `orbit.view/2` (15-08) : graphiques, indicateur, onglets, colonnes, markdown sûr, formulaires éditables.

Ce prompt est le côté Host de la v2 : types TypeScript, revalidation, mapping des nouveaux nœuds sur des composants réels, et les composants du design system manquants (Chart n'existe pas au catalogue, Tabs est documenté mais non implémenté). Le Host revalide toujours le descriptif avant de le monter : une vue v2 invalide ne doit jamais atteindre le DOM.

## 2. Objectif

Rendre `orbit.view/2` dans l'UI Host avec les composants du design system, sans régression de la v1, en respectant l'isolation Shadow DOM, l'accessibilité WCAG 2.2 AA, les tokens et la règle de confinement des erreurs de rendu.

## 3. Prérequis à vérifier

- 15-08 VALIDATED : schéma v2 et spécification `prompts/reports/15-08-view-descriptor-v2-spec.md`.
- 04-07 VALIDATED : `PluginViewHost.vue`, `ViewNodeRenderer.vue`, `view-render-context.ts`, `PluginViewErrorBoundary.vue`.
- 04-02 VALIDATED : catalogue DS (Metric Card, formulaires, navigation).
- `npm run test`, `typecheck`, `lint` verts au départ.
- Dépôt propre (hors `next_step.md`).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/reports/15-08-view-descriptor-v2-spec.md` (contrat exact des nœuds).
- `prompts/reports/view-descriptor-spec.md` §3 (principes de rendu v1).
- `documentation/design-system/components/navigation.md` §4 (Tabs), `cards.md` §3 (Metric Card), `forms.md`, `tables.md`, `feedback.md`.
- `documentation/design-system/accessibility/` (V-01..V-37), `documentation/ui/18-responsive-and-accessibility.md`.
- `documentation/design-system/tokens/` (couleurs de données, séries de graphique).
- Code : `ui/src/components/plugin-view/*`, `ui/src/services/view-descriptor-validation.ts`, `ui/src/types/view-descriptor.ts`, `ui/src/services/view-binding.ts`, `ui/src/components/ds/*`, `ui/src/styles/tokens.css`.

## 5. Tâches à réaliser

### 5.1 Types et validation Host

1. Étendre `ui/src/types/view-descriptor.ts` pour la v2 (discriminated unions par nœud, `format: 'orbit.view/1' | 'orbit.view/2'`), sans casser la v1.
2. Étendre `ui/src/services/view-descriptor-validation.ts` : validation v2 miroir du schéma Core (structure fermée, enums, bornes, ids uniques, références d'actions), sélectionnée par `format`. Une v2 invalide reste confinée à la zone de la vue (CUI-1508).

### 5.2 Composants DS manquants

3. `DsChart.vue` (`ui/src/components/ds/data/DsChart.vue`) : SVG accessible, variants `line`/`bar`/`area`/`sparkline`, séries multiples, libellés, unité, hauteur, couleurs uniquement via tokens de données (`--orbit-*`), `role="img"` + `aria-label`, repli tabulaire masqué ou visible pour lecteurs d'écran, comportement en absence de données (état vide, jamais un SVG vide trompeur). Aucune dépendance de chart tierce (COMP-USE-001).
4. `DsTabs.vue` (`ui/src/components/ds/navigation/DsTabs.vue`) : implémentation du composant Tabs documenté (navigation.md §4) avec `role="tablist"`, `tab`/`tabpanel`, `aria-selected`, navigation clavier flèches/Home/End, focus visible, variantes `underline`/`pills`.
5. `DsMarkdown.vue` : rendu d'un sous-ensemble sûr **sans `v-html`** (titres, paragraphes, listes, emphase, code inline, liens internes validés). Toute construction HTML injectée est interdite ; les liens externes sont refusés ou passent par un service contrôlé.
6. Vérifier/réutiliser : `DsMetricCard`, `DsTextInput`, `DsSelect`, `DsToggle`, `DsTextarea`, `DsFormLayout` ; ne pas dupliquer un composant existant (PLUGIN-002 / COMP-USE-001).

### 5.3 Rendu des nœuds

7. `ViewNodeRenderer.vue` : ajouter `Chart`, `Metric Card`, `Tabs`, `Columns`, `Markdown`, et l'extension `Form Layout` éditable. Chaque projection suit le patron v1 : `computed` par type, visibilité `when`, texte résolu par i18n, erreur confinée par nœud (jamais la clé brute, jamais un crash global).
8. `Form Layout` éditable : les valeurs initiales viennent des bindings ; chaque champ (`text`, `textarea`, `select`, `checkbox`, `toggle`, `number`) modifie une copie locale bornée ; `submit.action` est déclenchée avec les valeurs nommées via `context.runAction` (confirmation si `submit.confirm`) ; les états `loading`, `required` et `error_key` sont gérés ; pas de soumission double. En l'absence d'`editable`, le rendu lecture seule de la v1 est inchangé.
9. `Tabs` : les enfants de chaque tab sont rendus, mais seul le tab sélectionné est monté (ou masqué proprement) ; la sélection est locale ou liée à `selected` selon le contrat.
10. `Chart` : les séries liées sont validées à l'exécution (tableau de nombres finis, bornes 200/série et 2 000 au total) ; une série invalide produit une erreur confinée, pas un chart faux ; l'alternative tabulaire `table_fallback` est rendue.
11. `Columns` : mise en page responsive (une colonne en dessous du breakpoint, sans scroll horizontal), espacements par tokens.
12. `Markdown` : le texte est résolu par binding/i18n puis rendu par `DsMarkdown`, jamais interprété comme HTML.

### 5.4 Styles, a11y et tests visuels

13. Styles scopés dans le Shadow DOM via `shadow-styles.ts`/tokens ; aucune fuite (`PLUGIN-ISO-001..006`).
14. A11y : contrastes, focus, labels associés aux contrôles, erreurs annoncées (`aria-live`), graphiques étiquetés, tabs clavier, pas de piège.
15. Mettre à jour la vitrine `?gallery` si elle liste les composants DS.

## 6. Contraintes techniques

- Double validation : le Host revalide, il ne fait pas confiance au Core.
- Aucun `v-html` pour du contenu de plugin ; aucun script plugin dans le Host.
- Tokens du design system uniquement, pas de couleur en dur.
- v1 strictement inchangée (tests existants verts).
- `documentation/` intouchable (DEC-J05) ; toute divergence → section H.
- TypeScript strict, Vitest, WCAG 2.2 AA.

## 7. Fichiers et composants concernés

- `ui/src/types/view-descriptor.ts`, `ui/src/services/view-descriptor-validation.ts`, `ui/src/components/plugin-view/ViewNodeRenderer.vue`, `ui/src/components/plugin-view/shadow-styles.ts`, `ui/src/components/plugin-view/view-render-context.ts` (si nécessaire).
- Nouveaux : `ui/src/components/ds/data/DsChart.vue`, `ui/src/components/ds/navigation/DsTabs.vue`, `ui/src/components/ds/data/DsMarkdown.vue`, `ui/src/components/ds/index.ts`, `ui/src/components/ds/types.ts`.
- Tests : `ui/tests/plugin-view-v2.spec.ts`, `ui/tests/ds-chart.spec.ts`, `ui/tests/ds-tabs.spec.ts`, `ui/tests/ds-markdown.spec.ts`, `ui/tests/plugin-view-fixtures.ts`.

## 8. Tests attendus

Vitest réels, exécutés :
- chaque nouveau nœud rendu avec un descriptif v2 valide ; variantes principales ;
- v2 invalide → erreur confinée, rien dans le DOM ; v1 inchangée ;
- Chart : séries valides, série vide, valeur non numérique, NaN/Infini, libellé a11y, repli lecteur d'écran ;
- Tabs : clavier (flèches, Home/End), `aria-selected`, contenu du tab caché, ids uniques ;
- Markdown : `<script>`, `<img onerror>`, HTML brut → texte inerte, jamais exécuté ; lien interne valide ; lien `javascript:` refusé ;
- Form Layout éditable : valeurs liées, champs text/textarea/select/checkbox/toggle/number, `required`, soumission d'action avec args nommés, confirmation, double soumission empêchée, `error_key` affichée ;
- Metric Card : valeur manquante, delta, tendance, état ;
- champs : options de select, bornes de rows, valeur booléenne du toggle, champ désactivé ;
- Columns : responsive (breakpoint simulé) ;
- a11y : labels, focus, contrastes vérifiés par les helpers existants si présents.
- `npm run typecheck`, `npm run lint`, `npm run test` verts ; `scripts/run-tests.sh` complet à la fin.

## 9. Critères d'acceptation

1. Les nouveaux nœuds v2 sont rendus par des composants du DS ; la v1 est inchangée.
2. Un descriptif v2 invalide est confiné sans atteindre le DOM.
3. Markdown ne permet aucune exécution de HTML/JS de plugin et est testé avec des charges hostiles.
4. Chart est accessible (nom, données, repli) et n'affiche pas de données invalides comme vraies.
5. Tabs est clavier-accessible et conforme au composant documenté.
6. Le `Form Layout` éditable déclenche l'action avec les bons arguments et sans double soumission ; le mode lecture seule reste inchangé.
7. Aucune fuite de style hors du Shadow DOM.
8. `documentation/` est intacte ; aucun commit.
9. Tous les tests passent (résultats exacts dans le rapport).

## 10. Validation humaine

L'agent produit `prompts/reports/15-09-view-descriptor-v2-ui-report.md` (statut proposé, résumé, fichiers, décisions, tests exacts, AC PASS/FAIL/PARTIAL avec preuve, risques). L'orchestrateur rejoue typecheck/lint/Vitest ciblés et vérifie la checklist V-01..V-37 sur les nouveaux composants. L'agent s'arrête : aucun prompt ultérieur sans validation.

## 11. Ne pas modifier

- `documentation/` (divergences → section H).
- `next_step.md`.
- `prompts/README.md`, prompts validés, `prompts/reports/decisions-journal.md`.
- Le Core (schéma et registre livrés en 15-08).
- Le mode web iframe (15-04/15-05).
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables : types et validation v2, trois composants DS, mapping des nœuds, tests, rapport.

Pièges :
- Ne pas utiliser `v-html` pour Markdown, même « nettoyé » côté plugin.
- Un graphique avec une série non numérique doit afficher une erreur confinée, pas une ligne à zéro.
- Les tabs doivent gérer le focus clavier (roving tabindex) sans piéger l'utilisateur.
- Les contrôles de formulaire dans un Shadow DOM doivent garder des labels correctement associés (`for`/`id` uniques).
- Ne pas casser `exactOptionalPropertyTypes` : projeter des props conditionnellement comme en v1.
- Les couleurs de séries doivent venir de tokens de données, pas d'une palette arbitraire.
