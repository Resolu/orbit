# Tables

Table, Data List, Key Value List. Densités, colonnes primary/secondary, tri, sélection, cellules techniques, actions de ligne.

## 1. Table

**1 Objectif** — Lister des enregistrements homogènes (agents, builds, tâches) avec tri, sélection et actions par ligne.
**2 Cas d'utilisation** — Liste des builds de la journée ; file de tâches triable par statut ; historique d'exécutions.
**3 Variantes** — Conteneurisée (dans une Card/Panel, radius `radius.lg`) ; pleine hauteur (posée sur le fond, séparée du reste par `color.border.subtle`) ; avec barre d'outils (filtres, recherche) au-dessus.
**4 Dimensions** — Trois densités : `layout.row.height.compact` (28 px), `layout.row.height.default` (36 px), `layout.row.height.comfortable` (44 px) (SPACE-006). Header de colonne : hauteur 36 px, sticky (`z.sticky`). Colonnes : primary (jamais masquées) / secondary (masquées en compact) — LAYOUT-BP-002.
**5 Espacements** — Padding de cellule : `space.2` vertical / `space.3` horizontal (compact : `space.1` / `space.2`). Lignes séparées par `color.border.subtle` 1 px, aucun gap vertical. Colonne d'actions alignée à droite, largeur fixe 96 px (3 Icon Buttons sm, valeur locale).
**6 Couleurs** — Fond `color.surface.primary` ; header : fond `color.surface.primary`, divider bas `color.border.strong` (BORD-001) ; ligne hover : `color.surface.hover` (SURF-004) ; ligne sélectionnée : `color.surface.selected` + bord gauche 2 px `color.action.primary.bg` (SURF-005) ; ligne en échec : dot d'état dans la colonne statut, pas de fond coloré (COLOR-008).
**7 Typographie** — En-têtes : `type.label` `color.text.secondary` ; cellules : `type.body.md` ; données techniques (ID, hash, branche, durée, timestamp) : `type.mono.sm`/`mono.md` (TYPO-001), valeurs longues tronquées au milieu (TYPO-007) ; nombres : alignés à droite, `tabular-nums` (TYPO-008).
**8 États** — Ligne : default, hover, selected (SURF-005), focus (anneau sur la ligne, roving tabindex). Header : tri ascendant `arrow-up` / descendant `arrow-down` 14 px à côté du label, non trié : `arrow-up-down` au hover seulement (ICON-002). Table vide : Empty State ; table en chargement : Skeleton Loader sur 5 lignes ; erreur partielle : lignes valides affichées + bandeau d'erreur au-dessus (UX-010).
**9 Interactions** — Clic sur ligne : sélection ; `Ctrl/Cmd+clic` : sélection multiple (checkboxes visibles) ; `Shift+clic` : plage. Clavier : `Tab` atteint le conteneur, flèches haut/bas parcourent les lignes (A11Y-008, roving tabindex), `Space` sélectionne, `Enter` ouvre le détail. Tri : `Enter` sur l'en-tête bascule asc/desc/none. Menu par ligne : Icon Button `more-horizontal` (MENU-001).
**10 Responsive** — Compact : colonnes secondary masquées (LAYOUT-BP-002), densité compacte par défaut ; Regular : défaut ; Wide : densité comfortable autorisée, colonnes secondary affichées.
**11 Erreurs à éviter** — Incorrect : ligne de 33 px codée en dur (SPACE-006) ; correct : `layout.row.height.*`. Incorrect : ID tronqué en fin sans tooltip ; correct : troncature centrale + tooltip (TYPO-007).

- **TABLE-001 (MUST)** — Trois densités exclusivement : 28/36/44 px via `layout.row.height.*` ; padding de cellule `space.2`/`space.3` (compact : `space.1`/`space.2`).
- **TABLE-002 (MUST)** — Colonnes primary jamais masquées, secondary masquées en compact ; pas de scroll horizontal par défaut (LAYOUT-BP-002).
- **TABLE-003 (MUST)** — Header sticky : 36 px, `z.sticky`, divider bas `color.border.strong`, libellés `type.label` ; indicateur de tri : `arrow-up`/`arrow-down` 14 px, cycle asc→desc→aucun.
- **TABLE-004 (MUST)** — Sélection : `color.surface.selected` + barre gauche 2 px accent (SURF-005) ; multiple uniquement via `Ctrl/Shift+clic` ou checkboxes explicites.
- **TABLE-005 (MUST)** — Données techniques en `font.mono` (`type.mono.sm` dans les tableaux denses), troncature centrale + tooltip, nombres alignés à droite (TYPO-001, TYPO-007, TYPO-008).
- **TABLE-006 (MUST)** — Actions par ligne : Icon Buttons sm dans une colonne fixe alignée à droite, actions secondaires dans un menu `more-horizontal` (UX-013, MENU-001) ; destructives en fin de menu après divider (MENU-003).
- **TABLE-007 (MUST)** — États de données : vide = Empty State, chargement = Skeleton sur 5 lignes, échec partiel = lignes valides + bandeau d'erreur (UX-006, UX-010).
- **TABLE-008 (SHOULD)** — Pagination ou scroll virtuel au-delà de 200 lignes ; le tri reste client sur la page courante.

