# Principes visuels

Découlent de l'identité (`principles/identity.md`) et s'appliquent à toute surface rendue dans Orbit, y compris les plugins.

- **VIS-001 (MUST)** — Une interface se lit en trois plans : fond (§ niveau 0), contenu, superposés. Chaque élément appartient à un plan défini dans foundations/surfaces.md ; un élément hors plan est un défaut.
- **VIS-002 (MUST)** — Alignement : tout élément s'aligne sur une grille implicite de 4 px. Pas d'alignement « au pixel près » hors échelle (ex. marge de 18 px).
- **VIS-003 (MUST)** — Une donnée sans fonction d'affichage claire (lecture, action, état) n'est pas affichée. La densité d'Orbit vient du contenu réel, pas du remplissage.
- **VIS-004 (MUST)** — Symétrie de densité : deux zones comparables (deux colonnes de métriques, deux listes) utilisent les mêmes hauteurs de ligne et paddings. L'asymétrie de densité dans une même vue est un défaut.
- **VIS-005 (SHOULD)** — Les valeurs importantes d'une vue sont lisibles sans scroll pour un viewport 1280 × 800 en régime regular ; le reste est accessible par navigation, tabs ou scroll assumé.
- **VIS-006 (MUST)** — Pas de stylisation locale : tout effet visuel (ombre, tint, bordure, coin arrondi) provient des fondations. Un style « un peu différent » est un défaut, pas une personnalité.
- **VIS-007 (MUST)** — Rendu déterministe : le même composant avec les mêmes props produit le même rendu partout dans l'application. La variation ne vient que des variantes documentées du composant.
- **VIS-008 (SHOULD)** — Le vide est un outil : `space.8` (32 px) minimum entre un titre de vue et son contenu, `space.6` entre sections. Un écran sans respiration est un défaut même s'il est dense.
- **VIS-009 (MUST)** — Les états hover/active/focus/disabled/read-only sont implémentés pour tout élément interactif, selon les définitions de foundations/surfaces.md §SURF-004 et du composant concerné. Un élément interactif sans les cinq états est un défaut.

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| VIS-001 | Trois plans | MUST |
| VIS-002 | Grille implicite 4 px | MUST |
| VIS-003 | Pas de donnée sans fonction | MUST |
| VIS-004 | Densité symétrique | MUST |
| VIS-005 | Contenu critique sans scroll | SHOULD |
| VIS-006 | Pas de stylisation locale | MUST |
| VIS-007 | Rendu déterministe | MUST |
| VIS-008 | Le vide comme outil | SHOULD |
| VIS-009 | Cinq états interactifs obligatoires | MUST |
