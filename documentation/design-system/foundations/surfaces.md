# Fondations — Surfaces

Style retenu : **Surfaces structurées**. L'interface s'organise en surfaces différenciées par leur fond et une bordure fine, avec une hiérarchie de profondeur limitée à cinq niveaux. Les ombres sont traitées dans `foundations/shadows.md`.

## 1. Les cinq niveaux de profondeur

| Niveau | Nom | Fond | Bordure | Ombre | Exemples |
|---|---|---|---|---|---|
| 0 | Fond | `background.primary` | — | — | Fenêtre, fond de vue |
| 0i | Puits | `background.inset` | `color.border.subtle` | — | Logs, code, terminal |
| 1 | Surface | `surface.primary` | `color.border.default` | none | Cartes, panneaux, tables |
| 2–3 | Superposé attaché/flottant | `surface.secondary` | `color.border.default` | `shadow.sm`/`md` | Menus, popovers, dropdowns, tooltips, side panels |
| 4 | Bloquant | `surface.secondary` | `color.border.default` | `shadow.lg` + overlay `rgba(11,14,20,0.60)` | Dialogues modaux, command palette |

- **SURF-001 (MUST)** — Une surface de niveau 1 est toujours identifiable par fond + bordure, sans ombre. L'imbrication autorisée est limitée à 2 niveaux de surface (fond → surface → surface secondaire). Au-delà, restructurer : le contenu du deuxième niveau est posé directement sur la surface avec des séparateurs `color.border.subtle`.
- **SURF-002 (MUST)** — Une carte dans une carte est interdite. Un groupe à l'intérieur d'une carte est délimité par : un titre `type.label` en `text.secondary`, un `color.border.subtle` horizontal, ou un fond `surface.hover` pour les items interactifs — pas par un nouveau conteneur bordé.
- **SURF-003 (MUST)** — L'overlay bloquant est `rgba(11,14,20,0.60)` (jamais plus opaque : l'utilisateur doit percevoir le contexte qu'il quitte), non interactif, et ferme la modale sur clic pour les confirmations non destructives (voir feedback.md pour les exceptions).
- **SURF-004 (MUST)** — Hover d'un élément interactif posé sur une surface : `surface.hover` (#252D37). Hover d'une surface elle-même (carte cliquable) : `surface.hover` également. Active/pressed : `surface.active` (#2A333F).
- **SURF-005 (MUST)** — Sélection : fond `surface.selected` (#1A2340) + barre gauche 2 px `color.action.primary.bg` + bordure `color.border.selected`. Un seul élément sélectionné à la fois par liste, sauf sélection multiple explicite (checkbox).
- **SURF-006 (SHOULD)** — Chaque zone d'une vue a un rôle de surface clair. Si une zone n'apporte ni regroupement ni interaction, elle reste posée sur le fond — ne pas l'encarter « pour faire propre ».

## 2. Règles d'organisation

- **SURF-007 (MUST)** — Une vue ne commence pas par une carte pleine page. Les vues racine posent leur contenu sur `background.primary` et n'encartent que ce qui regroupe (une liste d'agents, un formulaire, un ensemble de métriques).
- **SURF-008 (SHOULD)** — Limite indicative : une vue contient 1 à 4 surfaces de niveau 1 visibles simultanément. Au-delà, préférer une structure en colonnes/panneaux ou des tabs.
- **SURF-009 (MUST)** — Les surfaces superposées (niveau 2+) ferment sur `Escape` et sur clic extérieur, sauf modales destructrices (confirmation requise explicite).

## 3. Exemples

Correct — vue « Agents » :
> Header global 48 px, liste des agents posée sur une surface de niveau 1 pleine hauteur, détails de l'agent sélectionné dans un side panel de niveau 3. Aucune carte imbriquée dans la liste : chaque agent est une ligne de 36 px.

Incorrect :
> Chaque agent dans sa propre carte, chaque carte contenant une carte « métriques » — SURF-002 violé, hiérarchie illisible.

## 4. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| SURF-001 | Identification fond+bordure, imbrication max 2 niveaux | MUST |
| SURF-002 | Pas de carte dans une carte | MUST |
| SURF-003 | Overlay 60 %, non interactif | MUST |
| SURF-004 | Hover/active standardisés | MUST |
| SURF-005 | Rendu de la sélection | MUST |
| SURF-006 | Ne pas encarter sans fonction | SHOULD |
| SURF-007 | Pas de carte pleine page en vue racine | MUST |
| SURF-008 | 1–4 surfaces par vue | SHOULD |
| SURF-009 | Fermeture des superposés | MUST |
