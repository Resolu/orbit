# Fondations — Espacements

Échelle : `tokens/README.md` §4 (`space.*`, base 4 px). Ce fichier définit comment composer.

## 1. Principe

L'espace est l'outil premier de hiérarchie — avant les couleurs et les bordures. Deux éléments liés sont proches ; deux groupes sont séparés par un espace plus grand que l'espace interne du groupe (loi de proximité appliquée strictement).

- **SPACE-002 (MUST)** — Espacement interne d'un conteneur < espacement entre conteneurs frères. Si un panneau a un padding de 16 px, l'écart entre deux panneaux est ≥ 16 px (en pratique 24 px, `space.6`).
- **SPACE-003 (MUST)** — Échelle d'espacement fermée : uniquement les valeurs `space.*`. Interdit : 10 px (`space.2half` n'existe pas), 14 px, 18 px, 28 px, 36 px.

## 2. Valeurs par défaut par contexte

| Contexte | Valeur | Token |
|---|---|---|
| Gouttière de vue (entre contenu et bords) | 24 px (16 px en compact) | `layout.gutter` |
| Écart vertical entre sections d'une vue | 24 px | `space.6` |
| Écart entre cartes d'une grille | 16 px | `space.4` |
| Padding interne de carte | 16 px (12 px compact) | `layout.card.padding` |
| Padding interne de panneau | 16 px | `space.4` |
| Écart label → champ de formulaire | 6 px | `space.1half` |
| Écart entre champs d'un formulaire | 16 px | `space.4` |
| Écart entre groupes de champs | 24 px | `space.6` |
| Écart icône → texte (bouton, item de menu) | 8 px | `space.2` |
| Écart texte → badge associé | 8 px | `space.2` |
| Padding d'un item de menu / de liste | 8 px vertical, 12 px horizontal | `space.2` / `space.3` |
| Écart entre lignes d'un tableau | 0 (séparées par `color.border.subtle`) | — |
| Padding de cellule de tableau | 8 px vertical, 12 px horizontal (compact : 4/8) | `space.2`/`space.3` |
| Écart boutons d'un groupe d'actions | 8 px | `space.2` |
| Écart entre deux zones d'une vue séparées par un divider | 24 px de part et d'autre | `space.6` |

- **SPACE-004 (MUST)** — Tout écart icône-texte dans un élément interactif est de 8 px (`space.2`), uniforme dans toute l'application.
- **SPACE-005 (SHOULD)** — Les marges négatives sont interdites, exception faite des correctifs d'alignement optique d'icônes (≤ 2 px).

## 3. Densité

Orbit propose trois densités globales, sélectionnables par l'utilisateur (voir patterns denses) : **compact** (`layout.row.height.compact`, padding 12 px), **default** (36 px, 16 px), **comfortable** (44 px). Un composant de liste ou de tableau DOIT implémenter les trois via les tokens `layout.row.*` et `layout.card.padding*` — jamais une hauteur codée en dur.

- **SPACE-006 (MUST)** — Hauteurs de ligne et de contrôle issues uniquement de `layout.row.*` et `layout.control.*`. Une ligne de tableau de 33 px est un défaut.

## 4. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| SPACE-001 | Échelle fermée, multiples de 4 | MUST |
| SPACE-002 | Interne < inter-groupes | MUST |
| SPACE-003 | Pas de valeurs hors échelle | MUST |
| SPACE-004 | Icône-texte = 8 px | MUST |
| SPACE-005 | Marges négatives interdites | SHOULD |
| SPACE-006 | Hauteurs issues des tokens layout.* | MUST |
