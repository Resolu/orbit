# Design Tokens — Orbit Design System

Source de vérité unique de toutes les valeurs de design d'Orbit. Tout autre document du Design System référence les tokens définis ici. Aucun composant, aucune vue, aucun plugin ne peut utiliser une valeur codée en dur qui existe sous forme de token.

- **TOKEN-001 (MUST)** — Tout composant référence exclusivement des tokens sémantiques (jamais de primitives, jamais de valeurs brutes), sauf exception documentée.
- **TOKEN-002 (MUST)** — Toute nouvelle valeur réutilisable est d'abord ajoutée comme token ici, puis consommée. Interdit d'introduire une valeur magique inline.
- **TOKEN-003 (MUST)** — Les tokens sont définis dans `tokens.json` (source machine) et exposés sous forme de variables CSS `--orbit-*` (source d'exécution). Les deux restent synchronisés ; `tokens.json` fait foi.
- **TOKEN-004 (MUST)** — Le thème Dark Hybrid est le thème par défaut. Toute la couche sémantique est définie pour être substituable par un futur thème clair sans renommer un seul token : un composant ne connaît jamais la valeur hexadécimale de ce qu'il consomme.
- **TOKEN-005 (MUST)** — Interdit de créer des tokens locaux à un composant ou à un plugin pour contourner une valeur du système.
- **TOKEN-006 (SHOULD)** — Un token dont la valeur n'est utilisée qu'une seule fois et ne présente aucun risque d'évolution n'a pas besoin d'exister.

## 1. Architecture à deux couches

| Couche | Nom | Exemple | Consommée par |
|---|---|---|---|
| Primitives | `orbit.<catégorie>.<nuance>` | `color.graphite.900` | La couche sémantique uniquement |
| Sémantique | `orbit.<rôle>` | `color.text.primary`, `color.surface.primary` | Composants, vues, plugins |

**Règle :** un composant qui référence `color.graphite.900` au lieu de `color.surface.primary` est un défaut bloquant en revue (voir checklist `validation/checklist.md`).

Les primitives sont le catalogue de matières premières. Les sémantiques sont le contrat de consommation. Un futur thème clair ne redéfinit que les sémantiques.

## 2. Tokens — Color

### 2.1 Primitives — graphite (neutres froids)

| Token | Valeur | Usage prévu |
|---|---|---|
| `color.graphite.975` | `#0B0E14` | Texte sur accent, puits profonds |
| `color.graphite.950` | `#0F1319` | Fond applicatif |
| `color.graphite.900` | `#1A2027` | Surfaces |
| `color.graphite.850` | `#232A33` | Surfaces élevées |
| `color.graphite.825` | `#252D37` | Hover de surface |
| `color.graphite.800` | `#2A333F` | Active de surface, boutons secondaires |
| `color.graphite.700` | `#3D4653` | Bordures fortes |
| `color.graphite.600` | `#525E6E` | Bordures appuyées, texte désactivé |
| `color.graphite.500` | `#6B7787` | État idle, icônes discrètes |
| `color.graphite.400` | `#8A97A8` | Texte tertiaire |
| `color.graphite.300` | `#9DA9B8` | Texte secondaire |
| `color.graphite.200` | `#C3CBD5` | Texte sur tint |
| `color.graphite.100` | `#DDE2E8` | — |
| `color.graphite.050` | `#F2F4F7` | — |

### 2.2 Primitives — blue / midnight (couche froide)

| Token | Valeur | Usage prévu |
|---|---|---|
| `color.midnight.900` | `#0D1220` | Fond de puits bleuté (logs) |
| `color.midnight.800` | `#121A2E` | Surfaces bleutées (tints) |
| `color.midnight.700` | `#1A2340` | Surface sélection, focus surfaces |
| `color.midnight.600` | `#233052` | Bordure de sélection |

### 2.3 Primitives — accent (bleu électrique orienté cyan)

| Token | Valeur | Usage prévu |
|---|---|---|
| `color.accent.300` | `#9CD0FF` | Texte accent sur tint accent |
| `color.accent.400` | `#66B5FF` | Focus ring, accents sur surfaces élevées |
| `color.accent.500` | `#3B9EFF` | Signature : actions primaires, liens, sélection |
| `color.accent.600` | `#1D6FCB` | Pressed d'accent, indicateurs appuyés |
| `color.accent.700` | `#15579E` | Bordures d'accent intenses |

Tint accent (fond de sélection, badges accent) : `rgba(59, 158, 255, 0.12)`, bordure : `rgba(59, 158, 255, 0.40)`.

### 2.4 Primitives — feedback

| Token | Valeur |
|---|---|
| `color.green.400` | `#3FB950` |
| `color.green.500` | `#2EA043` |
| `color.amber.400` | `#D29922` |
| `color.amber.500` | `#E3B341` |
| `color.red.400` | `#F85149` |
| `color.red.300` | `#FF7B72` |
| `color.blue.info` | `#4493F8` |
| `color.violet.400` | `#B083F0` |
| `color.cyan.400` | `#45C4FF` |

Tints de feedback (fonds d'alertes et de badges) : `rgba(base, 0.12)` ; bordures : `rgba(base, 0.40)`.

### 2.5 Sémantique — fonds et surfaces

| Token | Valeur | Rôle |
|---|---|---|
| `color.background.primary` | `#0F1319` | Fond de la fenêtre |
| `color.background.inset` | `#0B0E14` | Puits : logs, code, zones en retrait |
| `color.surface.primary` | `#1A2027` | Panneaux, cartes, tables |
| `color.surface.secondary` | `#232A33` | Surfaces élevées (dropdowns, modales, cartes survolées structurellement) |
| `color.surface.hover` | `#252D37` | État hover des lignes, items, cells |
| `color.surface.active` | `#2A333F` | État pressed |
| `color.surface.selected` | `#1A2340` | Item sélectionné (nav, ligne de table) |

### 2.6 Sémantique — bordures

| Token | Valeur | Rôle |
|---|---|---|
| `color.border.subtle` | `#232B36` | Séparateurs internes, bordures discrètes |
| `color.border.default` | `#2E3641` | Bordure standard des surfaces |
| `color.border.strong` | `#3D4653` | Bordures d'inputs, séparateurs marqués |
| `color.border.focus` | `#66B5FF` | Anneau de focus (2 px) |
| `color.border.selected` | `#233052` | Bordure d'élément sélectionné |

### 2.7 Sémantique — texte

| Token | Valeur | Rôle |
|---|---|---|
| `color.text.primary` | `#E6EDF3` | Texte par défaut |
| `color.text.secondary` | `#9DA9B8` | Labels, texte de support |
| `color.text.muted` | `#8A97A8` | Métadonnées, placeholders |
| `color.text.disabled` | `#566270` | Texte désactivé (non soumis au contraste AA, état non interactif) |
| `color.text.onAccent` | `#0B0E14` | Texte posé sur un fond accent |
| `color.text.link` | `#3B9EFF` | Liens, valeurs cliquables |

### 2.8 Sémantique — actions

| Token | Valeur |
|---|---|
| `color.action.primary.bg` | `#3B9EFF` |
| `color.action.primary.fg` | `#0B0E14` |
| `color.action.primary.hover` | `#4FA8FF` |
| `color.action.primary.active` | `#2E8FEF` |
| `color.action.secondary.bg` | `#252D37` |
| `color.action.secondary.fg` | `#E6EDF3` |
| `color.action.secondary.hover` | `#2A333F` |
| `color.action.danger.bg` | `#DA3633` |
| `color.action.danger.fg` | `#FFFFFF` |
| `color.action.danger.hover` | `#F85149` |
| `color.focus.ring` | `#66B5FF` |

Contrastes vérifiés (WCAG 2.2) : `action.primary.fg` sur `action.primary.bg` = 6.9:1 ; blanc sur `action.danger.bg` = 4.6:1 ; `text.link` sur toutes les surfaces = 4.98:1 minimum.

### 2.9 Sémantique — feedback

Chaque niveau expose trois tokens (`fg` = texte/icône, `bg` = tint 12 %, `border` = 40 %). La variante `fg` est la seule autorisée pour du texte ; les valeurs primitives 400/500 sont réservées aux points, icônes et remplissages.

| Niveau | `.fg` | `.bg` | `.border` |
|---|---|---|---|
| `color.feedback.success` | `#3FB950` | `rgba(63,185,80,0.12)` | `rgba(63,185,80,0.40)` |
| `color.feedback.warning` | `#E3B341` | `rgba(227,179,65,0.12)` | `rgba(227,179,65,0.40)` |
| `color.feedback.error` | `#FF7B72` | `rgba(248,81,73,0.12)` | `rgba(248,81,73,0.40)` |
| `color.feedback.info` | `#4493F8` | `rgba(68,147,248,0.12)` | `rgba(68,147,248,0.40)` |

Usage : `color.feedback.error.fg`, `color.feedback.error.bg`, `color.feedback.error.border`, etc.

### 2.10 Sémantique — états fonctionnels

Neuf états utilisés par les agents, tâches, builds, workflows et plugins. Même état = même langage visuel partout. Chaque état expose deux sous-tokens : `color.state.<état>.dot` (point/icône) et `color.state.<état>.text` (texte).

| Token | Dot / icône | Texte | Glyphe obligatoire |
|---|---|---|---|
| `color.state.idle` | `#6B7787` | `color.text.secondary` | Cercle vide |
| `color.state.pending` | `#B083F0` | `#B083F0` | Horloge |
| `color.state.running` | `#45C4FF` | `#45C4FF` | Cercle pulsant / spinner |
| `color.state.paused` | `#E3B341` | `#E3B341` | Icône pause |
| `color.state.completed` | `#3FB950` | `#3FB950` | Check |
| `color.state.failed` | `#F85149` | `#FF7B72` | Croix |
| `color.state.cancelled` | `#6E7681` | `color.text.secondary` | Cercle barré |
| `color.state.offline` | `#525E6E` | `color.text.muted` | Cercle avec slash |
| `color.state.unknown` | `#6B7787` | `color.text.muted` | Point d'interrogation |

Contraintes :
- **COLOR-STATE-001 (MUST)** — Un état est toujours rendu par le composant `Status Indicator` (composants/monitoring.md), jamais par un point coloré ad hoc.
- **COLOR-STATE-002 (MUST)** — La couleur n'est jamais le seul porteur d'information : chaque état est accompagné d'un glyphe et/ou d'un libellé texte.
- **COLOR-STATE-003 (MUST)** — Interdit d'introduire un dixième état ou une couleur d'état locale à un plugin. Un nouveau besoin d'état passe par l'extension de cette table.
- Fonds de badges d'état : `rgba(dot, 0.12)`, bordure `rgba(dot, 0.40)`.

### 2.11 Contrastes WCAG vérifiés et exceptions

Calculs selon la formule WCAG 2.2, fond le plus défavorable (`#232A33`, surface secondaire) :

| Paire | Ratio | Exigence AA | Statut |
|---|---|---|---|
| text.primary sur toute surface | 12.2 – 15.8 | 4.5 | OK |
| text.secondary sur toute surface | 5.8 – 7.8 | 4.5 | OK |
| text.muted sur toute surface | 4.7 – 6.3 | 4.5 | OK |
| text.link sur toute surface | 4.98 – 6.7 | 4.5 | OK |
| feedback.error (fg) sur surface secondaire | ≥ 5.0 | 4.5 | OK |
| action.primary.fg sur action.primary.bg | 6.9 | 4.5 | OK |
| action.danger (blanc sur #DA3633) | 4.6 | 4.5 | OK |
| focus ring sur fond | 8.5 | 3 (non-texte) | OK |
| color.border.strong sur surface | 1.72 | 3 (non-texte) | **Exception documentée** |
| text.disabled (#566270) | 2.6 | — | **Exception documentée** |

Exceptions assumées :
1. **Bordures de composants** (1.3 – 1.7:1) : délibérément subtiles, conformément à la direction « Surfaces structurées ». La distinction des éléments interactifs est portée par le contenu, le curseur, le hover (`surface.hover` ≥ 3:1 de delta avec le fond) et le focus ring (AA). Un input repose sur son label et son focus ring, pas sur sa bordure, pour être identifié.
2. **text.disabled** : un élément désactivé est exclu de l'interaction par définition ; le ratio faible est un choix visuel assumé, l'information reste portée par l'attribut `disabled`/`aria-disabled`.

## 3. Tokens — Typography

Familles : `font.sans` = `Inter` (fallback `-apple-system, "Segoe UI", Roboto, sans-serif`) ; `font.mono` = `JetBrains Mono` (fallback `"SF Mono", Consolas, monospace`).

| Token | Size / Line-height | Weight | Letter-spacing | Usage |
|---|---|---|---|---|
| `type.display` | 24 / 32 | 600 | -0.02em | Titres de page |
| `type.title.xl` | 20 / 28 | 600 | -0.01em | Titres de vues larges |
| `type.title.lg` | 18 / 26 | 600 | -0.01em | Titres de panneaux, modales |
| `type.title.md` | 16 / 24 | 600 | normal | Titres de cartes, sections |
| `type.title.sm` | 14 / 20 | 600 | normal | Titres de groupes, en-têtes de table |
| `type.body.lg` | 16 / 24 | 400 | normal | Paragraphes de première lecture |
| `type.body.md` | 14 / 20 | 400 | normal | Texte par défaut de l'application |
| `type.body.sm` | 13 / 18 | 400 | normal | Texte dense, descriptions secondaires |
| `type.caption` | 12 / 16 | 400 | normal | Métadonnées, aide, unités |
| `type.label` | 12 / 16 | 500 | 0.01em | Labels de formulaires, en-têtes de colonnes |
| `type.button` | 14 / 20 | 500 | normal | Libellés de boutons, items de menu, items de liste interactive |
| `type.micro` | 11 / 14 | 500 | 0.02em | Badges compacts, compteurs |
| `type.mono.lg` | 14 / 22 | 400 | normal | Blocs de code |
| `type.mono.md` | 13 / 20 | 400 | normal | Logs, valeurs techniques (défaut mono) |
| `type.mono.sm` | 12 / 16 | 400 | normal | Hash, IDs dans les tableaux denses |

- **TYPO-SCALE-001 (MUST)** — Aucune taille de police en dehors de cette échelle. Pas de 15 px, pas de 17 px.
- **TYPO-SCALE-002 (MUST)** — Interdit d'utiliser `type.micro` pour du texte de lecture continue.
- Voir `foundations/typography.md` pour les règles d'usage.

## 4. Tokens — Spacing

Base de 4 px. Naming : `space.<n>` où la valeur = n × 4 px, plus `space.half` = 2 px.

| Token | Valeur | | Token | Valeur |
|---|---|---|---|---|
| `space.0` | 0 | | `space.5` | 20 px |
| `space.half` | 2 px | | `space.6` | 24 px |
| `space.1` | 4 px | | `space.8` | 32 px |
| `space.1half` | 6 px | | `space.10` | 40 px |
| `space.2` | 8 px | | `space.12` | 48 px |
| `space.3` | 12 px | | `space.16` | 64 px |
| `space.4` | 16 px | | | |

- **SPACE-001** — Toutes les dimensions d'espacement (padding, margin, gap) sont des multiples de 4 px issus de cette échelle. Règle définie et régie dans `foundations/spacing.md` (SPACE-001).
- Voir `foundations/spacing.md` pour les règles d'application.

## 5. Tokens — Radius

| Token | Valeur | Usage |
|---|---|---|
| `radius.sm` | 4 px | Badges, tags, petits éléments |
| `radius.md` | 6 px | Boutons, inputs, selects, items de menu |
| `radius.lg` | 8 px | Cartes, panneaux, tableaux conteneurisés |
| `radius.xl` | 10 px | Dialogues, drawers, grandes surfaces |
| `radius.full` | 9999 px | Avatars, points d'état, progress rings, pills |

- **RADIUS-001 (MUST)** — Interdit tout autre rayon. Interdit d'arrondir un rayon interne plus grand que celui de son conteneur (rayon interne = rayon conteneur − padding).
- **RADIUS-002 (MAY)** — `radius.full` réservé aux éléments fonctionnellement circulaires (avatar, point, pill d'état). Pas de boutons pill décoratifs.

## 6. Tokens — Border

| Token | Valeur |
|---|---|
| `border.width.hairline` | 1 px |
| `border.width.thick` | 2 px |
| `border.style` | `solid` uniquement |

Le 2 px est réservé : focus ring, bordure de sélection, barre d'indicateur de tab active.

## 7. Tokens — Shadow et Elevation

L'élévation est d'abord portée par la couleur de surface ( SURFACES.md), l'ombre n'est qu'un renfort.

| Token | Valeur | Usage |
|---|---|---|
| `shadow.none` | none | Surfaces posées (niveau 0–1) |
| `shadow.sm` | `0 1px 2px rgba(0,0,0,0.30)` | Popovers, menus (niveau 2) |
| `shadow.md` | `0 4px 12px rgba(0,0,0,0.35)` | Dropdowns, tooltips, drawers (niveau 3) |
| `shadow.lg` | `0 12px 32px rgba(0,0,0,0.45)` | Dialogues modaux (niveau 4) |

Zones d'élevation :
- Niveau 0 : fond de fenêtre.
- Niveau 1 : surfaces (cartes, panneaux, tables) — bordure + fond, pas d'ombre.
- Niveau 2 : éléments superposés attachés (menus, popovers) — `shadow.sm`.
- Niveau 3 : superposés flottants (dropdowns, tooltips, side panels) — `shadow.md`.
- Niveau 4 : bloquants (dialogues modaux, command palette) — `shadow.lg` + overlay.

- **SHADOW-001 (MUST)** — Interdit d'ombre sur les surfaces de niveau 0–1. Une carte flottante au milieu d'un panneau est un défaut.
- **SHADOW-002 (MUST)** — Une surface superposée cumule toujours bordure (`color.border.default`) + ombre ; l'ombre seule ne suffit pas sur fond sombre.

## 8. Tokens — Animation

| Token | Valeur | Usage |
|---|---|---|
| `duration.instant` | 80 ms | Feedback d'appui, changement de couleur hover |
| `duration.fast` | 140 ms | Hover/focus de composants, apparition de tooltips |
| `duration.base` | 200 ms | Apparition/disparition d'éléments, transitions de panels |
| `duration.slow` | 320 ms | Transitions de vues, drawers, modales |
| `easing.standard` | `cubic-bezier(0.2, 0, 0, 1)` | Défaut |
| `easing.entry` | `cubic-bezier(0, 0, 0.2, 1)` | Éléments qui apparaissent (decelerate) |
| `easing.exit` | `cubic-bezier(0.4, 0, 1, 1)` | Éléments qui disparaissent (accelerate) |
| `easing.linear` | `linear` | Indéterminé en boucle (spinner, shimmer, pulse) |

- **ANIM-001 (MUST)** — Durée maximale de toute animation : 320 ms, hors indicateurs en boucle.
- **ANIM-002 (MUST)** — Toute animation est désactivée sous `prefers-reduced-motion: reduce` (remplacée par un fondu de 80 ms maximum ou un état statique).
- **ANIM-003 (MUST)** — Une animation n'est jamais le seul porteur d'un changement d'état (voir A11Y).
- Voir `foundations/animations.md`.

## 9. Tokens — Layout

| Token | Valeur | Usage |
|---|---|---|
| `layout.sidebar.width.expanded` | 240 px | Sidebar principale dépliée |
| `layout.sidebar.width.collapsed` | 56 px | Sidebar repliée (icônes) |
| `layout.header.height` | 48 px | Header global |
| `layout.secondary-nav.width` | 200 px | Navigation secondaire |
| `layout.panel.width.default` | 320 px | Side panel (inspector) |
| `layout.panel.width.wide` | 480 px | Side panel large |
| `layout.panel.min` | 280 px | Largeur minimale d'un panneau redimensionnable |
| `layout.content.max` | 1440 px | Largeur max du contenu centré (vues document/paramètres) |
| `layout.gutter` | 24 px | Gouttière interne des vues (16 px en compact) |
| `layout.card.padding` | 16 px | Padding interne standard des cartes |
| `layout.card.padding.compact` | 12 px | Padding compact (tableaux denses, compact mode) |
| `layout.window.min` | 1024 × 720 px | Taille minimale de fenêtre |
| `layout.row.height.default` | 36 px | Hauteur de ligne (tables, listes, menus) |
| `layout.row.height.compact` | 28 px | Hauteur de ligne dense |
| `layout.row.height.comfortable` | 44 px | Hauteur de ligne aérée |
| `layout.control.height.sm` | 28 px | Contrôles compacts |
| `layout.control.height.md` | 32 px | Contrôles standard |
| `layout.control.height.lg` | 40 px | Contrôles proéminents (hero, onboarding) |
| `layout.exec.node.size` | 12 px | Nœuds d'Execution Timeline et de Timeline |
| `layout.splitbutton.chevron.width` | 24 px | Segment chevron d'un Split Button |

## 10. Tokens — Breakpoints

Orbit est une application desktop. Quatre régimes de largeur de fenêtre :

| Token | Intervalle | Régime |
|---|---|---|
| `breakpoint.compact` | < 1280 px | Compact : sidebar collapsée par défaut, navigation secondaire en tabs horizontales, tableaux à colonnes prioritaires |
| `breakpoint.regular` | 1280 – 1919 px | Régime nominal |
| `breakpoint.wide` | ≥ 1920 px | Large : panneaux latéraux ouverts par défaut, contenu max 1440 px centré ou étendu selon la vue |
| `breakpoint.min` | 1024 px | Minimum supporté ; en dessous, l'application affiche une invite d'agrandissement |

- **LAYOUT-BP-001 (MUST)** — Toute vue est validée aux trois régimes compact / regular / wide. Aucune vue ne peut casser à 1024 px.
- **LAYOUT-BP-002 (MUST)** — Les tables définissent des colonnes `primary` (jamais masquées) et `secondary` (masquées en compact) avec overflow géré, pas de scroll horizontal par défaut.

## 11. Tokens — Z-index

| Token | Valeur | Usage |
|---|---|---|
| `z.base` | 0 | Contenu courant |
| `z.sticky` | 100 | En-têtes de table collants, sticky headers |
| `z.sidebar` | 200 | Sidebar au-dessus du contenu scrollant |
| `z.panel` | 250 | Side panel |
| `z.dropdown` | 300 | Menus, popovers, selects |
| `z.tooltip` | 400 | Tooltips (au-dessus de tout superposé non bloquant) |
| `z.overlay` | 500 | Overlay de modal, command palette |
| `z.modal` | 600 | Dialogues modaux |
| `z.toast` | 700 | Toasts (toujours au sommet) |

- **LAYOUT-Z-001 (MUST)** — Seules ces neuf couches existent. Interdit de z-index arbitraires (9999, etc.). Un composant superposé prend le token de sa couche.

## 12. Exposition technique (hypothèse documentée)

Le dépôt ne contenant pas encore d'implémentation frontend, la convention suivante s'applique et sera alignée au moment de l'implémentation :

- `tokens.json` est la source de vérité machine (importable par n'importe quel outillage).
- Les tokens sont exposés comme variables CSS : `--orbit-color-surface-primary`, `--orbit-space-4`, `--orbit-duration-base`, etc. (kebab-case, préfixe `--orbit-` obligatoire).
- Les composants consomment uniquement ces variables. Un plugin n'accède qu'à la couche sémantique (voir `plugins/component-api.md`).

## 13. Registre des règles de ce fichier

| ID | Titre | Niveau |
|---|---|---|
| TOKEN-001 | Consommation de tokens sémantiques uniquement | MUST |
| TOKEN-002 | Token d'abord, valeur ensuite | MUST |
| TOKEN-003 | tokens.json source de vérité, CSS variables d'exécution | MUST |
| TOKEN-004 | Couche sémantique thémable sans renommage | MUST |
| TOKEN-005 | Interdiction des tokens locaux de contournement | MUST |
| TOKEN-006 | Pas de token à usage unique sans risque | SHOULD |
| COLOR-STATE-001 | États rendus via Status Indicator | MUST |
| COLOR-STATE-002 | Jamais la couleur seule pour un état | MUST |
| COLOR-STATE-003 | Pas d'état ni de couleur d'état locale à un plugin | MUST |
| TYPO-SCALE-001 | Échelle typographique fermée | MUST |
| TYPO-SCALE-002 | micro interdit en lecture continue | MUST |

Règles d'espacement : voir `foundations/spacing.md` (SPACE-001 à SPACE-006).
| RADIUS-001 | Échelle de rayons fermée, rayon interne cohérent | MUST |
| RADIUS-002 | radius.full fonctionnel uniquement | MAY |
| SHADOW-001 | Pas d'ombre sous le niveau 2 | MUST |
| SHADOW-002 | Superposé = bordure + ombre | MUST |
| ANIM-001 | Durée max 320 ms hors boucles | MUST |
| ANIM-002 | prefers-reduced-motion obligatoire | MUST |
| ANIM-003 | Animation jamais seule porteuse d'état | MUST |
| LAYOUT-BP-001 | Validation aux trois régimes de largeur | MUST |
| LAYOUT-BP-002 | Colonnes primary/secondary, pas de scroll horizontal par défaut | MUST |
| LAYOUT-Z-001 | Z-index par couches nommées uniquement | MUST |
