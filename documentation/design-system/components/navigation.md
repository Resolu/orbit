# Navigation

Composants de navigation : Sidebar, Navigation secondaire, Breadcrumbs, Tabs, Menu / Context Menu. Navigation entre plugins : PLUGIN-NAV-001 et PLUGIN-NAV-002 (`plugins/integration.md`).

## 1. Sidebar

**1 Objectif** — Navigation primaire persistante entre les modules d'Orbit (agents, tâches, builds, sessions, plugins).
**2 Cas d'utilisation** — Accès direct permanent aux vues racine ; UX-001 (≤ 2 interactions).
**3 Variantes** — Expanded (240 px, icône + libellé) ; Collapsed (56 px, icône seule, libellé en tooltip) ; sections : principale (modules), plugins (PLUGIN-NAV-001), bas de sidebar (paramètres, aide).
**4 Dimensions** — `layout.sidebar.width.expanded` (240 px) / `layout.sidebar.width.collapsed` (56 px). Item : hauteur `layout.row.height.default` (36 px), radius `radius.md`, marges horizontales `space.2`. Groupe collapsible : header 32 px (`layout.control.height.md`). Icônes 20 px (ICON-002). Z : `z.sidebar`.
**5 Espacements** — Interne d'item : vertical `space.2`, horizontal `space.3`. Écart icône-libellé `space.2` (SPACE-004). Entre sections : `space.4` + divider `color.border.subtle` (BORD-003). Entre items d'un groupe : 2 px (`space.half`).
**6 Couleurs** — Fond `color.background.primary` ; item : texte `color.text.secondary`, icône `color.text.muted` ; hover : fond `color.surface.hover`, texte `color.text.primary` (SURF-004) ; sélection : `color.surface.selected` + barre gauche 2 px `color.action.primary.bg` + texte `color.text.primary` (SURF-005) ; collapsed sans sélection visible : le libellé au survol compense (COLOR-006).
**7 Typographie** — Libellé d'item : `type.body.md` ; header de section : `type.label` en `color.text.muted` ; badge compteur : `type.micro`.
**8 États** — Default, hover, active (SURF-004), selected (SURF-005), focus (A11Y-005) ; item en chargement : icône remplacée par spinner 16 px avec libellé conservé (ANIM-008). Disabled : non utilisé en sidebar (une vue indisponible reste visible avec état offline, voir monitoring.md).
**9 Interactions** — `Tab` atteint la sidebar (landmark `navigation`), flèches haut/bas pour naviguer entre items (A11Y-008), `Enter` active. `Ctrl+B` collapse/déplie. Groupes : `Enter`/`ArrowRight` déplie, `ArrowLeft` replie. Collapsed : libellés complets en tooltip.
**10 Responsive** — Compact : collapsed par défaut, overlay temporaire au besoin ; Regular : expanded ; Wide : expanded.
**11 Erreurs à éviter** — Incorrect : sidebar re-stylée par un plugin avec sa propre couleur d'accent (COMP-USE-002, COLOR-003) ; correct : plugin déclaré dans la section plugins, style standard.

- **SIDEBAR-001 (MUST)** — Largeurs exclusivement `layout.sidebar.width.expanded` (240) et `layout.sidebar.width.collapsed` (56) ; toute largeur intermédiaire est un défaut.
- **SIDEBAR-002 (MUST)** — Item : hauteur `layout.row.height.default`, hover `color.surface.hover`, sélection selon SURF-005. La sélection est unique (un item actif à la fois).
- **SIDEBAR-003 (MUST)** — Groupes collapsibles : header de groupe avec chevron `chevron-down` (pivot 180° déplié), transition hauteur animée `duration.base`, `easing.standard`, état replié mémorisé en session (UX-004).
- **SIDEBAR-004 (MUST)** — Badge de compteur : pill `radius.full`, fond `rgba(color.state.running.dot, 0.12)` si activité en cours, sinon `color.surface.hover` avec texte `color.text.secondary`, padding horizontal `space.1half`, `type.micro`, maximum « 99+ ».
- **SIDEBAR-005 (MUST)** — En mode collapsed, chaque item expose son libellé via tooltip (délai 300 ms, voir data-display.md) ; navigation au clavier inchangée (A11Y-008).
- **SIDEBAR-006 (MUST)** — Les entrées de plugins sont enregistrées dans la section plugins de la sidebar via le système de navigation d'Orbit (PLUGIN-NAV-001).

