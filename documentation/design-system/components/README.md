# Catalogue des composants — Orbit Design System

Les fondations (`tokens/README.md`, `foundations/*`, `principles/*`) définissent la matière. Ce catalogue définit les composants : les seuls blocs d'interface autorisés. Chaque fichier de composant suit le format à 11 sections (Objectif, Cas d'utilisation, Variantes, Dimensions, Espacements, Couleurs, Typographie, États, Interactions, Comportement responsive, Erreurs d'utilisation à éviter) et se termine par son registre de règles.

## 1. Règles transverses

- **COMP-USE-001 (MUST)** — Si un composant du catalogue couvre le besoin, il est obligatoirement utilisé. Créer un composant local (bouton maison, toast maison, badge maison) qui duplique un composant du catalogue est un défaut bloquant en revue. Un besoin non couvert passe d'abord par l'extension d'un composant existant via ses variantes documentées.
- **COMP-USE-002 (MUST)** — Un composant du catalogue n'est jamais re-stylé localement : pas d'override de couleur, de padding, de radius, de durée ou d'icône dans le code consommateur. Toute variation passe exclusivement par les variantes et props documentées du composant (VIS-006, VIS-007, TOKEN-001). Un `className` d'appoint qui change l'apparence d'un composant du catalogue est un défaut.
- **COMP-USE-003 (MUST)** — Tout nouveau composant ajouté au catalogue documente obligatoirement les 11 sections du format, les règles PREFIX-CODE-NNN associées, et le registre des règles en fin de fichier. Un composant sans documentation complète n'entre pas dans le catalogue et n'est pas consommable.
- **COMP-USE-004 (MUST)** — Les états standards sont implémentés selon la matrice §3 : tout élément interactif implémente au minimum default, hover, active, focus, disabled (VIS-009, SURF-004). Les états loading, read-only, error, selected sont implémentés quand la matrice les exige.
- **COMP-USE-005 (MUST)** — Les composants consomment exclusivement les tokens sémantiques de `tokens/README.md`. Une valeur brute qui existe en token est un défaut (TOKEN-001). Une valeur absente du système est définie localement dans le fichier du composant comme valeur chiffrée explicite et signalée en « Tokens candidats ».
- **COMP-USE-006 (MUST)** — Tout composant interactif est opérationnel au clavier (A11Y-004, A11Y-005, A11Y-008), expose un nom accessible (A11Y-009) et respecte la cascade `Escape` des superposés (A11Y-007).
- **COMP-USE-007 (SHOULD)** — Un composant du catalogue est consommé dans sa variante de plus basse complexité qui couvre le besoin : Button avant Dropdown Button, Badge avant Status Indicator avec libellé, Text Input avant Select quand les valeurs sont libres.

## 2. Sommaire du catalogue

| Fichier | Composants |
|---|---|
| `components/buttons.md` | Button (Primary, Secondary, Tertiary, Ghost, Danger), Icon Button, Split Button, Dropdown Button, Button Group |
| `components/navigation.md` | Sidebar, Navigation secondaire, Breadcrumbs, Tabs, Menu, Context Menu, navigation entre plugins |
| `components/forms.md` | Form Layout, Text Input, Textarea, Select, Multi Select, Checkbox, Radio, Toggle, Slider, Date Picker, Search Input |
| `components/cards.md` | Card, Panel, Metric Card |
| `components/tables.md` | Table, Data List, Key Value List |
| `components/feedback.md` | Toast, Notification, Alert, Confirmation Dialog, Error State, Loading State, Success State |
| `components/data-display.md` | Badge, Status Indicator, Tooltip, Avatar, Progress Bar, Progress Ring, Skeleton Loader, Empty State, Timeline, Activity Feed, Log Viewer, Code Block |
| `components/monitoring.md` | Agent Status, Task Status, Build Status, Execution Timeline, Live Activity Indicator, Connection Status, Event Stream |
| `components/shared.md` | Shared Components (niveau 3) : Ref Display, Consumer Access List, Request Card (UI-EVOL-04, VALIDATED) |

Composants de fondation réutilisés partout : Status Indicator (COLOR-STATE-001), Tooltip, Skeleton Loader, Empty State.

Compositions documentées qui ne sont pas des composants du catalogue : chips de filtres actifs (DATA-003, DATA-006) et bouton flottant « Resume follow » (DATA-005) — compositions de composants existants, décrites dans `patterns/data-density.md` §4.

## 3. Matrice états × composants de base

Légende : M = obligatoire (MUST), O = optionnel selon variante, — = non applicable.

| Composant | default | hover | active | focus | disabled | read-only | loading | error | selected |
|---|---|---|---|---|---|---|---|---|---|
| Button | M | M | M | M | M | — | M | — | — |
| Icon Button | M | M | M | M | M | — | — | — | M |
| Menu item | M | M | M | M | M | — | — | — | — |
| Tabs | M | M | M | M | M | — | — | — | M |
| Sidebar item / item de nav | M | M | M | M | — | — | M | — | M |
| Text Input / Textarea / Select | M | — | — | M | M | M | M | M | — |
| Checkbox / Radio / Toggle | M | M | M | M | M | M | — | M | M |
| Slider | M | M | M | M | M | — | — | — | — |
| Date Picker | M | M | M | M | M | — | M | — | M |
| Table row | M | M | — | M | — | — | — | — | M |
| Card / Panel | M | O | — | O | — | — | — | O | O |
| Badge | M | — | — | — | — | — | — | — | — |
| Tooltip | — | — | — | — | — | — | — | — | — |

Toute ligne « M » d'un composant référencé dans ce catalogue correspond à une spécification détaillée dans la section 8 (États) du fichier concerné. Un composant livré avec un état « M » manquant est bloquant en revue (COMP-USE-004).

## 4. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| COMP-USE-001 | Composant du catalogue obligatoire s'il couvre le besoin | MUST |
| COMP-USE-002 | Pas de re-stylage local, variantes uniquement | MUST |
| COMP-USE-003 | Documentation à 11 sections + registre obligatoire | MUST |
| COMP-USE-004 | États standards selon la matrice | MUST |
| COMP-USE-005 | Tokens sémantiques exclusivement | MUST |
| COMP-USE-006 | Clavier, nom accessible, Escape | MUST |
| COMP-USE-007 | Variante de plus basse complexité suffisante | SHOULD |
