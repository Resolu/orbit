# Cards

Surfaces de niveau 1 : Card, Panel, Metric Card. Fondations : SURF-001/002, BORD-001, SHADOW-001.

## 1. Card

**1 Objectif** — Regrouper un contenu homogène dans une surface identifiable (SURF-001).
**2 Cas d'utilisation** — Carte de résumé d'un agent, bloc de configuration, vignette de résultat.
**3 Variantes** — Statique (non interactive) ; cliquable (navigue, carte entière) ; avec header / footer ; compacte (`layout.card.padding.compact`).
**4 Dimensions** — Radius `radius.lg` ; padding interne `layout.card.padding` (16 px) ou `layout.card.padding.compact` (12 px) ; bordure 1 px `color.border.default` ; aucune ombre (SHADOW-001, niveau 1).
**5 Espacements** — Interne : cf. §4. Entre cartes d'une grille : `space.4`. Entre titre et contenu : `space.3`. Header/footer séparés par divider `color.border.subtle` avec `space.3` de part et d'autre (BORD-003).
**6 Couleurs** — Fond `color.surface.primary`, texte `color.text.primary`, bordure `color.border.default`. Cliquable hover : fond `color.surface.hover` (SURF-004). En erreur : bordure `color.feedback.error.border` (BORD-005). Sélectionnée : bordure `color.border.selected` 2 px.
**7 Typographie** — Titre : `type.title.md` ; sous-titre : `type.caption` `color.text.muted` ; contenu : `type.body.md` ou `type.body.sm`.
**8 États** — Statique : default seulement (+ error si état d'échec). Cliquable : hover `color.surface.hover`, active `color.surface.active`, focus anneau A11Y-005 (carte focusable, `Enter` active), selected : bordure 2 px `color.border.selected`. Loading : Skeleton Loader en contenu (data-display.md). Disabled : n'existe pas pour une carte ; contenu non applicable = Empty State.
**9 Interactions** — Cliquable : carte entière = une cible, `Enter`/`Space` activent, rôle `button` ou lien selon la destination. Actions internes (boutons, liens) restent des éléments focusables distincts : `Tab` s'arrête dessus, pas de nesting bouton dans bouton.
**10 Responsive** — Grilles : 3 colonnes en wide, 2 en regular, 1 en compact ; largeurs égales, écart `space.4`.
**11 Erreurs à éviter** — Incorrect : carte dans une carte (SURF-002) ; correct : groupe délimité par header `type.label` + divider. Incorrect : carte avec `shadow.md` (SHADOW-001) ; correct : bordure seule.

- **CARD-001 (MUST)** — Fond `color.surface.primary` + bordure 1 px `color.border.default` + radius `radius.lg` + padding `layout.card.padding` ; aucune ombre (SHADOW-001, SURF-001).
- **CARD-002 (MUST)** — Cliquable : hover `color.surface.hover` (SURF-004), focus anneau A11Y-005, `Enter`/`Space` activent, sélection : bordure 2 px `color.border.selected`.
- **CARD-003 (MUST)** — Interdiction de nesting : pas de carte dans une carte, pas de conteneur bordé à l'intérieur d'une carte (SURF-002).
- **CARD-004 (MUST)** — Carte en échec : bordure `color.feedback.error.border` + glyphe d'état dans le header (BORD-005, COLOR-006).
- **CARD-005 (SHOULD)** — Titre en `type.title.md` `color.text.primary`, jamais en accent (TYPO-004).

## 2. Panel

**1 Objectif** — Surface structurelle d'une vue : colonne, zone principale, side panel. Le Panel structure, la Card illustre.
**2 Cas d'utilisation** — Liste principale + side panel inspector (`layout.panel.width.default`) ; panneau de logs pleine hauteur.
**3 Variantes** — Standard (avec header) ; pleine hauteur sans header ; side panel (niveau 3, superposé) ; redimensionnable (poignée 4 px).
**4 Dimensions** — Radius `radius.lg` pour un panel posé sur le fond ; side panel : radius `radius.xl`, ombre `shadow.md`, `z.panel`. Header : hauteur 48 px (`layout.header.height`), divider `color.border.subtle`. Padding interne `space.4`.
**5 Espacements** — Header : padding horizontal `space.4` ; écart header-contenu : divider + `space.3`. Poignée de resize : 4 px de large, zone de saisie 8 px.
**6 Couleurs** — Posé : `color.surface.primary` + `color.border.default` ; side panel : `color.surface.secondary` + `color.border.default` + `shadow.md` (SURF-001 §1). Header de side panel : fond identique, titre `color.text.primary`.
**7 Typographie** — Titre de panel : `type.title.lg` (side panel), `type.title.md` (standard).
**8 États** — Posé : default, error (CARD-004). Side panel : open/close animés (`slide-panel`, `duration.slow`, ANIM-014), focus piégé A11Y-006, `Escape` ferme (SURF-009), focus restitué au déclencheur. Redimensionnable : largeur clampée entre `layout.panel.min` (280 px) et `layout.panel.width.wide` (480 px).
**9 Interactions** — Poignée : drag + flèches gauche/droite ±16 px au clavier (A11Y-016, UX-011), `Escape` pendant le drag annule. Double-clic sur la poignée : réinitialise à la largeur par défaut.
**10 Responsive** — Compact : side panel devient plein écran ou drawer ; Regular : `layout.panel.width.default` ; Wide : `layout.panel.width.wide` possible.
**11 Erreurs à éviter** — Incorrect : panel posé avec `shadow.sm` (SHADOW-001) ; correct : bordure seule. Incorrect : side panel qui ne restitue pas le focus ; correct : A11Y-006.

- **CARD-006 (MUST)** — Panel posé : niveau 1 (bordure seule) ; side panel : niveau 3 (fond `color.surface.secondary`, `shadow.md`, `z.panel`). Pas d'état intermédiaire (SHADOW-001, SHADOW-003).
- **CARD-007 (MUST)** — Header de panel : 48 px, titre `type.title.md`/`title.lg`, divider `color.border.subtle` ; actions du header alignées à droite, gap `space.2`.
- **CARD-008 (MUST)** — Panel redimensionnable : clamp entre `layout.panel.min` et `layout.panel.width.wide`, alternative clavier aux flèches (A11Y-016), double-clic = réinitialisation.

## 3. Metric Card

**1 Objectif** — Afficher une métrique clé avec son évolution.
**2 Cas d'utilisation** — Dashboard : taux de réussite des builds, agents actifs, tâches en file.
**3 Variantes** — Simple (valeur + label) ; avec delta (évolution) ; avec sparkline (MAY) ; avec statut (dot d'état dans le header).
**4 Dimensions** — Radius `radius.lg`, padding `layout.card.padding`. Valeur : `type.mono.lg` (14/22) ou `type.title.xl` pour les dashboards dédiés, alignée à gauche, `tabular-nums` (TYPO-008). Sparkline : hauteur 24 px, largeur pleine du contenu, valeur locale.
**5 Espacements** — Label au-dessus de la valeur : gap `space.1half` ; delta à droite de la valeur : gap `space.2` ; sparkline sous la valeur : gap `space.3`.
**6 Couleurs** — Fond/bordure : cf. CARD-001. Label : `color.text.secondary` ; valeur : `color.text.primary` en `font.mono` (TYPO-001) ; delta positif : `color.feedback.success.fg` avec glyphe `trending-up` 16 px ; delta négatif : `color.feedback.error.fg` avec `trending-down` (COLOR-006 : flèche obligatoire) ; delta neutre : `color.text.muted` + `minus`. Sparkline : trait 1.5 px `color.accent.500`, remplissage dégradé vers transparent (seule dérogation tolérée : masque de fondu, COLOR-005).
**7 Typographie** — Label : `type.label` ; valeur : `type.mono.lg` + `tabular-nums` ; delta : `type.caption`.
**8 États** — Statique par nature : default ; loading : Skeleton Loader sur la valeur et la sparkline ; error (donnée indisponible) : valeur remplacée par `color.text.muted` « — » + glyphe `circle-alert` (UX-010 : jamais de masquage des autres métriques). Statut : dot Status Indicator 8 px dans le header.
**9 Interactions** — Peut être cliquable (CARD-002) pour ouvrir le détail ; sparkline avec tooltip au survol (TIP-002, point par point, délai 300 ms).
**10 Responsive** — Compact : sparkline masquée en premier ; Regular/Wide : cf. CARD §10.
**11 Erreurs à éviter** — Incorrect : delta affiché par couleur seule (COLOR-006) ; correct : flèche + valeur. Incorrect : valeur en `font.sans` ; correct : mono + `tabular-nums` (TYPO-001, TYPO-008).

- **METRIC-001 (MUST)** — Valeur en `font.mono` (`type.mono.lg`), `font-variant-numeric: tabular-nums`, couleur `color.text.primary` (TYPO-001, TYPO-008).
- **METRIC-002 (MUST)** — Delta : glyphe directionnel obligatoire (`trending-up` / `trending-down` / `minus`) + `color.feedback.*.fg` ou `color.text.muted` (COLOR-006).
- **METRIC-003 (MAY)** — Sparkline : trait 1.5 px `color.accent.500`, hauteur 24 px, masque de fondu vers transparent (COLOR-005), tooltip au survol ; jamais de points ni de grille décorative.
- **METRIC-004 (MUST)** — Donnée indisponible : affichage « — » en `color.text.muted` + glyphe d'erreur, sans masquer les métriques voisines (UX-010).

## 4. Statut d'une Card (header)

Le statut d'une carte (agent running, build failed) est rendu dans le header : Status Indicator (data-display.md) + horodatage `type.caption` `color.text.muted`. La bordure de la carte reflète l'état uniquement pour failed (`color.feedback.error.border`, BORD-005) ; les autres états n'altèrent pas la bordure (COLOR-008).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CARD-001 | Carte : surface + bordure, sans ombre | MUST |
| CARD-002 | Carte cliquable : hover/focus/sélection | MUST |
| CARD-003 | Pas de carte dans une carte | MUST |
| CARD-004 | Carte en échec : bordure d'état | MUST |
| CARD-005 | Titre neutre, jamais en accent | SHOULD |
| CARD-006 | Deux niveaux de panel et rien d'autre | MUST |
| CARD-007 | Header de panel standardisé | MUST |
| CARD-008 | Panel redimensionnable : clamp + clavier | MUST |
| METRIC-001 | Valeur mono, tabular-nums | MUST |
| METRIC-002 | Delta avec glyphe directionnel | MUST |
| METRIC-003 | Sparkline encadrée | MAY |
| METRIC-004 | Donnée manquante : « — », pas de masquage | MUST |
