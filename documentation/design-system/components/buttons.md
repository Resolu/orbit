# Buttons

Hiérarchie d'actions standard. Le composant `Button` unique porte les variantes Primary / Secondary / Tertiary / Ghost / Danger ; Icon Button, Split Button, Dropdown Button et Button Group sont des composants distincts.

## 1. Button

**1 Objectif** — Déclencher une action. Une seule hiérarchie visuelle : Primary = action principale de la vue, Secondary = actions secondaires, Tertiary = action de faible poids, Ghost = action dans une surface dense (toolbar, header de panneau).
**2 Cas d'utilisation** — Valider un formulaire (Primary), « Annuler » (Secondary/Tertiary), « Rafraîchir » dans une toolbar (Ghost), « Supprimer l'agent » (Danger).
**3 Variantes** — Primary, Secondary, Tertiary, Ghost, Danger. Un seul Primary visible simultanément dans une vue, sauf toolbar documentée (COLOR-002).
**4 Dimensions** — Hauteurs : `layout.control.height.sm` (28), `layout.control.height.md` (32, défaut), `layout.control.height.lg` (40). Radius `radius.md`. Width auto ; padding horizontal : `space.3` (sm), `space.4` (md), `space.5` (lg).
**5 Espacements** — Écart icône-libellé `space.2` (SPACE-004). Écart entre boutons d'une rangée : `space.2`. Écart entre groupes d'actions : `space.6`.
**6 Couleurs** — Primary : fond `color.action.primary.bg`, texte `color.action.primary.fg`, hover `color.action.primary.hover`, active `color.action.primary.active`. Secondary : fond `color.action.secondary.bg`, texte `color.action.secondary.fg`, hover `color.action.secondary.hover`, active `color.surface.active`, bordure `color.border.strong`. Tertiary : fond transparent, texte `color.text.link`. Ghost : fond transparent, texte `color.text.secondary`, hover fond `color.surface.hover` + texte `color.text.primary`. Danger : fond `color.action.danger.bg`, texte `color.action.danger.fg`, hover `color.action.danger.hover`.
**7 Typographie** — `type.button` (14/20, graisse 500). Le libellé est en `font.sans`, jamais en mono (TYPO-002).
**8 États** — Default selon variante ; hover/active selon §6 ; focus : anneau 2 px `color.focus.ring`, décalage 2 px (A11Y-005) ; disabled : fond `color.surface.hover`, texte `color.text.disabled`, `aria-disabled="true"`, curseur not-allowed, aucune interaction ; loading : voir BTN-005.
**9 Interactions** — `Enter` et `Space` activent le bouton. `Tab` atteint chaque bouton dans l'ordre du DOM. Un bouton en loading reste focusable mais n'active rien. Pas de raccourci spécifique au composant.
**10 Responsive** — Compact (< 1280) : hauteur md maintenue, padding horizontal réduit à `space.3`, les libellés se tronquent en fin (TYPO-007). Regular : nominal. Wide (≥ 1920) : lg autorisé pour l'action principale d'une vue d'accueil.
**11 Erreurs à éviter** — Incorrect : Primary « Export CSV » à côté du Primary « Create Task » (COLOR-002) ; correct : « Export CSV » en Secondary. Incorrect : Ghost avec bordure ajoutée localement (COMP-USE-002) ; correct : Secondary.

- **BTN-001 (MUST)** — Une vue expose un seul bouton Primary, sauf toolbar où les actions primaires sont d'égale importance et documentées (COLOR-002).
- **BTN-002 (MUST)** — Les trois tailles sont exclusivement `layout.control.height.sm/md/lg` ; aucune hauteur codée en dur (SPACE-006, A11Y-013).
- **BTN-003 (MUST)** — Ghost n'a ni bordure ni fond au repos ; Tertiary est rendu comme un lien `color.text.link` sans fond. Un bouton sans libellé et sans être Icon Button est interdit (ICON-006).
- **BTN-004 (MUST)** — La variante Danger est réservée aux actions destructives ou irréversibles et déclenche systématiquement une Confirmation Dialog (UX-005). Un Danger n'est jamais utilisé pour un simple stop.
- **BTN-005 (MUST)** — Loading : icône remplacée par un spinner Lucide `loader-circle` 14 px, `spin` (patron `spin`, 1 s/tour — boucle réservée aux indicateurs, ANIM-012), libellé conservé à l'identique, bouton désactivé pour les clics mais conservant le focus. Le libellé ne devient jamais « Loading ».
- **BTN-006 (MUST)** — `Enter` et `Space` activent ; focus ring conforme A11Y-005 ; bouton désactivé exposé via `disabled`/`aria-disabled` et exclu du focus.
- **BTN-007 (SHOULD)** — Ordre standard des groupes d'action : Primary à droite, Danger séparé et à gauche du Primary par `space.6` (UX-009).

