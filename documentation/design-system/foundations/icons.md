# Fondations — Icônes

Bibliothèque : **Lucide** (lucide.dev) est la bibliothèque de référence d'Orbit — jeu cohérent, traits de 2 px, style outline moderne, couverture large. Aucune autre bibliothèque ne peut être mélangée dans une même vue.

## Règles

- **ICON-001 (MUST)** — Toutes les icônes proviennent de Lucide, style outline, épaisseur de trait 2 px. Interdit de mélanger styles (pas d'icône filled à côté d'outline dans un même contexte).
- **ICON-002 (MUST)** — Tailles standard :
  - 16 px : inline dans le texte, badges, items denses de tableau.
  - 20 px : taille par défaut — boutons, items de menu, navigation.
  - 24 px : zones de vide, empty states, headers de section.
  - 32 px et plus : empty states uniquement.
- **ICON-003 (MUST)** — Une icône est toujours rendue dans un carré de bounding box égal à sa taille, aligné verticalement au centre de la ligne de texte, avec `space.2` (8 px) d'écart au texte (voir SPACE-004).
- **ICON-004 (MUST)** — Couleur : hérite de la couleur du texte du composant parent (`text.primary`, `text.secondary`, `feedback.<n>.fg`, `state.<n>.dot`). Une icône n'est jamais colorée indépendamment du texte qu'elle accompagne, sauf icône de statut (voir §2).
- **ICON-005 (MUST)** — Un bouton avec icône seule (Icon Button) exige un `aria-label` et un tooltip. Une icône sans signification accessible est un défaut bloquant.
- **ICON-006 (MUST)** — Icône + texte : le texte porte le sens, l'icône l'accélère. Si le libellé existe, l'icône est optionnelle et purement accélératrice. Une icône seule n'est utilisée que pour des actions standard universellement reconnues (copier, fermer, paramètres, rafraîchir, supprimer) ou en navigation à sidebar collapsée.
- **ICON-007 (MUST)** — Les emojis sont interdits comme icônes fonctionnelles, dans les libellés de boutons, dans les logs d'interface et dans les empty states.
- **ICON-008 (SHOULD)** — Une même action conserve la même icône dans toute l'application (dictionnaire des icônes standards, voir §3). Un plugin qui a besoin d'une icône absente du dictionnaire choisit une icône Lucide existante au style cohérent et la déclare dans son manifeste pour éviter les doublons de sens.

## 2. Icônes de statut

Les glyphes d'état (cercle vide, horloge, spinner, pause, check, croix, cercle barré, slash, point d'interrogation) sont définis dans `tokens/README.md` §2.10 et rendus par le composant Status Indicator. Un plugin n'en invente pas de nouveaux (COLOR-STATE-003).

## 3. Dictionnaire des icônes standards

| Concept | Icône Lucide |
|---|---|
| Agent IA | `bot` |
| Workflow / orchestration | `workflow` |
| Tâche | `list-todo` |
| Pull Request | `git-pull-request` |
| Build / CI | `hammer` ou `container` |
| Ticket | `ticket` |
| Session | `terminal` |
| Paramètres | `settings` |
| Recherche | `search` |
| Fermer | `x` |
| Copier | `copy` |
| Rafraîchir | `refresh-cw` |
| Supprimer | `trash-2` |
| Modifier | `pencil` |
| Ajouter / créer | `plus` |
| Filtre | `filter` |
| Trier | `arrow-up-down` |
| Plus d'actions | `more-horizontal` |
| Retour | `arrow-left` |
| Développer / réduire panneau | `panel-right` / `panel-left-close` |
| Connexion | `plug-zap` (connecté) / `plug-off` (déconnecté) |
| Documentation / aide | `book-open` / `circle-help` |
| Événements / activité | `activity` |
| Notification | `bell` |
| Historique | `history` |
| Lien externe | `external-link` |
| Erreur | `circle-alert` |
| Avertissement | `triangle-alert` |
| Succès | `circle-check` |
| Information | `info` |

## 4. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| ICON-001 | Lucide exclusivement, style unifié | MUST |
| ICON-002 | Quatre tailles standard | MUST |
| ICON-003 | Bounding box et alignement | MUST |
| ICON-004 | Couleur héritée du contexte | MUST |
| ICON-005 | Icon Button = aria-label + tooltip | MUST |
| ICON-006 | Icône accélératrice, texte porteur du sens | MUST |
| ICON-007 | Emojis interdits | MUST |
| ICON-008 | Dictionnaire et déclaration des icônes de plugin | SHOULD |
