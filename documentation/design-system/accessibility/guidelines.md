# Accessibilité — Guidelines

Cible : **WCAG 2.2 niveau AA**, intégrée dès la conception, non négociable en revue. Orbit est une application desktop : la navigation clavier et la lecture par lecteur d'écran sont des usages premiers, pas des adaptations.

## 1. Contrastes

- **A11Y-001 (MUST)** — Les paires texte/fond respectent les seuils de COLOR-007 (4.5:1 normal, 3:1 grand texte). La table de vérification et les exceptions closes sont dans `tokens/README.md` §2.11.
- **A11Y-002 (MUST)** — Les indicateurs porteurs de sens (point d'état, bordure d'erreur, icône seule) atteignent 3:1 avec leur fond. Les bordures décoratives (exception documentée §2.11) ne portent jamais de sens seul.
- **A11Y-003 (MUST)** — Ne jamais coder l'état sur la seule couleur : glyphe + libellé obligatoires (COLOR-STATE-002). Un daltonien rouge/vert doit distinguer completed/failed sans ambiguïté (check vs croix).

## 2. Navigation clavier

- **A11Y-004 (MUST)** — Tout élément interactif est atteignable au clavier dans l'ordre du DOM (`Tab`), et activable avec `Enter` (actions) / `Space` (toggles, checkboxes).
- **A11Y-005 (MUST)** — Focus visible : anneau 2 px `color.border.focus` + décalage 2 px, contraste 3:1 minimum avec le fond, jamais `outline: none` sans alternative visuelle équivalente.
- **A11Y-006 (MUST)** — Piège de focus : dans une modale, `Tab` reste dans la modale ; à la fermeture, le focus retourne sur l'élément déclencheur.
- **A11Y-007 (MUST)** — `Escape` ferme un seul niveau de superposé à la fois, du dernier ouvert au premier : l'ordre canonique est défini par KEYB-004 (patterns/keyboard-and-search.md).
- **A11Y-008 (MUST)** — Les listes/tableaux navigables implémentent le pattern ARIA approprié : roving tabindex pour les listes et menus, flèches pour la navigation intra-liste, `Tab` pour changer de zone.

## 3. Lecteurs d'écran

- **A11Y-009 (MUST)** — Tous les contrôles ont un nom accessible : `<label>` associé, `aria-label`, ou contenu textuel. Un Icon Button sans nom est un défaut bloquant (ICON-005).
- **A11Y-010 (MUST)** — Les changements d'état asynchrones sont annoncés via `aria-live="polite"` (toasts, statut d'opération) ; les erreurs via `role="alert"` ou `aria-live="assertive"` limité aux cas bloquants.
- **A11Y-011 (MUST)** — Les indicateurs d'activité (spinner, pulse) ont une alternative texte (« Running », « Loading… ») exposée aux technologies d'assistance.
- **A11Y-012 (MUST)** — Structure sémantique : un titre de vue = heading de niveau 1 unique, sections = niveaux suivants ; landmarks (`navigation`, `main`, `complementary`, `status`) pour les régions persistantes.

## 4. Interactions et mouvement

- **A11Y-013 (MUST)** — Zones tactiles/clic ≥ 24 × 24 px (WCAG 2.2, target size minimum) ; les Icon Buttons utilisent `layout.control.height.md` (32 px).
- **A11Y-014 (MUST)** — prefers-reduced-motion : voir ANIM-007. Obligatoire et vérifié en revue.
- **A11Y-015 (MUST)** — Aucune limite de temps automatique sans possibilité de prolonger/désactiver (toasts persistants tant que l'utilisateur n'a pas vu l'erreur critique).
- **A11Y-016 (MUST)** — Drag-and-drop : alternative clavier obligatoire (UX-011).

## 5. Formulaires et erreurs

- **A11Y-017 (MUST)** — Chaque champ a un label visible permanent (pas de label placeholder seul). Le placeholder est un exemple, jamais l'intitulé.
- **A11Y-018 (MUST)** — Les erreurs de validation sont liées au champ (`aria-describedby`), décrivent la correction attendue, et le premier champ invalide reçoit le focus à la soumission.
- **A11Y-019 (MUST)** — Les champs requis sont indiqués par un marqueur visuel ET dans le nom accessible ; ne jamais transmettre l'obligation par la seule couleur de bordure.

## 6. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| A11Y-001 | Contrastes texte | MUST |
| A11Y-002 | Contraste des indicateurs | MUST |
| A11Y-003 | État = glyphe + libellé | MUST |
| A11Y-004 | Clavier : atteignable et activable | MUST |
| A11Y-005 | Focus visible normalisé | MUST |
| A11Y-006 | Focus trap et restitution | MUST |
| A11Y-007 | Escape en cascade | MUST |
| A11Y-008 | Patterns ARIA des listes | MUST |
| A11Y-009 | Noms accessibles | MUST |
| A11Y-010 | aria-live pour l'asynchrone | MUST |
| A11Y-011 | Alternative texte aux indicateurs animés | MUST |
| A11Y-012 | Structure sémantique et landmarks | MUST |
| A11Y-013 | Zones de clic ≥ 24 px | MUST |
| A11Y-014 | Mouvement réduit | MUST |
| A11Y-015 | Pas de timeout sans échappatoire | MUST |
| A11Y-016 | Alternative clavier au drag | MUST |
| A11Y-017 | Labels visibles permanents | MUST |
| A11Y-018 | Erreurs liées et focus sur premier invalide | MUST |
| A11Y-019 | Requis : marqueur + nom accessible | MUST |