## 2. Icon Button

**1 Objectif** — Action reconnue universellement rendue par icône seule : fermer, copier, rafraîchir, paramètres, plus d'actions (ICON-006).
**2 Cas d'utilisation** — Croix de fermeture d'un panneau, menu « plus d'actions » (`more-horizontal`) d'une ligne de table.
**3 Variantes** — Standard (comme Secondary), Ghost, Danger.
**4 Dimensions** — Carré : largeur = hauteur = 28/32/40 px selon `layout.control.height.*`. Radius `radius.md`. Icône 16 px en sm, 20 px en md/lg (ICON-002).
**5-7** — Espacement : icône centrée, bounding box ICON-003. Couleurs : identiques à Button §6 selon variante Ghost. Typographie : aucune (aucun libellé visible).
**8 États** — Default, hover (fond `color.surface.hover`), active (`color.surface.active`), focus (A11Y-005), disabled (`color.text.disabled`). Selected : fond `color.surface.selected` quand l'icône marque un état actif (ex. filtre appliqué).
**9 Interactions** — `Enter`/`Space` activent. `aria-label` obligatoire + tooltip (ICON-005, A11Y-009).
**10 Responsive** — Compact : sm autorisé dans les en-têtes de colonnes denses.
**11 Erreurs à éviter** — Incorrect : icône seule sans `aria-label` ; correct : `aria-label="Rafraîchir"` + tooltip.

- **BTN-008 (MUST)** — Icon Button exige `aria-label` et tooltip systématiques (ICON-005, A11Y-009).
- **BTN-009 (MUST)** — Largeur = hauteur (carré) ; jamais un Icon Button rectangulaire avec padding asymétrique.

## 3. Split Button

**1 Objectif** — Action principale avec action par défaut distincte du choix d'alternatives.
**2 Cas d'utilisation** — « Run » (action immédiate) + chevron ouvrant « Run with debug / Run selection ».
**3 Variantes** — Une seule : Primary avec segment chevron.
**4-5 Dimensions/Espacements** — Deux segments accolés sans gap : segment action (padding identique Button) + segment chevron (largeur 24 px fixe, valeur locale). Radius `radius.md` sur le conteneur ; RADIUS-001 pour le rayon interne. Divider 1 px entre segments : `color.border.focus` à 40 % d'opacité sur Primary (valeur locale), `color.border.strong` sinon.
**6-7** — Couleurs/typographie de Button Primary pour les deux segments.
**8-9 États** — Le chevron ouvre un Menu (navigation.md) ; `ArrowDown` sur le segment chevron ouvre le menu ; le focus couvre les deux segments comme un seul tab stop.
**10-11** — Compact : hauteur md, chevron 20 px. Incorrect : deux boutons séparés par un gap déguisés en split button ; correct : segments accolés, un seul tab stop.

- **BTN-010 (MUST)** — Split Button = un seul élément focusable (un tab stop) ; le segment chevron s'active avec `Enter` ou `ArrowDown` et ouvre un Menu.

## 4. Dropdown Button