## 2. Navigation secondaire

**1 Objectif** — Sous-navigation d'un module (ex. dans « Agents » : Tous / Actifs / Configurations).
**2 Cas d'utilisation** — Module à ≥ 3 vues, y compris section de navigation d'un plugin (PLUGIN-NAV-002).
**3 Variantes** — Colonne fixe 200 px ; en compact : tabs horizontales (même contenu, rendu Tabs).
**4-5 Dimensions/Espacements** — `layout.secondary-nav.width` (200 px). Items 32 px, radius `radius.md`, padding horizontal `space.3`. Écart items 2 px. Z : `z.sidebar`.
**6-7 Couleurs/Typographie** — Fond `color.background.primary`, divider vertical `color.border.subtle` avec la zone de contenu. Item inactif : `color.text.secondary` ; hover : `color.surface.hover` ; sélection : `color.surface.selected` + barre gauche 2 px accent (SURF-005). Typographie `type.body.md` ; titre de groupe `type.label`.
**8-9 États/Interactions** — Default/hover/selected/focus comme Sidebar. Flèches haut/bas, `Enter`. Landmark `navigation` secondaire.
**10-11** — Compact (< 1280) : conversion obligatoire en tabs horizontales, aucune nav secondaire verticale. Incorrect : nav secondaire qui duplique la sidebar ; correct : un seul niveau actif par plan de navigation.

