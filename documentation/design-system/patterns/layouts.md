# Patterns — Layouts et navigation

Architecture de l'espace écran d'Orbit. Les tokens dimensionnels sont définis dans `tokens/README.md` §9-§11 ; ce fichier fixe comment ils se combinent. Références : LAYOUT-BP-001, LAYOUT-BP-002, LAYOUT-Z-001, UX-004, SURF-001 à SURF-008.

## 1. Cadre global

La fenêtre Orbit est un cadre fixe, jamais une page scrollante :

- **Header global** : hauteur `layout.header.height` (48 px), pleine largeur, posé au-dessus du contenu (`z.sidebar` et au-delà selon les couches). Il contient : raccourci command palette visible en permanence (SEARCH-001), breadcrumb ou titre de vue, contrôles globaux. Il ne scrolle jamais.
- **Sidebar principale** : largeur `layout.sidebar.width.expanded` (240 px) ou `layout.sidebar.width.collapsed` (56 px). Pleine hauteur sous le header, fond `surface.primary`, bordure droite `color.border.subtle`. Elle contient la navigation primaire uniquement.
- **Zone contenu** : tout le reste. Elle héberge la vue courante, elle-même découpée en zones internes scrollables.

- **LAYOUT-010 (MUST)** — Le cadre (header 48 px + sidebar 240/56 px) est structurel, fourni par le shell de l'application. Aucun plugin ni aucune vue ne peut le remplacer, le masquer ou en modifier les dimensions. La sidebar est collapsée/dépliée par l'utilisateur uniquement.

## 2. Structure standard d'une vue

Toute vue suit cette anatomy, de haut en bas :

1. **Header de vue** : titre (`type.title.xl` pour une vue racine, `type.title.md` pour une sous-vue en tab), à gauche ; actions principales (max 3, voir UX-013), à droite. Hauteur implicite : contenu + `space.4` vertical, pas de bandeau coloré.
2. **Barre de filtres ou de tabs** (si applicable) : hauteur `layout.control.height.md` + `space.2` de marge.
3. **Contenu** : sections espacées de `space.6`, gouttière `layout.gutter` (24 px, 16 px en compact).
4. **Side panel** (optionnel) : `layout.panel.width.default` (320 px) ou `layout.panel.width.wide` (480 px), ancré à droite, niveau 3 (`shadow.md`, `z.panel`).

- **LAYOUT-011 (MUST)** — Une vue a au plus un side panel ouvert par côté. Un panneau ouvert ne pousse pas le contenu en-dessous d'une largeur illisible : sous `layout.panel.min` + largeur utile, le panneau passe en overlay (`shadow.md`, fermeture `Escape` et clic extérieur, SURF-009).
- **LAYOUT-012 (MAY)** — Une nav secondaire (`layout.secondary-nav.width`, 200 px) peut compléter la sidebar dans les vues à deux niveaux (ex. paramètres). En régime compact elle est remplacée par des tabs horizontales (LAYOUT-015).

## 3. Colonnes et redimensionnement

- **LAYOUT-013 (MUST)** — Un panneau redimensionnable respecte : largeur minimale `layout.panel.min` (280 px), largeur maximale 50 % de la zone contenu, poignée de 4 px visible au survol (curseur `col-resize`, hit-zone 8 px, feedback : `color.border.focus` 2 px sur la poignée pendant le drag). Double-clic sur la poignée = reset à la valeur par défaut du token (`layout.panel.width.default`). La largeur choisie est persistée par vue et par utilisateur (LAYOUT-014).
- **LAYOUT-014 (MUST)** — Les préférences de layout sont persistées par utilisateur et par vue : densité (compact/default/comfortable), état de la sidebar (repliée ou non), panneaux ouverts et leurs largeurs, tab active, scroll et sélection (UX-004). Elles sont restaurées au démarrage et au retour sur la vue. Les filtres et tris suivent la même persistance.

## 4. Régimes de largeur

| Régime | Comportements imposés |
|---|---|
| Compact < 1280 | Sidebar collapsée par défaut (56 px), nav secondaire en tabs, colonnes `secondary` des tables masquées (LAYOUT-BP-002), gouttière 16 px, `layout.card.padding.compact` |
| Regular 1280–1919 | Régime nominal, valeurs de tokens par défaut |
| Wide ≥ 1920 | Side panels ouverts par défaut quand la vue en définit un ; contenu borné par `layout.content.max` (1440 px) ou étendu si la vue est data-dense |

- **LAYOUT-015 (MUST)** — En régime compact, la sidebar est collapsée par défaut (l'utilisateur peut la déplier en overlay), la navigation secondaire devient des tabs horizontales sous le header de vue, et les colonnes `secondary` des tables sont masquées (LAYOUT-BP-002). Aucune vue ne doit dépendre d'un élément visible uniquement en régime regular (LAYOUT-BP-001).

## 5. Fenêtres secondaires

Orbit peut ouvrir des fenêtres OS détachées (logs d'un agent, preview, outils). Règles :

- **LAYOUT-016 (MUST)** — Une fenêtre secondaire utilise exactement les mêmes tokens que la fenêtre principale (thème, surfaces, densité). Elle est toujours maintenue au-dessus de la fenêtre principale (always-on-top) et porte son propre titre. Elle n'est jamais modale-bloquante : la fenêtre principale reste interactive. Exception : une confirmation destructrice (UX-005) reste un dialogue modal dans la fenêtre propriétaire, jamais une fenêtre secondaire.

## 6. Scroll et largeurs minimales

- **LAYOUT-017 (MUST)** — Chaque zone scrolle indépendamment (contenu de vue, panneau, liste, tableau). Le scroll de page globale est interdit : le shell ne scrolle jamais, seul le contenu interne des zones le fait. Les en-têtes de table et de liste sticky utilisent `z.sticky`. Un masque de fondu (COLOR-005) signale la continuation en haut et en bas de chaque zone scrollable.
- **LAYOUT-018 (MUST)** — À la largeur minimale supportée `layout.window.min` (1024 × 720), aucune zone ne descend sous `layout.panel.min`, aucun tableau ne provoque de scroll horizontal par défaut (LAYOUT-BP-002), et tout reste opérable (LAYOUT-BP-001). En dessous de 1024 px, l'application affiche l'invite d'agrandissement au lieu d'un rendu cassé.

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| LAYOUT-010 | Cadre global structurel, non substituable | MUST |
| LAYOUT-011 | Un side panel par côté, bascule en overlay si trop étroit | MUST |
| LAYOUT-012 | Nav secondaire 200 px optionnelle | MAY |
| LAYOUT-013 | Redimensionnement : min 280 px, poignée 4 px, double-clic reset | MUST |
| LAYOUT-014 | Persistance des préférences par utilisateur et par vue | MUST |
| LAYOUT-015 | Régime compact : sidebar collapsée, tabs, colonnes secondary masquées | MUST |
| LAYOUT-016 | Fenêtres secondaires : mêmes tokens, always-on-top, jamais bloquantes | MUST |
| LAYOUT-017 | Scroll indépendant par zone, pas de scroll de page | MUST |
| LAYOUT-018 | Rien ne casse à 1024 px, min layout.panel.min respecté | MUST |