**1 Objectif** — Ouvrir un menu d'actions sans exécuter d'action par défaut.
**2 Cas d'utilisation** — « New » ouvrant : Agent / Task / Workflow. « Export » ouvrant : CSV / JSON.
**3 Variantes** — Standard (comme Secondary), Ghost.
**4-7** — Dimensions, espacements, couleurs et typographie de Button selon variante, plus icône chevron `chevron-down` 16 px, gap `space.1` (4 px) entre libellé et chevron (micro-ajustement SPACE-001).
**8-9 États** — Hover, active, focus, disabled comme Button. Ouvert : fond `color.surface.active`, chevron pivoté 180°. `Enter`/`Space`/`ArrowDown` ouvrent le menu ; `Escape` ferme et restitue le focus (A11Y-007).
**10-11** — Compact : sm autorisé en toolbar de table. Incorrect : Dropdown Button avec trois actions dont une destructive en tête de liste (UX-009) ; correct : destructive en bas de menu, après divider.

- **BTN-011 (MUST)** — Dropdown Button n'exécute jamais d'action : son unique comportement est l'ouverture d'un Menu (z.dropdown, navigation.md).
- **BTN-012 (SHOULD)** — Une liste de plus de 7 items passe en sous-menus ou en recherche dans le menu (UX-013).

## 5. Button Group

**1 Objectif** — Grouper des actions liées de même rang visuel ( segmented control d'actions) ou des toggles exclusifs.
**2 Cas d'utilisation** — Densité de vue (Compact / Default / Comfortable), pagination de logs.
**3 Variantes** — Actions (segments qui déclenchent), Segmented (sélection exclusive, sémantique Tabs).
**4-5** — Hauteur `layout.control.height.md` (sm autorisé en compact). Segments accolés sans gap, séparés par 1 px `color.border.subtle` ; conteneur bordé `color.border.strong`, radius `radius.md`.
**6-7** — Repos : fond `color.action.secondary.bg`, texte `color.action.secondary.fg`. Segment actif (Segmented) : fond `color.surface.selected`, texte `color.text.primary`, indicateur 2 px bas `color.action.primary.bg`. Typographie `type.body.md` graisse 500.
**8 États** — Hover : `color.surface.hover` sur segment inactif. Active : `color.surface.active`. Focus : anneau sur le conteneur, navigation intra-groupe par flèches (A11Y-008, roving tabindex). Disabled : segment grisé `color.text.disabled`.
**9 Interactions** — Flèches gauche/droite déplacent le focus intra-groupe ; `Enter`/`Space` activent ; rôle `radiogroup` pour Segmented.
**10-11** — Compact : sm. Incorrect : trois boutons Primary distincts côte à côte pour un choix exclusif (COLOR-002, BTN-001) ; correct : Button Group Segmented.

- **BTN-013 (MUST)** — Button Group Segmented est un choix exclusif : exactement un segment actif, rendu `color.surface.selected` + indicateur 2 px ; au clavier, pattern radiogroup (A11Y-008).
- **BTN-014 (MUST)** — Les segments sont accolés, séparés par `color.border.subtle` 1 px, conteneur unique bordé `color.border.strong` radius `radius.md` ; jamais des boutons indépendants espacés de `space.2` présentés comme un groupe.

## Tokens candidats

- Promus dans tokens/README.md depuis la v1.0 : `type.button` (14/20, graisse 500) et `layout.splitbutton.chevron.width` (24 px).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| BTN-001 | Un seul Primary par vue, exception toolbar documentée | MUST |
| BTN-002 | Tailles via layout.control.* uniquement | MUST |
| BTN-003 | Ghost sans bordure/fond, Tertiary en lien | MUST |
| BTN-004 | Danger réservé aux actions destructives + confirmation | MUST |
| BTN-005 | Loading : spinner + libellé conservé | MUST |
| BTN-006 | Clavier Enter/Space et focus ring | MUST |
| BTN-007 | Ordre des groupes d'actions | SHOULD |
| BTN-008 | Icon Button : aria-label + tooltip | MUST |
| BTN-009 | Icon Button carré | MUST |
| BTN-010 | Split Button : un seul tab stop, chevron via Enter/ArrowDown | MUST |
| BTN-011 | Dropdown Button : ouverture seule, jamais d'action | MUST |
| BTN-012 | Au-delà de 7 items : sous-menus ou recherche | SHOULD |
| BTN-013 | Segmented : exclusivité + pattern radiogroup | MUST |
| BTN-014 | Segments accolés, conteneur unique | MUST |