- **NAV-001 (MUST)** — Largeur fixe `layout.secondary-nav.width` (200 px) ; en compact, le composant est remplacé par des Tabs horizontales, jamais réduit en dessous de 200 px.
- **NAV-002 (MUST)** — Sélection : SURF-005 (fond `color.surface.selected` + barre 2 px accent). Un seul item sélectionné (UX-004 : l'état est restauré au retour sur la vue).
- **NAV-003 (SHOULD)** — Maximum 10 items visibles ; au-delà, grouper en sections collapsibles (SIDEBAR-003).

## 3. Breadcrumbs

**1 Objectif** — Situer la page courante dans une arborescence et permettre la remontée rapide.
**2 Cas d'utilisation** — Vues imbriquées : Agents > agent-07 > Configuration.
**3 Variantes** — Standard ; compacte (dernier élément seul si plus de 4 niveaux, avec menu déroulant des niveaux intermédiaires).
**4-5** — Hauteur de ligne 32 px ; padding horizontal `space.2` ; séparateur « / » avec gap `space.2` de part et d'autre.
**6-7** — Élément courant : `color.text.primary` ; ancêtres : liens `color.text.link` ; séparateur : `color.text.muted`. Typographie `type.body.sm`.
**8-9** — Ancêtres : hover souligné, focus ring A11Y-005, `Enter` navigue. Courant : non interactif, `aria-current="page"`. Nav landmark `navigation`, liste `aria-label="Fil d'Ariane"`.
**10-11** — Compact : troncature centrale des noms longs (TYPO-007) à partir de 2 éléments. Incorrect : breadcrumb cliquable sur le niveau courant ; correct : `aria-current` + texte non interactif.

- **CRUMB-001 (MUST)** — Le niveau courant n'est jamais un lien : `color.text.primary`, non interactif, `aria-current="page"`.
- **CRUMB-002 (MUST)** — Les niveaux ancêtres sont des liens `color.text.link`, hover souligné, focus ring A11Y-005.
- **CRUMB-003 (MUST)** — Au-delà de 4 niveaux : les niveaux intermédiaires sont masqués derrière un menu déroulant (« ... »), toujours au moins 2 niveaux visibles (racine + courante).

## 4. Tabs

**1 Objectif** — Basculer entre vues ou panneaux de même niveau au sein d'une zone, sans perdre le contexte.
**2 Cas d'utilisation** — Détail d'agent : Logs / Metrics / Config. Nav secondaire convertie en compact (NAV-001).
**3 Variantes** — Linéaires (sous un titre ou un header de panneau) ; encaissées dans un header de panneau (fond `surface.primary`, séparées par `color.border.subtle`).
**4-5** — Hauteur d'onglet 36 px (`layout.row.height.default`), padding horizontal `space.3`, gap entre onglets 0. Indicateur : barre 2 px `color.action.primary.bg` sous l'onglet actif (BORD-002). Zone de contenu : `space.4` au-dessus du contenu.
**6-7** — Onglet actif : `color.text.primary` + indicateur accent ; inactif : `color.text.secondary` ; hover : `color.text.primary` ; focus : anneau A11Y-005 autour de l'onglet. Typographie `type.body.md`, graisse 500 pour l'actif.
**8 États** — Default/hover/actif/focus ci-dessus ; disabled : `color.text.disabled`, non focusable ; tab avec contenu en erreur : glyphe `circle-alert` 16 px `color.feedback.error.fg` après le libellé (COLOR-006).
**9 Interactions** — Rôle ARIA `tablist` ; flèches gauche/droite déplacent le focus et activent ; `Tab` quitte la tablist vers le contenu (A11Y-008). `Home`/`End` extrémités. Onglets comptés : badge compteur à droite du libellé, gap `space.2`.
**10-11** — Compact : onglets scrollables horizontalement avec masque dégradé autorisé (COLOR-005). Incorrect : tabs imbriquées dans des tabs de même orientation sans séparateur visuel ; correct : une seule rangée de tabs par zone, niveau suivant en nav secondaire.

- **TAB-001 (MUST)** — Indicateur d'onglet actif : barre 2 px `color.action.primary.bg` (BORD-002), animée par translation `duration.base`, `easing.standard`.
- **TAB-002 (MUST)** — Pattern ARIA tabs complet : `tablist`/`tab`/`tabpanel`, flèches pour naviguer, `Tab` pour sortir (A11Y-008).
- **TAB-003 (MUST)** — Un onglet en erreur porte le glyphe `circle-alert` `color.feedback.error.fg` ; la couleur seule est interdite (COLOR-006, A11Y-003).
- **TAB-004 (SHOULD)** — Maximum 8 onglets par tablist ; au-delà, restructurer en nav secondaire (NAV-001).

## 5. Menus et Context Menus

**1 Objectif** — Liste d'actions contextuelles attachée à un déclencheur (Dropdown Button, clic droit, `more-horizontal`).
**2 Cas d'utilisation** — Menu « plus d'actions » d'une ligne de table ; menu contextuel sur un agent (Démarrer, Pause, Logs, Supprimer).
**3 Variantes** — Menu (déclencheur explicite) ; Context Menu (clic droit ou touche Menu) ; sous-menu (indicateur `chevron-right`).
**4 Dimensions** — Largeur minimale 180 px, maximale 320 px (valeurs locales). Item : hauteur `layout.row.height.default` (28 px en menu dense), padding `space.2` / `space.3`. Niveau de surface : 2, `z.dropdown`, radius `radius.md`, ombre `shadow.sm`, bordure `color.border.default` + fond `color.surface.secondary` (SHADOW-002).
**5 Espacements** — Padding vertical du conteneur `space.1` ; divider : `color.border.subtle` 1 px, marges `space.1` verticales (BORD-003) ; raccourci clavier aligné à droite, gap `space.6` minimum avec le libellé.
**6 Couleurs** — Item : texte `color.text.primary`, icône 16/20 px `color.text.secondary` ; hover : fond `color.surface.hover` ; item destructif : texte `color.feedback.error.fg`, en fin de liste après divider (UX-009) ; raccourcis : `color.text.muted`.
**7 Typographie** — Libellé : `type.body.md` ; raccourci : `type.caption` en `font.mono` (TYPO-001) ; en-tête de section : `type.label` en `color.text.muted`.
**8 États** — Default, hover, focus (roving tabindex), disabled : `color.text.disabled`, non activable mais focusable et annoncé ; selected (dernier choix) : fond `color.surface.selected` ; danger : cf. §6. Loading d'un item : spinner 16 px conservant le libellé.
**9 Interactions** — Flèches haut/bas parcourent, `Enter` active, `ArrowRight` ouvre un sous-menu, `ArrowLeft`/`Escape` ferment au niveau supérieur (A11Y-007, A11Y-008). Context Menu : touche Menu ou `Shift+F10` ouvre. Raccourcis affichés à droite si définis dans patterns/keyboard-and-search.md. Clic extérieur et `Escape` ferment (SURF-009).
**10 Responsive** — Compact : largeur minimale 160 px, sous-menus plats en cascade. Incorrect : menu à 15 items sans grouping (UX-013) ; correct : sections avec headers `type.label` + sous-menus.
**11 Erreurs à éviter** — Incorrect : action destructive en tête de menu sans divider ; correct : divider + dernière position + `color.feedback.error.fg`.

- **MENU-001 (MUST)** — Surface de niveau 2 : fond `color.surface.secondary`, bordure `color.border.default`, ombre `shadow.sm`, `z.dropdown`, radius `radius.md` (SHADOW-002, LAYOUT-Z-001).
- **MENU-002 (MUST)** — Item : hauteur `layout.row.height.default`, hover `color.surface.hover`, navigation flèches + `Enter` (A11Y-008), fermeture sur `Escape` et clic extérieur (SURF-009).
- **MENU-003 (MUST)** — Actions destructives : `color.feedback.error.fg`, séparées par divider `color.border.subtle` et placées en fin de liste (UX-009).
- **MENU-004 (MUST)** — Les raccourcis clavier existants sont affichés à droite de l'item en `type.caption` + `font.mono` ; un raccourci affiché doit être fonctionnel (UX-007).
- **MENU-005 (MUST)** — Sous-menu : indiqué par `chevron-right` 16 px, ouvert par `ArrowRight`, fermé par `ArrowLeft` ou `Escape` ; un seul sous-menu ouvert à la fois.
- **MENU-006 (SHOULD)** — Largeur 180–320 px ; libellés tronqués en fin (TYPO-007) au-delà, jamais sur deux lignes.

## 6. Navigation entre plugins

- **COMP-NAV-001 (MUST)** — Toute navigation d'un plugin passe par le système de navigation d'Orbit : entrée de sidebar et/ou section de nav secondaire enregistrées (PLUGIN-NAV-001, PLUGIN-NAV-002). Un plugin n'implémente jamais son propre historique ni ses propres ancres.
- **COMP-NAV-002 (MUST)** — Un plugin à ≥ 3 vues obtient une section de nav secondaire (Navigation secondaire, NAV-001) ; en dessous, ses vues sont des Tabs d'une vue unique. Les composants utilisés sont exclusivement ceux de ce fichier.
- **COMP-NAV-003 (MUST)** — Les transitions entre vues (noyau ou plugin) suivent ANIM-013 (`fade-out` puis `fade-in`) et préservent scroll, sélection et filtres (UX-004).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| SIDEBAR-001 | Largeurs 240/56 px uniquement | MUST |
| SIDEBAR-002 | Item : 36 px, hover/selection standard | MUST |
| SIDEBAR-003 | Groupes collapsibles animés et mémorisés | MUST |
| SIDEBAR-004 | Badges de compteur : pill, tint 12 %, max 99+ | MUST |
| SIDEBAR-005 | Collapsed : tooltip sur chaque item | MUST |
| SIDEBAR-006 | Plugins enregistrés dans la sidebar | MUST |
| NAV-001 | Nav secondaire 200 px, tabs en compact | MUST |
| NAV-002 | Sélection SURF-005 unique et restaurée | MUST |
| NAV-003 | Max 10 items, puis groupes | SHOULD |
| CRUMB-001 | Niveau courant non cliquable, aria-current | MUST |
| CRUMB-002 | Ancêtres en liens accent | MUST |
| CRUMB-003 | Au-delà de 4 niveaux : menu intermédiaire | MUST |
| TAB-001 | Indicateur 2 px accent animé | MUST |
| TAB-002 | Pattern ARIA tabs | MUST |
| TAB-003 | Glyphe d'erreur sur onglet | MUST |
| TAB-004 | Max 8 onglets | SHOULD |
| MENU-001 | Surface de menu : niveau 2 standardisé | MUST |
| MENU-002 | Items : clavier, hover, fermeture | MUST |
| MENU-003 | Destructives en fin, après divider | MUST |
| MENU-004 | Raccourcis affichés et fonctionnels | MUST |
| MENU-005 | Sous-menus : flèches, un seul ouvert | MUST |
| MENU-006 | Largeur 180–320 px, troncature en fin | SHOULD |
| COMP-NAV-001 | Navigation de plugin via le système Orbit | MUST |
| COMP-NAV-002 | Seuils sidebar/nav secondaire/tabs des plugins | MUST |
| COMP-NAV-003 | Transitions de vues et contexte préservé | MUST |
