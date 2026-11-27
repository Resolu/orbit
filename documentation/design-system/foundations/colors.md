# Fondations — Couleurs

Les valeurs hexadécimales, la table des états et les mesures de contraste sont définies dans `tokens/README.md` (§2) et `tokens/tokens.json`. Ce fichier définit les **règles d'usage**. Un composant ne définit jamais une couleur : il consomme un token sémantique.

## Règles d'usage

- **COLOR-001 (MUST)** — La couleur signature `color.action.primary.bg` (#3B9EFF) est réservée à : actions primaires, liens, sélection active, focus. Elle n'apparaît jamais comme couleur de fond passive (une surface pleine non cliquable n'est jamais accent).
- **COLOR-002 (MUST)** — Un écran n'utilise l'accent qu'à un seul endroit logique dominant : l'action principale ou la sélection courante. Deux boutons primaires visibles simultanément dans une même vue sont interdits, sauf dans une toolbar où chaque bouton primaire est une action d'égale importance documentée.
- **COLOR-003 (MUST)** — Les couleurs de feedback (success/warning/error/info) sont réservées au feedback. Un fond d'alerte, un badge ou un texte d'état utilise la triade `fg`/`bg`/`border` du token de feedback, jamais la primitive nue.
- **COLOR-004 (MUST)** — Le noir pur (#000000) et le blanc pur (#FFFFFF) sont interdits comme fonds. Blanc pur autorisé uniquement comme texte sur `color.action.danger.bg` et sur les tints de feedback à fort contraste si mesuré ≥ 4.5:1.
- **COLOR-005 (MUST)** — Aucun dégradé décoratif. Dégradés autorisés uniquement : fondu de masquage (gradient mask au bord d'une zone scrollable, vers `color.background.primary`) et progression de skeleton shimmer. 
- **COLOR-006 (MUST)** — La couleur n'est jamais le seul porteur d'information (état, sévérité, catégorie). Toujours associer glyphe, libellé ou position. Cette règle est la déclinaison visuelle de COLOR-STATE-002.
- **COLOR-007 (MUST)** — Contraste minimum : texte normal 4.5:1, texte ≥ 18.66 px bold ou 24 px 3:1, composants interactifs et indicateurs porteurs de sens 3:1. Les exceptions listées dans `tokens/README.md` §2.11 sont les seules tolérées.
- **COLOR-008 (SHOULD)** — Une vue utilise en général 3 couleurs au-delà des neutres : l'accent (action/sélection) et au plus deux couleurs d'état portées par le contenu. Une vue qui affiche simultanément 5 couleurs d'état dans une même zone visuelle est à restructurer (regrouper, filtrer, paginer).
- **COLOR-009 (SHOULD)** — Les fonds `background.inset` (#0B0E14) sont réservés aux contenus techniques encaissés : log viewer, code block, terminal, diff. Pas de carte inset décorative.
- **COLOR-010 (MAY)** — Les tints à 12 % (`rgba(base, 0.12)`) servent de fond de badge ou de bannière d'état ; au-delà de 12 % d'opacité, utiliser une surface pleine.

## Répartition des couleurs par type d'élément

| Élément | Fond | Texte | Bordure |
|---|---|---|---|
| Fenêtre | `background.primary` | `text.primary` | — |
| Carte / panneau | `surface.primary` | `text.primary` | `color.border.default` |
| Surface élevée (dropdown, modale, drawer) | `surface.secondary` | `text.primary` | `color.border.default` + `shadow.md/lg` |
| Ligne hover | `surface.hover` | `text.primary` | — |
| Item sélectionné | `surface.selected` | `text.primary` | bord gauche 2 px `color.action.primary.bg` |
| Input | `background.primary` | `text.primary` | `color.border.strong`, focus `color.border.focus` |
| Zone technique (logs, code) | `background.inset` | `text.primary` / mono | `color.border.subtle` |
| Badge d'état | `rgba(state.dot, 0.12)` | `state.text` | `rgba(state.dot, 0.40)` |
| Alerte | `feedback.<n>.bg` | `feedback.<n>.fg` | `feedback.<n>.border` |

## Exemples

Correct — badge d'état :
> fond `rgba(63,185,80,0.12)`, texte `#3FB950`, glyphe check, libellé « Completed ».

Incorrect :
> fond `#3FB950` plein avec texte `#0F1319` et sans glyphe — tint interdit (COLOR-003), couleur seule (COLOR-006).

Incorrect :
> bouton « Export CSV » en accent dans une vue qui a déjà un bouton primaire « Create Task » — deux primaires (COLOR-002). « Export CSV » devient Secondary Button.

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| COLOR-001 | Accent réservé aux actions, liens, sélection, focus | MUST |
| COLOR-002 | Un seul accent dominant par vue | MUST |
| COLOR-003 | Triade fg/bg/border de feedback uniquement | MUST |
| COLOR-004 | Pas de noir/blanc purs comme fonds | MUST |
| COLOR-005 | Dégradés : masquage et shimmer uniquement | MUST |
| COLOR-006 | Jamais la couleur seule | MUST |
| COLOR-007 | Seuils de contraste AA et exceptions closes | MUST |
| COLOR-008 | Budget de couleurs par vue | SHOULD |
| COLOR-009 | Inset réservé aux zones techniques | SHOULD |
| COLOR-010 | Tints plafonnés à 12 % | MAY |
| COLOR-STATE-001/002/003 | Voir tokens/README.md §2.10 | MUST |