## 2. Data List

**1 Objectif** — Liste d'éléments riches (icône + titre + métadonnées + statut) sans structure tabulaire stricte.
**2 Cas d'utilisation** — Liste de sessions récentes ; résultats de recherche ; liste de plugins installés.
**3 Variantes** — Posée sur une surface (dans un Panel) ; en flyout (résultats de recherche, niveau 2).
**4-5 Dimensions/Espacements** — Lignes : `layout.row.height.default` (44 px en comfortable avec description), padding horizontal `space.3`/`space.4`. Icône 20 px à gauche, gap `space.3`. Séparées par `color.border.subtle` (pas de gaps).
**6-7 Couleurs/Typographie** — Comme les lignes de table : hover `color.surface.hover`, sélection SURF-005. Titre : `type.body.md` ; métadonnées : `type.caption` `color.text.muted` ; valeurs techniques en mono (TYPO-001).
**8-9 États/Interactions** — Default, hover, selected, focus : comme table (roving tabindex, flèches, `Enter`). Badge de statut à droite : Status Indicator compact (COLOR-STATE-001). Second niveau : actions au hover en Icon Buttons sm à droite.
**10-11** — Compact : 28 px. Incorrect : Data List avec en-têtes de colonnes (c'est une Table) ; correct : Table dès qu'il y a tri ou alignement de colonnes.

- **DLIST-001 (MUST)** — Ligne : icône 20 px + titre `type.body.md` + métadonnées `type.caption` `color.text.muted` ; hauteur `layout.row.height.*`.
- **DLIST-002 (MUST)** — Hover/selection/focus/clavier : identiques à la table (SURF-004, SURF-005, A11Y-008).
- **DLIST-003 (SHOULD)** — Statut de l'élément en fin de ligne via Status Indicator compact ; jamais un point coloré ad hoc (COLOR-STATE-001).

## 3. Key Value List

**1 Objectif** — Présenter des paires attribut → valeur (détails d'un objet, métadonnées d'exécution).
**2 Cas d'utilisation** — Side panel inspector : ID, branche, trigger, durée, timestamp.
**3 Variantes** — Deux colonnes (label à gauche, valeur à droite) ; empilée (label au-dessus) pour valeurs longues.
**4-5 Dimensions/Espacements** — Ligne 28 px (`layout.row.height.compact`) ; label : colonne fixe 120-160 px (valeur locale) ; valeur : alignée à gauche, troncature centrale si longue. Écart vertical entre lignes : 0, séparées par rien (respiration par les hauteurs).
**6-7 Couleurs/Typographie** — Label : `type.label` `color.text.secondary` ; valeur : `type.body.md` `color.text.primary` ; valeur technique : `type.mono.md` + copie au hover (TYPO-003) ; valeur cliquable : `color.text.link`.
**8-9 États/Interactions** — Valeur cliquable : hover souligné, focus A11Y-005, `Enter` active. Copie : bouton `copy` 16 px au hover, feedback toast « Copied » (TOAST-004). Read-only par nature.
**10-11** — Compact : label 100 px, valeur en `type.mono.sm`. Incorrect : valeurs longues non tronquées qui cassent le panel ; correct : TYPO-007 + tooltip.

- **KV-001 (MUST)** — Label `type.label` `color.text.secondary` en colonne fixe (120-160 px), valeur `type.body.md`/`type.mono.md` tronquée au milieu si longue (TYPO-007).
- **KV-002 (MUST)** — Valeur technique copiable : bouton `copy` au hover + confirmation « Copied » en toast (TYPO-003, TOAST-004).
- **KV-003 (SHOULD)** — Valeurs longues (chemin, prompt) en variante empilée (label au-dessus de la valeur), jamais sur deux lignes en mode deux colonnes.

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| TABLE-001 | Densités 28/36/44 px via layout.row.* | MUST |
| TABLE-002 | Colonnes primary/secondary, pas de scroll horizontal | MUST |
| TABLE-003 | Header sticky 36 px, z.sticky, tri standardisé | MUST |
| TABLE-004 | Sélection de ligne selon SURF-005 | MUST |
| TABLE-005 | Données techniques mono, troncature, tabular-nums | MUST |
| TABLE-006 | Actions par ligne : colonne fixe + menu | MUST |
| TABLE-007 | États de données : vide/loading/partiel | MUST |
| TABLE-008 | Virtualisation au-delà de 200 lignes | SHOULD |
| DLIST-001 | Ligne : icône + titre + métadonnées | MUST |
| DLIST-002 | Interactions identiques à la table | MUST |
| DLIST-003 | Statut via Status Indicator | SHOULD |
| KV-001 | Colonnes label/valeur standardisées | MUST |
| KV-002 | Copie au hover + confirmation | MUST |
| KV-003 | Valeurs longues en mode empilé | SHOULD |
