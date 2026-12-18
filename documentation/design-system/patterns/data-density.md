# Patterns — Densité de données

Tableaux volumineux, logs temps réel, listes virtualisées, exports massifs. Composants : Data Table, Log Viewer, Activity Feed. Références : LAYOUT-BP-002 (colonnes primary/secondary), SPACE-006 (hauteurs de ligne), TYPO-001/007/008, DASH-008.

## 1. Tableaux volumineux

- **DATA-001 (MUST)** — Virtualisation obligatoire au-delà de 200 lignes rendues : seules les lignes visibles (+ marge de 10 lignes) sont montées dans le DOM. Une table non virtualisée qui reçoit 1 000 lignes est un défaut de performance bloquant. Le scroll reste fluide et la hauteur totale de la liste est conservée (pas de saut de scroll).
- **DATA-002 (MUST)** — Chargement par pages de 50 / 100 / 250 lignes (sélecteur de taille en pied de table, 50 par défaut) OU scroll infini, selon la nature de la vue : pagination pour les vues de consultation et de comparaison (agents, builds), scroll infini pour les vues de flux (events, logs consultés). Jamais les deux mécanismes dans la même table. Le pied de table affiche toujours le total : « 1 247 rows ».
- **DATA-003 (MUST)** — Au-delà de 50 lignes, tri (sur au moins les colonnes `primary`) et filtres sont obligatoires. Tri : clic sur en-tête, indicateur flèche, tri par défaut documenté par vue. Filtres : barre de filtres du header de vue (DASH-001) ou filtres de colonne ; les filtres actifs sont visibles en permanence (chips, `type.caption`).
- **DATA-004 (MUST)** — Colonnes `primary` (jamais masquées) et `secondary` (masquées en régime compact) selon LAYOUT-BP-002. Sélection multiple : checkbox en colonne `primary` (colonne 36 px), compteurs « 3 selected » + barre d'actions en masse (bulk actions) apparaissant dans le pied ou le header de table, jamais un menu caché. Les lignes font `layout.row.height.default` (36 px) ou `.compact` (28 px) selon la densité (SPACE-006), cellules padding `space.2`/`space.3`.

## 2. Logs temps réel

Le Log Viewer pose son contenu sur `background.inset` (COLOR-009), texte `type.mono.md`, lignes de `layout.row.height.compact` (28 px).

- **DATA-005 (MUST)** — Auto-scroll intelligent : la vue suit la fin du flux tant que l'utilisateur est à ≤ 1 écran du bas ; dès qu'il scrolle vers le haut, le suivi se coupe immédiatement (aucun déplacement forcé) et un bouton flottant « Resume follow » apparaît en bas à droite de la zone (badge du nombre de nouvelles lignes, `type.micro`). Clic = retour à la fin + reprise du suivi. Une nouvelle ligne entrante s'anime seule (ANIM-011), jamais le contenu existant.
- **DATA-006 (MUST)** — Le buffer du Log Viewer est plafonné à 10 000 lignes : au-delà, les plus anciennes sont évacuées et remplacées par une ligne d'en-tête persistante « 4 230 older lines trimmed — load full history ». La recherche (Cmd/Ctrl+F local, voir SEARCH-001) et le filtre par niveau (trace/debug/info/warn/error, chips de filtre en tête de zone, niveaux colorés selon COLOR-STATE) sont toujours disponibles, même en flux actif.
- **DATA-007 (MUST)** — Timestamps des logs : relatifs (« 2m ago », `type.caption`) par défaut, absolus au survol en tooltip (ISO 8601, `font.mono`, TIME-001/TIME-002). Colonne timestamp figée (sticky gauche) pour rester visible lors du scroll horizontal éventuel.

## 3. Listes virtualisées et exports

- **DATA-008 (MUST)** — Toute liste (Data List, Activity Feed, résultats de recherche) applique DATA-001 au-delà de 200 items : même seuil, même marge, même exigence de fluidité. Les listes groupées virtualisent par groupe (les en-têtes de groupe restent collants avec `z.sticky`).
- **DATA-009 (MUST)** — Un export volumineux (> 1 000 lignes ou > 2 s estimées) est traité comme une opération très longue (ASYNC-006) : déclenchement immédiat, indicateur de progression dans le panneau d'activités, toast à la fin avec action « Reveal file ». Le bouton d'export ne devient jamais bloquant (pas d'état loading longue durée sur le bouton) ; il est désactivé pendant l'export en cours avec tooltip « Export in progress ».

## 4. Compositions documentées (pas de nouveaux composants)

Les deux éléments d'interface ci-dessus ne sont pas des composants du catalogue : ce sont des **compositions documentées de composants existants** (COMP-USE-001/002), implémentées uniquement avec les composants et tokens listés.

- **Chips de filtres actifs** (DATA-003, DATA-006) : Badge (BADGE-001..003) en variante cliquable/filtre (BADGE-004), libellé `type.caption` ; retrait du filtre par Icon Button de fermeture (BTN-008, `aria-label` obligatoire) ; couleur selon COLOR-STATE-001 quand la chip porte un niveau (LOG).
- **Bouton flottant « Resume follow »** (DATA-005) : Button compact (BTN-001..003) portant un Badge de compteur (BADGE-003, pill `radius.full`), flottant en bas à droite de la zone, au-dessus du contenu (superposition conforme LAYOUT-Z-001) ; disparaît au retour en fin de flux (reprise du suivi).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| DATA-001 | Virtualisation obligatoire > 200 lignes | MUST |
| DATA-002 | Pagination 50/100/250 ou scroll infini, jamais les deux | MUST |
| DATA-003 | Tri + filtres obligatoires > 50 lignes | MUST |
| DATA-004 | Colonnes primary/secondary, sélection multiple avec bulk actions | MUST |
| DATA-005 | Auto-scroll intelligent + bouton « Resume follow » | MUST |
| DATA-006 | Buffer 10 000 lignes, recherche et filtre par niveau toujours actifs | MUST |
| DATA-007 | Timestamps relatifs, absolu en tooltip | MUST |
| DATA-008 | Virtualisation des listes > 200 items | MUST |
| DATA-009 | Gros exports : opération très longue, bouton non bloquant | MUST |
