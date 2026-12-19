# 15-09 — Rendu UI de `orbit.view/2` et composants du design system

| | |
|---|---|
| **Prompt** | 15-09 (phase 15 — Extensibilité de l'UI des plugins) |
| **Statut proposé** | **VALIDATED** (revue humaine de la checklist V-01..V-37 requise sur les nouveaux composants) |
| **Prérequis** | 15-08 VALIDATED (schéma et validation Core) · 04-07 VALIDATED (Host de vues) · 04-02 VALIDATED (catalogue DS) |
| **Périmètre** | UI Host uniquement (`ui/`) ; le Core de 15-08 n'est pas modifié |
| **Documentations** | Aucune modification de `documentation/` (DEC-J05) ; aucune divergence silencieuse |

## 1. Résumé

Le Host rend désormais `orbit.view/2` sans régression de la v1 :

- **Types** `ui/src/types/view-descriptor.ts` : unions discriminées par nœud pour les cinq nouveaux types (`Chart`, `Metric Card`, `Tabs`, `Columns`, `Markdown`), `format: 'orbit.view/1' | 'orbit.view/2'`, `stateEnum` v2 (`partial`), extension de `Form Layout` (`editable`, `submit`, champs `key`/`required`/`options`/`rows`/`error_key`/`number`).
- **Revalidation Host** `ui/src/services/view-descriptor-validation.ts` : sélection du profil par `format`, miroir du schéma Core v2 (structure fermée, enums, bornes, `a11y` obligatoires), contrôles sémantiques v2 (ids d'onglets uniques et `active` résolu, `fields[].key` uniques, `Columns.children >= columns`, budget de points de graphique), bornes anti-DoS itératives partagées (profondeur 12, 500 nœuds, 2 000 points) avec garde de cycle, et intégrité des références étendue aux enfants d'onglets et à `submit.action`.
- **Composants DS manquants** : `DsChart.vue` (SVG accessible, `line`/`bar`/`area`/`sparkline`, multi-séries, seuil, légende textuelle, repli tabulaire, état vide, refus des données non finies), `DsTabs.vue` (pattern ARIA complet, roving tabindex, flèches/Home/End, variantes `underline`/`pills`, glyphe d'erreur), `DsMarkdown.vue` + `markdown.ts` (sous-ensemble sûr rendu par des nœuds textuels Vue, **aucun `v-html`**, liens internes seuls). `DsMetricCard` est étendu de façon additive (`sparkline`, `status`).
- **Rendu** `ViewNodeRenderer.vue` : projection des cinq nœuds, formulaire éditable dédié (`EditableFormLayout.vue`), erreurs confinées par nœud, résolution i18n/bindings, colonnes responsives par breakpoint réel.
- **Contexte de rendu** : `runAction(actionId, args?, confirm?)` permet la soumission nommée du formulaire et la confirmation `submit.confirm`, sans changer le comportement v1.

## 2. Fichiers

### Créés

- `ui/src/components/ds/data/DsChart.vue`
- `ui/src/components/ds/data/DsMarkdown.vue`
- `ui/src/components/ds/data/markdown.ts`
- `ui/src/components/ds/navigation/DsTabs.vue`
- `ui/src/components/plugin-view/EditableFormLayout.vue`
- `ui/src/composables/useCompactViewport.ts`
- `ui/tests/ds-chart.spec.ts`
- `ui/tests/ds-tabs.spec.ts`
- `ui/tests/ds-markdown.spec.ts`
- `ui/tests/plugin-view-v2.spec.ts`
- `prompts/reports/15-09-view-descriptor-v2-ui-report.md` (ce rapport)

### Modifiés

- `ui/src/types/view-descriptor.ts`
- `ui/src/services/view-descriptor-validation.ts`
- `ui/src/components/plugin-view/ViewNodeRenderer.vue`
- `ui/src/components/plugin-view/PluginViewHost.vue`
- `ui/src/components/plugin-view/view-render-context.ts`
- `ui/src/components/ds/cards/DsMetricCard.vue`
- `ui/src/components/ds/forms/DsSelect.vue` (correctif Shadow DOM ciblé, voir §3)
- `ui/src/components/ds/index.ts`, `ui/src/components/ds/types.ts`
- `ui/src/styles/ds.css`
- `ui/src/i18n/en.ts`
- `ui/src/dev/ComponentGallery.vue`
- `ui/tests/plugin-view-fixtures.ts`

Aucun fichier de `documentation/`, du Core, ni `next_step.md` n'est modifié. Aucun commit.

## 3. Décisions

1. **Revalidation par format.** `validateViewDescriptor` choisit le profil v1 ou v2 selon `format` ; un format inconnu est refusé en listant les formats servis. La v1 conserve exactement son profil fermé (les nœuds v2 sont refusés dans un document v1).
2. **Bornes partagées.** Profondeur 12 / 500 nœuds / 2 000 points sont appliquées aux deux formats, conformément à 15-08 §5 (durcissement de la v1, aucun document v1 réel de la suite n'est rejeté). Parcours itératif avec `WeakSet` anti-cycle.
3. **`partial` sans état canonique DS.** Le design system n'a que neuf états fonctionnels et aucun token `partial`. `Status Indicator`/`Badge` projettent `partial` sur `pending` ; `Metric Card` conserve `partial` exact (point d'alerte) et `DsStatusIndicator` n'invente pas de dixième état (règle explicite de `status.ts`). Écart DS à trancher (voir §6).
4. **Couleurs de séries.** Aucun token de donnée/graphique n'existe dans `documentation/design-system/tokens/`. `DsChart` définit localement `--orbit-chart-series-1..6` en référençant uniquement des tokens sémantiques existants (`--orbit-color-accent-500`, `cyan-400`, `violet-400`, `green-400`, `amber-500`, `info-blue-400`). Aucune valeur hexadécimale, aucune palette arbitraire ; l'ajout de tokens officiels est proposé (§6).
5. **Markdown sans `v-html`.** Le parseur produit uniquement une structure inerte (texte, marques, href interne) ; le composant rend via interpolation Vue et un composant fonctionnel `h(Fragment, …)`. Les liens `http(s):`, `javascript:` et tout schéma sont refusés : le libellé reste du texte, la cible ne devient jamais un `href`. Seuls les chemins internes `/…` (jamais `//`) deviennent des ancres.
6. **Form Layout éditable.** Les valeurs sont initialisées depuis les bindings dans une copie locale (réinitialisée au changement d'id de nœud, jamais à chaque rafraîchissement), les `key` nomment les arguments, `submit.confirm` prend priorité sur `action.confirm`, et les valeurs du formulaire priment sur `action.args`. Double soumission empêchée par un garde synchrone + `isActionRunning`. L'absence d'`editable` laisse le rendu lecture seule v1 inchangé.
7. **`DsSelect` dans le Shadow DOM.** Le listener documentaire utilisait `event.target` (retargeté vers l'hôte Shadow) et fermait le panneau avant le clic d'une option. Correctif minimal : `event.composedPath()` inclut la racine du select. Comportement hors Shadow inchangé.
8. **`DsChart` et `area`.** Le prompt §5.2 liste `area` parmi les variantes DS ; le schéma 15-08 ne l'expose pas (`line`/`bar`/`sparkline`). `DsChart` supporte `area` (vitrine et futur), mais un descriptif `orbit.view/2` ne peut pas le demander : 15-08 fait foi.
9. **Libellés d'axe manquants.** Une clé `x_labels` absente est remplacée par l'index (`1`, `2`, …) : jamais la clé brute, et l'axe reste lisible. Pour les autres textes (nom a11y, libellé de série, Markdown, libellé d'onglet), l'échec est confiné au nœud (texte d'erreur localisé pour les onglets, zone d'erreur pour les autres).

## 4. Tests exécutés et résultats exacts

| Commande | Résultat |
|---|---|
| `cd ui && npm run typecheck` (`vue-tsc --noEmit -p tsconfig.app.json`) | **0 erreur** |
| `cd ui && npm run lint` (`eslint . --max-warnings 0`) | **0 erreur, 0 avertissement** |
| `cd ui && npm run test` (Vitest complet) | **57 fichiers, 638 tests passés** (avant : 591 ; **+47**) |
| Vitest ciblé (`ds-chart`, `ds-tabs`, `ds-markdown`, `plugin-view-v2`, `ds-data`) | **5 fichiers, 57 tests passés** |
| `scripts/run-tests.sh` (suite Python complète, couverture `orbit.*`) | **1876 passed, 4 warnings** en 577,69 s ; couverture totale 88 % |

Aucun test n'a échoué, aucun test n'a été marqué instable lors de ces exécutions (le flaky subprocess connu des phases précédentes n'est pas réapparu).

## 5. Critères d'acceptation

| # | Critère | Verdict | Preuve |
|---|---|---|---|
| 1 | Nouveaux nœuds v2 rendus par des composants DS ; v1 inchangée | **PASS** | `plugin-view-v2.spec.ts` « renders Chart, Metric Card, Columns, Tabs and Markdown » ; les 16 tests v1 de `plugin-view.spec.ts` passent ; un nœud v2 dans un document v1 est rejeté |
| 2 | Descriptif v2 invalide confiné sans atteindre le DOM | **PASS** | « never mounts an invalid v2 descriptor » : aucun `.plugin-view-host__shadow`, Error Boundary affichée ; revalidations directes (type inconnu, select sans options, clé dupliquée, submit absent/inconnu, colonnes incohérentes, `table_fallback` manquant, 7 séries) |
| 3 | Markdown sans exécution HTML/JS, testé avec des charges hostiles | **PASS** | `ds-markdown.spec.ts` : `<script>`, `<img onerror>`, `<b>`/`<a>` bruts inertes, `javascript:` refusé, lien externe refusé, borne 8 KiB ; `plugin-view-v2.spec.ts` « hostile Markdown payload » |
| 4 | Chart accessible et jamais de données invalides affichées comme vraies | **PASS** | `ds-chart.spec.ts` : `role="img"` + `aria-label`, table alternative, variantes, seuil, vide sans SVG, `NaN` refusé ; rendu : point lié non numérique → zone d'erreur confinée, série vide → état vide |
| 5 | Tabs clavier-accessible et conforme au composant documenté | **PASS** | `ds-tabs.spec.ts` : `tablist`/`tab`/`tabpanel`, `aria-selected`, `tabindex` mobile, flèches/Home/End avec focus réel, onglet désactivé sauté, ids uniques dans une même application, variante pills, glyphe d'erreur + libellé |
| 6 | Form Layout éditable : bons arguments, pas de double soumission, lecture seule inchangée | **PASS** | `plugin-view-v2.spec.ts` : valeurs initiales liées, `rows`, options, `error_key`, soumission `{origin:'view', prompt, model, enabled, checked, effort}`, toggle/checkbox/number, confirmation préalable, champ requis + focus, double clic → un seul `invoke`, contrôles désactivés pendant l'appel ; le branchement lecture seule v1 est intact |
| 7 | Aucune fuite de style hors du Shadow DOM | **PASS** | Styles scopés et tokens uniquement ; adoption des feuilles Host existante (`shadow-styles.ts`) inchangée ; `plugin-view-isolation.spec.ts` et la suite complète passent |
| 8 | `documentation/` intacte ; aucun commit | **PASS** | `git status` : aucune modification sous `documentation/` ; seuls `ui/**` et le rapport sont modifiés/créés ; `next_step.md` reste non suivi et intact |
| 9 | Tous les tests passent | **PASS** | 638 Vitest + 1876 pytest |

## 6. Limites et points à décider

1. **Tokens de données/graphique absents** : `documentation/design-system/tokens/` ne définit aucune série de graphique. La palette locale s'appuie sur six tokens sémantiques existants. Décision souhaitée : ajouter des tokens `data.series.*` au design system (proposition de §H) ou entériner cette dérivation.
2. **`partial` hors `stateEnum` fonctionnel** : l'état terminal v2 n'a ni état canonique DS ni token. Rendu actuel : `pending` pour les indicateurs/badges, point d'alerte exact sur la Metric Card. Décision : ajouter un état/token `partial` officiel ou documenter ce mapping.
3. **`Chart` : `state` de série non visualisé** : le contrat 15-08 l'accepte mais `DsChart` n'a pas de style par série (couleur seule interdite). Une légende textuelle porte déjà les libellés ; l'état de série pourrait devenir un suffixe de légende si souhaité.
4. **Champ « désactivé »** : le schéma 15-08 ne définit aucun `disabled` de champ. Le test d'AC couvre la désactivation des contrôles pendant une soumission en cours. Si le besoin métier est un champ désactivé déclaratif, il exige une évolution de `orbit.view/2`.
5. **Interactions de graphique** (tooltips point par point, zoom) non implémentées : non demandées par 15-09 ; le repli textuel couvre l'accessibilité.
6. **Écart prompt/schéma sur `area`** : `DsChart` l'implémente, le descriptif v2 ne peut pas l'exprimer (15-08 fait foi).

## 7. Risques

- La palette de séries dérivée de tokens sémantiques peut ne pas satisfaire une future revue de contraste des données (les paires série/fond n'ont pas de mesures dédiées dans la documentation). La table alternative garantit l'information indépendamment de la couleur.
- `useCompactViewport` installe un unique listener global pour la durée de vie de l'application (partagé par tous les nœuds `Columns`, pas un listener par nœud).
- La validation Host duplique désormais une partie du schéma Core v2 : toute correction commune devra être appliquée aux deux profils, comme le documente déjà 15-08 pour les schémas JSON.
