# Fondations — Bordures

Tokens : `border.width.*`, `color.border.*` (tokens/README.md §2.6, §6).

## Règles

- **BORD-001 (MUST)** — Trois rôles de bordure, pas davantage :
  - `color.border.subtle` (#232B36) : séparateurs internes d'une surface (lignes de tableau, dividers entre sections).
  - `color.border.default` (#2E3641) : contour des surfaces et superposés.
  - `color.border.strong` (#3D4653) : contour des inputs, séparateurs marqués (header de table).
- **BORD-002 (MUST)** — Le trait est toujours de 1 px, sauf : focus ring (2 px `color.border.focus`), bordure de sélection (2 px `color.border.selected` ou barre gauche 2 px accent), indicateur d'onglet actif (2 px accent).
- **BORD-003 (MUST)** — Un divider horizontal est `color.border.subtle`, 1 px, avec `space.4` minimum de part et d'autre. Un divider vertical dans une toolbar est `color.border.subtle`, hauteur 16–20 px.
- **BORD-004 (SHOULD)** — Une surface ne combine pas bordure et ombre de renfort si elle est de niveau 1 ; bordure seule. Bordure + ombre réservés aux niveaux 2+ (voir SHADOW-002).
- **BORD-005 (MUST)** — Bordures d'état : une surface en erreur (input invalide, carte en échec) utilise `rgba(state.dot, 0.40)` en bordure 1 px + le glyphe d'état. La bordure d'état remplace `color.border.strong`, elle ne s'y superpose pas.

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| BORD-001 | Trois rôles de bordure fermés | MUST |
| BORD-002 | 1 px partout, exceptions listées | MUST |
| BORD-003 | Dividers subtiles avec respiration | MUST |
| BORD-004 | Bordure seule au niveau 1 | SHOULD |
| BORD-005 | Bordures d'état | MUST |
