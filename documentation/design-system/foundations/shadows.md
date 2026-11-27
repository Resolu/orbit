# Fondations — Ombres et élévation

Tokens : `shadow.*` (tokens/README.md §7). Sur fond sombre, l'ombre est un renfort discret, jamais le principal signal de profondeur — c'est le fond (plus clair) et la bordure qui portent l'élévation.

## Règles

- **SHADOW-003 (MUST)** — Les quatre niveaux d'élévation sont fermés (0 à 4, voir foundations/surfaces.md §1). Aucun élément ne crée un cinquième niveau.
- **SHADOW-004 (MUST)** — Couleur d'ombre : noir pur en alpha, jamais une ombre colorée (pas de glow bleu, pas d'ombre d'accent). Un glow lumineux est hors direction artistique.
- **SHADOW-005 (SHOULD)** — Une ombre est associée à un mouvement : elle accompagne l'apparition d'un superposé (fade + translation 4 px, `duration.base`, `easing.entry`). Un élément statique ne « respire » pas (pas d'ombre animée en boucle).
- **SHADOW-006 (MUST)** — L'overlay des niveaux 4 est `rgba(11,14,20,0.60)`, sans flou (backdrop-blur autorisé à 8 px maximum sur la command palette uniquement).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| SHADOW-001/002 | Voir tokens/README.md §7 | MUST |
| SHADOW-003 | Cinq niveaux fermés | MUST |
| SHADOW-004 | Ombres neutres, pas de glow | MUST |
| SHADOW-005 | Ombre associée au mouvement | SHOULD |
| SHADOW-006 | Overlay standardisé | MUST |
