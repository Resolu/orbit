# Patterns — Dashboards et supervision

Composition des vues de supervision (agents, builds, workflows, métriques). Composants référencés : Metric Card, Status Indicator (COLOR-STATE-001), Table, Data List. Références : DASH se base sur LAYOUT-011 (header de vue), TYPO-008, ANIM-011, UX-006.

## 1. Header de vue

Structure imposée, de gauche à droite : titre de vue (`type.title.xl`) — filtres (Select, Date Range, Search Input) — actions (refresh, export, action primaire unique). Les filtres sont des contrôles `layout.control.height.md`, espacés de `space.2`, alignés sur le header de vue défini dans patterns/layouts.md §2.

- **DASH-001 (MUST)** — Le header d'un dashboard contient, dans cet ordre : titre, zone de filtres, zone d'actions. Le bouton de rafraîchissement manuel (`refresh-cw`, Icon Button avec tooltip, ICON-005) est toujours présent et toujours à la même position (extrémité droite du groupe filtres). L'action primaire est unique (COLOR-002).

## 2. Zones de métriques

Les metric cards forment la première section, sous le header :

- Grille responsive : 2 à 6 cards par ligne selon la largeur, gap `space.4` (16 px), padding interne `layout.card.padding`, `radius.lg`, fond `surface.primary`, bordure `color.border.default` (niveau 1, sans ombre — SHADOW-001).
- Chaque card : libellé (`type.label`, `text.secondary`), valeur (`type.title.xl`, `font.mono`, `tabular-nums`, TYPO-008), variation ou état (badge ou `color.feedback.*.fg`).

- **DASH-002 (MUST)** — Un dashboard affiche au maximum 6 metric cards dans sa zone haute, sur une seule rangée en régime regular. Au-delà, les métriques supplémentaires vont dans une section secondaire sous le contenu principal ou dans le side panel. Une rangée de cards ne dépasse jamais la largeur sans scroll : elles rétrécissent jusqu'à une largeur minimale de 160 px puis passent à la rangée suivante.
- **DASH-003 (MUST)** — Une metric card est un affichage, pas un conteneur : ni liste, ni graphique multi-séries, ni carte imbriquée (SURF-002). Une métrique qui demande de l'exploration devient un lien (`text.link`) vers la vue détaillée.

## 3. Contenu principal

Une seule zone principale dominante sous les métriques : Table (données tabulaires), Data List (objets), ou Activity Feed (flux d'événements). Elle occupe la hauteur restante et scrolle indépendamment (LAYOUT-017). Les règles de densité, tri et virtualisation sont dans patterns/data-density.md (DATA-001 à DATA-004).

- **DASH-004 (MUST)** — Un dashboard a exactement une zone de contenu principal. Pas de mosaïque de widgets concurrents de même poids : si deux contenus coexistent, l'un est principal (pleine hauteur) et l'autre secondaire (side panel ou section réduite).

## 4. Rafraîchissement des données

- **DASH-005 (MUST)** — Le polling par défaut est de 30 s, configurable par vue dans une fourchette de 5 s à 300 s (pas de valeur hors fourchette, pas de polling < 5 s). La configuration est persistée par vue (LAYOUT-014). Aucune vue n'impose un rafraîchissement sans possibilité de le désactiver.
- **DASH-006 (MUST)** — L'indicateur de fraîcheur « Updated Xs ago » est obligatoire dans tout dashboard alimenté par polling. Rendu en `type.caption`, `color.text.muted`, à côté du bouton refresh, mis à jour chaque seconde, tooltip au survol donnant l'horodatage absolu (TIME-002). En cas d'échec de rafraîchissement, il passe à `color.feedback.warning.fg` avec libellé « Update failed » (COLOR-STATE-002).
- **DASH-007 (MUST)** — Le rafraîchissement manuel est toujours disponible, y compris pendant un polling actif ; il réinitialise le compteur de polling. Un refresh en cours désactive le bouton (état loading, pas de spam de requêtes) et ne bloque jamais la navigation (ASYNC-002).
- **DASH-008 (MUST)** — Jamais de re-render complet animé lors d'un rafraîchissement : seules les lignes ou valeurs changées sont mises à jour (ANIM-011 — nouvel élément : fade + translation 4 px, `duration.base` ; ligne modifiée : flash de fond `rgba(state.dot, 0.12)` pendant 1 s maximum, sans déplacement). Le scroll, la sélection et les filtres de l'utilisateur sont préservés pendant le refresh.

## 5. Vues par défaut des plugins

Un plugin peut déclarer une vue de dashboard dans son manifeste. Elle est rendue dans la zone contenu standard, sous le cadre global (LAYOUT-010).

- **DASH-009 (MUST)** — La vue par défaut d'un plugin suit intégralement ces règles (DASH-001 à DASH-008) : même structure de header, mêmes tokens, mêmes comportements de polling et de refresh. Un plugin ne définit pas son propre régime de rafraîchissement en dehors de la fourchette de DASH-005. La contribution du plugin est isolée par Error Boundary (ERR-006).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| DASH-001 | Header : titre, filtres, actions, refresh fixe à droite | MUST |
| DASH-002 | Max 6 metric cards en haut, grille responsive, min 160 px | MUST |
| DASH-003 | Metric card = affichage pur, pas de conteneur imbriqué | MUST |
| DASH-004 | Une seule zone de contenu principal | MUST |
| DASH-005 | Polling 30 s par défaut, configurable 5-300 s, par vue | MUST |
| DASH-006 | Indicateur « Updated Xs ago » obligatoire | MUST |
| DASH-007 | Refresh manuel toujours disponible, jamais bloquant | MUST |
| DASH-008 | Refresh sans re-render animé global, seules les lignes changées bougent | MUST |
| DASH-009 | Vues plugin conformes aux mêmes règles | MUST |
