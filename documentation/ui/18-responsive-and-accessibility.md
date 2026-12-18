# 18 — Responsive et accessibilité

Base : `design-system/foundations/*` (espacements, typographie), `design-system/accessibility/guidelines.md` (A11Y-001..019) et les tokens de layout/breakpoints (`tokens/README.md` §9–§10). Ce document spécialise ces règles aux pages natives du Core UI.

## 1. Régimes de largeur (LAYOUT-BP-001, tokens §10)

| Régime | Fenêtre | Adaptations Core UI |
|---|---|---|
| **Grand écran (wide ≥ 1920)** | Confort maximal | Side panels ouverts par défaut quand la vue en définit un (LAYOUT-015) ; contenu borné par `layout.content.max` (1440 px) pour les vues de lecture (Paramètres), étendu pour les vues data-denses (Logs, Monitoring) |
| **Ordinateur portable (regular 1280–1919)** | Régime nominal | Valeurs par défaut des tokens ; sidebar dépliée 240 px ; metric cards sur une rangée (DASH-002) |
| **Tablette / fenêtre étroite (compact < 1280)** | Travail contraint | Sidebar collapsée par défaut (56 px, dépliage en overlay) ; nav secondaire → tabs (NAV-001) ; colonnes `secondary` des tables masquées (LAYOUT-BP-002) ; gouttière 16 px ; modales 360 px ; panneau de notifications plein écran (NOTIF) |
| **Sous 1024 × 720** | Non supporté en v1 | Invite d'agrandissement au lieu d'un rendu cassé (LAYOUT-018) — voir UI-OQ-03 pour le smartphone |

- **CUI-1801 (MUST)** — Aucune page native ne dépend d'un élément visible uniquement en régime regular (LAYOUT-BP-001) : la même information reste accessible dans les trois régimes (ex. actions de ligne dans le menu `⋯`, état complet en tooltip).

## 2. Adaptations par composant de page

| Élément | Compact | Wide |
|---|---|---|
| Sidebar | 56 px + tooltips (SIDEBAR-005) | 240 px |
| Tableaux (plugins, outils, grants, incidents) | Colonnes primary ; actions dans le menu de ligne (TABLE-006) | Colonnes secondary visibles, bulk actions visibles (DATA-004) |
| Side panels (détails) | Overlay plein-écran réduit (LAYOUT-011) | Ancrés à droite, redimensionnables (LAYOUT-013) |
| Centre de notifications | Plein écran (NOTIF) | Panneau 320 px |
| Formulaires (Paramètres, config de plugin) | Une colonne | Deux colonnes max (FORM-006) |
| Wireframes des demandes d'action (13 §4) | Carte pleine largeur, boutons empilés | Boutons alignés à droite |
| Dashboards | 2–3 rangées de cartes | ≤ 6 cartes sur une rangée (DASH-002) |

## 3. Interactions tactiles

- **CUI-1802 (MUST)** — Zones de clic ≥ 24 × 24 px (A11Y-013) ; Icon Buttons à `layout.control.height.md` (32 px) ; cibles de ligne ≥ 36 px (TABLE-001).
- **CUI-1803 (SHOULD)** — Les interactions au survol (tooltip, copie KV-002, pause de toast) ont toujours un équivalent au clic ou au clavier — nécessaire aussi pour le tactile et pour l'accessibilité (UX-011, A11Y-016).

## 4. Navigation au clavier

Applique KEYB-001..004 et A11Y-004..008 :

- Liste canonique fermée : `Cmd/Ctrl+K` (palette), `Cmd/Ctrl+P` (vues), `?` (aide), `Escape` en cascade, `Cmd/Ctrl+F` (recherche locale), `Cmd/Ctrl+B` (sidebar), séquences `g` + touche pour les pages fréquentes (`g` `d` Dashboard, `g` `p` Plugins, `g` `l` Logs — séquences figées en v1, KEYB-002 / UI-EVOL-05).
- **CUI-1804 (MUST)** — Tables et listes : pattern ARIA (roving tabindex, flèches, Home/End) ; `Enter` ouvre le détail ; `Space` sélectionne.
- **CUI-1805 (MUST)** — Escape ferme un seul niveau : tooltip → menu → dropdown → side panel → modale → palette (KEYB-004).
- **CUI-1806 (MUST)** — Raccourcis proposés par les plugins (15 §2) validés contre la liste canonique : un plugin ne réattribue jamais un raccourci (KEYB-001).

## 5. Lecteurs d'écran et structure

- **CUI-1807 (MUST)** — Landmarks : `navigation` (sidebar, nav secondaire), `main` (zone de contenu), `status` (indicateur d'état du système), un heading h1 par vue (A11Y-012).
- **CUI-1808 (MUST)** — Les changements asynchrones (état d'un plugin, arrivée d'un incident, résultat d'action, réponse envoyée) sont annoncés (`aria-live`, A11Y-010) ; les états sont glyphe + libellé (A11Y-003, COLOR-STATE-002) — un plugin `Degraded` est « Active, degraded », jamais juste orange.
- **CUI-1809 (MUST)** — Contrastes : table vérifiée des tokens (§2.11 du design system) ; exceptions closes uniquement (bordures décoratives, `text.disabled`).
- **CUI-1810 (MUST)** — prefers-reduced-motion : toute animation (pulse des états, shimmer, transitions de vues) est désactivée ou remplacée par un fondu 80 ms (ANIM-002, A11Y-014) ; l'information d'état reste complète sans animation (ANIM-008).
- **CUI-1811 (MUST)** — Pas de timeout invisible : un toast d'erreur critique persiste (A11Y-015), une demande d'action reste dans le centre jusqu'à décision/expiration.

## 6. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-1801 | Aucune information enfermée dans un seul régime de largeur | MUST |
| CUI-1802 | Zones de clic ≥ 24 px, contrôles 32 px | MUST |
| CUI-1803 | Tout comportement au survol a un équivalent clic/clavier | SHOULD |
| CUI-1804 | Patterns ARIA des tables/listes | MUST |
| CUI-1805 | Escape en cascade, un niveau à la fois | MUST |
| CUI-1806 | Raccourcis de plugins validés contre la liste canonique | MUST |
| CUI-1807 | Landmarks et heading unique par vue | MUST |
| CUI-1808 | Annonces aria-live + état glyphe + libellé | MUST |
| CUI-1809 | Contrastes AA, exceptions closes uniquement | MUST |
| CUI-1810 | reduced-motion : animation jamais porteuse d'information | MUST |
| CUI-1811 | Pas de timeout sans échappatoire | MUST |
