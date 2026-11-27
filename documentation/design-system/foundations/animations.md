# Fondations — Animations et transitions

Philosophie : **fluide et moderne**. Une animation informe (état, opération, transition) ou fournit un feedback ; elle ne décore pas. Tokens : `duration.*`, `easing.*` (tokens/README.md §8).

## 1. Règles générales

- **ANIM-004 (MUST)** — Chaque animation a un patron nommé (liste §3). Interdit d'inventer une durée ou une courbe hors tokens, interdit de faire bouger un élément sans patron.
- **ANIM-005 (MUST)** — Animations autorisées uniquement sur : `opacity`, `transform` (translate, scale), `color`/`background-color`/`border-color`, `box-shadow`, et `width`/`height` des progress bars. Tout le reste (layout animé, top/left) est interdit hors justification de performance mesurée.
- **ANIM-006 (MUST)** — Le mouvement est court et local : une interaction utilisateur reçoit son feedback en ≤ `duration.base` (200 ms). Passé ce délai, le retour passe par un état persistant (spinner, toast), pas par une animation plus longue.
- **ANIM-007 (MUST)** — `prefers-reduced-motion: reduce` : les translations/scales/pulses sont remplacées par un fondu `duration.instant` ou un changement d'état immédiat. Les spinners restent (indicateur fonctionnel) mais deviennent statiques avec un libellé « In progress » quand possible.
- **ANIM-008 (MUST)** — Un état permanent (running, en attente de données) doit avoir une représentation statique lisible : l'animation de pulse/spinner est un renfort, jamais l'unique signal (déclinaison de ANIM-003). Un point cyan sans libellé ne suffit pas à dire « running ».

## 2. Interdictions

- **ANIM-009 (MUST)** — Interdits : parallaxe, effets de profondeur 3D, particules, glow animé, animations de texte (machine à écrire), auto-carousel, animation d'apparition en cascade de plus de 5 éléments, animation au scroll de contenu interne.
- **ANIM-010 (MUST)** — Pas d'animation bloquante : l'utilisateur peut toujours agir pendant une transition de vue ; aucune animation ne retient un clic (sauf dialogs modaux intentionnellement bloquants, qui ne sont pas animés plus de `duration.slow`).
- **ANIM-011 (SHOULD)** — Les listes qui se mettent à jour (activity feed, event stream) n'animent pas l'ensemble : seul le nouvel élément entre (fade + translation 4 px, `duration.base`). Les éléments existants ne bougent pas, sauf déclenchement explicite (tri).

## 3. Patrons nommés

| Patron | Propriétés | Tokens | Usage |
|---|---|---|---|
| `hover-tint` | background-color | `duration.instant`, `easing.standard` | Lignes, items, boutons secondaires |
| `press` | background-color + scale 0.98 | `duration.instant` | Boutons, items pressés |
| `focus-ring` | box-shadow / outline | `duration.instant` | Tous les éléments focusables |
| `fade-in` | opacity 0→1 | `duration.base`, `easing.entry` | Apparition d'un élément |
| `fade-out` | opacity 1→0 | `duration.fast`, `easing.exit` | Disparition |
| `slide-in` | opacity + translate 4 px | `duration.base`, `easing.entry` | Entrées de liste, toasts, tooltips |
| `slide-panel` | translate X ±100 % | `duration.slow`, `easing.standard` | Drawers, side panels |
| `view-transition` | opacity de la vue sortante + entrante | `duration.base`, `easing.standard` | Navigation entre vues |
| `modal` | opacity + scale 0.97→1 | `duration.slow`, `easing.entry` | Dialogues, command palette |
| `state-pulse` | opacity 1→0.4→1 en boucle 2 s | `easing.linear` | Point running / live (renfort du glyphe) |
| `spin` | rotation 360°/s en boucle | `easing.linear` | Spinner (1 s par tour) |
| `shimmer` | translation d'un voile 1.5 s en boucle | `easing.linear` | Skeleton loaders uniquement |
| `progress` | width 0→n % | `duration.base`, `easing.standard` | Progress bars à valeur connue |
| `indeterminate` | translation continue | `easing.linear` | Progress bar indéterminée |

- **ANIM-012 (MUST)** — Les boucles (`state-pulse`, `spin`, `shimmer`, `indeterminate`) sont les seules animations continues autorisées, et uniquement sur des indicateurs d'opération en cours.

## 4. Transitions de vues

- **ANIM-013 (MUST)** — Changement de vue : la vue sortante disparaît en `fade-out`, l'entrante apparaît en `fade-in`. Pas de translation horizontale de page entière, pas d'effet de zoom. La position de scroll de chaque vue est préservée (voir UX-004).
- **ANIM-014 (MUST)** — Apparition d'un panneau latéral : `slide-panel` ; son contenu n'est pas animé élément par élément.

## 5. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| ANIM-001/002/003 | Voir tokens/README.md §8 | MUST |
| ANIM-004 | Patrons nommés fermés | MUST |
| ANIM-005 | Propriétés animables limitées | MUST |
| ANIM-006 | Feedback ≤ 200 ms | MUST |
| ANIM-007 | prefers-reduced-motion | MUST |
| ANIM-008 | État permanent lisible statiquement | MUST |
| ANIM-009 | Effets interdits | MUST |
| ANIM-010 | Pas d'animation bloquante | MUST |
| ANIM-011 | Listes : seul le nouvel élément s'anime | SHOULD |
| ANIM-012 | Boucles réservées aux indicateurs | MUST |
| ANIM-013 | Transitions de vues standardisées | MUST |
| ANIM-014 | Panneau : le conteneur s'anime, pas le contenu | MUST |
