# Fondations — Typographie

Échelle, tokens et contrastes : `tokens/README.md` §3. Ce fichier définit l'usage des deux familles et les règles de composition.

## 1. Deux familles, deux mondes

| | `font.sans` — Inter | `font.mono` — JetBrains Mono |
|---|---|---|
| Usage | Titres, paragraphes, boutons, menus, nav, formulaires, tableaux, aide | Code, logs, IDs, hashes, métriques, commandes, valeurs de config, timestamps, chemins |
| Interdit sur | — | Texte de narration, labels de formulaires, boutons, navigation |

- **TYPO-001 (MUST)** — Toute donnée technique identifiable (ID, hash, SHA, nom de branche, nom de build, chemin, commande, URL interne, timestamp) est rendue en `font.mono`. L'utilisateur doit pouvoir distinguer en un coup d'œil une donnée à copier d'un texte à lire.
- **TYPO-002 (MUST)** — Inversement, JetBrains Mono est interdite sur les libellés d'interface (boutons, labels, menus, titres). Une UI entièrement en monospace est un défaut.
- **TYPO-003 (SHOULD)** — Une valeur technique copiable est rendue avec `mono.md` (ou `mono.sm` dans les tableaux denses), et dans la mesure du possible avec un bouton « copier » au hover (voir patterns/keyboard-and-search.md pour le raccourci global).

## 2. Règles de composition

- **TYPO-004 (MUST)** — Hiérarchie par taille et graisse, jamais par couleur exotique : la déclinaison visuelle d'un titre passe par `type.title.*` + `color.text.primary`, un sous-texte par `type.body.*` + `color.text.secondary`. Mettre un titre en accent est interdit hors lien.
- **TYPO-005 (MUST)** — Un saut hiérarchique visible exige au minimum 2 niveaux de l'échelle (ex. `title.md` sur `body.md`). `title.sm` au-dessus de `body.md` ne constitue pas une hiérarchie suffisante sans renfort (majuscules, spacing).
- **TYPO-006 (MUST)** — Largeur de lecture : un paragraphe est limité à 75 caractères maximum (`max-width` ≈ 640 px en `body.md`). Les vues de contenu (documentation, paramètres) utilisent `layout.content.max`.
- **TYPO-007 (MUST)** — Troncature : une valeur longue (ID, URL, chemin) est tronquée au milieu (`prefix…suffix`) en conservant 8 caractères visibles de chaque côté minimum, avec le texte complet en tooltip. Troncature en fin (`prefix…`) réservée aux titres.
- **TYPO-008 (MUST)** — Nombres et métriques en tableaux et metric cards sont alignés à droite, en `font.mono`, avec `font-variant-numeric: tabular-nums`.
- **TYPO-009 (SHOULD)** — Les graisses 700 et plus sont interdites : la graisse maximale d'Orbit est 600.
- **TYPO-010 (MUST)** — Le texte est toujours sélectionnable là où il est informatif (logs, IDs, messages d'erreur). `user-select: none` réservé aux éléments d'action (boutons, items de menu).

## 3. Cas d'usage par niveau

| Niveau | Usage typique |
|---|---|
| `type.display` | Titre d'une vue racine (ex. « Agents ») — un seul par vue |
| `type.title.xl` / `title.lg` | Titre de modale, de panneau, de section majeure |
| `type.title.md` | Titre de carte, de section dans un formulaire |
| `type.title.sm` | En-tête de colonne de table, titre de groupe compact |
| `type.body.md` | Texte par défaut de toute l'application |
| `type.body.sm` | Descriptions secondaires, texte dense |
| `type.caption` | Unités, aide, timestamps relatifs, métadonnées |
| `type.label` | Labels de champ, en-têtes de colonnes, libellés de groupe |
| `type.button` | Libellés de boutons, items de menu, items de liste interactive |
| `type.micro` | Badge compact, compteur dans une pastille |
| `type.mono.md` | Valeur technique par défaut, lignes de log |
| `type.mono.sm` | Hash, ID dans un tableau dense |

## 4. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| TYPO-001 | Données techniques en mono | MUST |
| TYPO-002 | Mono interdite sur les libellés d'interface | MUST |
| TYPO-003 | Valeurs techniques copiables | SHOULD |
| TYPO-004 | Hiérarchie par taille/graisse, pas par couleur | MUST |
| TYPO-005 | Saut hiérarchique = 2 niveaux minimum | MUST |
| TYPO-006 | 75 caractères max par ligne de lecture | MUST |
| TYPO-007 | Troncature centrale des valeurs longues + tooltip | MUST |
| TYPO-008 | Nombres alignés à droite, tabular-nums | MUST |
| TYPO-009 | Graisse max 600 | SHOULD |
| TYPO-010 | Texte informatif sélectionnable | MUST |
| TYPO-SCALE-001/002 | Voir tokens/README.md §3 | MUST |
