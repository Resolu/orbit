# Patterns — États d'interface et empty states

Définition opérationnelle des huit états d'interface exigés par UX-006. Tout écran, tout panneau, toute liste, toute table les implémente. Composants : Skeleton Loader, Empty State, Error State, Status Indicator (COLOR-STATE-001).

## 1. La règle cadre

- **EMPTY-001 (MUST)** — Aucun écran, aucune zone de contenu, aucune liste ne peut être vide sans explication. Chaque zone de contenu déclare explicitement son rendu pour les 8 états : loading, empty, error, success, disabled, read-only, partial data, offline. Un blanc (fond `background.primary` sans contenu) est un défaut bloquant.

## 2. Les 8 états

### 2.1 Loading

Deux mécanismes, choisis par règle mesurable :

- **EMPTY-002 (MUST)** — Skeleton Loader si la structure finale est prévisible (table, liste, cards connues) et le chargement attendu < 2 s. Spinner + message textuel (« Loading builds… », `type.body.md`, `text.secondary`) si le chargement dépasse 2 s attendues ou si la structure est imprévisible. Skeleton : blocs `surface.hover` arrondis `radius.sm` (SKEL-001), shimmer autorisé (COLOR-005, ANIM-012), silhouettes aux dimensions exactes du contenu final (mêmes tokens `layout.row.*`), 3 à 5 items maximum. Le squelette qui « saute » au chargement réel est un défaut : hauteurs identiques.

### 2.2 Empty

- **EMPTY-003 (MUST)** — Un état empty est composé de : icône Lucide (`type` 24 px ou 20 px, `color.text.muted`, centrée), titre (`type.title.md`, `text.primary`), description en une phrase (`type.body.sm`, `text.secondary`) expliquant pourquoi c'est vide, et action de sortie si elle existe (un seul bouton, primaire si l'action est la raison d'être de la vue, sinon Secondary). Espacement vertical : `space.8` au-dessus, `space.2` entre éléments, centré dans la zone. Textes types : « No agents yet » / « Create your first agent to get started » / bouton « Create agent ». Pas d'emoji (ICON-007), pas d'illustration décorative hors icône standard.

### 2.3 Error

- **EMPTY-004 (MUST)** — L'état error dans une zone de contenu suit la structure de patterns/error-handling.md (ERR-002) : titre court, description exploitable, action de sortie (retry = bouton primaire de la zone). La zone en erreur n'efface jamais les données déjà affichées (voir EMPTY-007).

### 2.4 Success

- **EMPTY-005 (MUST)** — L'état success est généralement transient (toast ou badge, voir ASYNC). Il n'occupe une zone de contenu entière que pour les résultats d'opérations longues terminées (import, migration) : Status Indicator `color.state.completed` + titre + résumé chiffré + action de sortie (fermer, aller à l'objet créé).

### 2.5 Disabled et Read-only

- **EMPTY-006 (MUST)** — Disabled : zone grisée via `color.text.disabled` et opacité réduite, non interactive, avec un libellé explicatif (« Available in Pro », « Agent stopped ») — jamais un gris seul sans explication. Read-only : zone pleinement contrastée et sélectionnable (TYPO-010), contrôles d'édition remplacés par des valeurs statiques et un badge « Read-only » (`type.micro`, tint `rgba(107,119,135,0.12)`). Disabled ≠ read-only : le read-only reste lisible et copiable.

### 2.6 Partial data

- **EMPTY-007 (MUST)** — Données partielles : afficher immédiatement ce qui est disponible, avec un badge d'état en tête de zone (Status Indicator, état `unknown` ou `failed` selon la cause, COLOR-STATE-001/002) et un tooltip d'explication précis (« 3 of 5 sources responded; github-connector timed out »). Les lignes ou cellules manquantes affichent un placeholder explicite (« — » ou « Unavailable »), jamais un blanc ni un zéro. Les données disponibles restent pleinement interactives (UX-010).

### 2.7 Offline

- **EMPTY-008 (MUST)** — État offline : bandeau permanent en tête de zone ou de vue (fond `color.feedback.warning.bg`, texte `color.feedback.warning.fg`, icône `wifi-off`), libellé « Offline — showing cached data », indicateur de reconnexion visible (ERR-004). Les données en cache restent consultables ; les actions nécessitant le réseau sont désactivées avec tooltip explicatif, pas masquées.

## 3. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| EMPTY-001 | Aucun écran vide sans explication, 8 états déclarés | MUST |
| EMPTY-002 | Skeleton (< 2 s, structure prévisible) vs spinner + message | MUST |
| EMPTY-003 | Structure d'un empty state : icône, titre, description, action | MUST |
| EMPTY-004 | Error state conforme à ERR-002, données préservées | MUST |
| EMPTY-005 | Success en zone entière réservé aux opérations longues | MUST |
| EMPTY-006 | Disabled vs read-only distincts, toujours avec libellé | MUST |
| EMPTY-007 | Partial data : afficher le disponible + badge + tooltip | MUST |
| EMPTY-008 | Offline : bandeau, cache consultable, actions désactivées explicites | MUST |
