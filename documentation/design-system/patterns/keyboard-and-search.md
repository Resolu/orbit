# Patterns — Clavier et recherche

Conventions de raccourcis clavier et commande de recherche globale (command palette). Base : UX-001 (≤ 2 interactions), UX-007, ICON-003, SURF-003 (niveau 4, `z.overlay`, `shadow.lg`).

## 1. Liste canonique des raccourcis

| Raccourci | Action | Contexte |
|---|---|---|
| `Cmd/Ctrl+K` | Command palette et recherche globale | Global |
| `Cmd/Ctrl+P` | Recherche de vues et de fichiers | Global |
| `?` | Aide des raccourcis clavier | Global, hors champ de saisie |
| `Escape` | Fermeture en cascade (voir KEYB-004) | Superposés, sélections |
| `Tab` / `Shift+Tab` | Navigation focus avant / arrière | Global |
| `↑` `↓` | Navigation dans une liste, un menu, la palette | Listes et menus |
| `←` `→` | Ouvrir/replier un nœud d'arbre, changer d'onglet | Arbres, tabs |
| `Enter` | Valider, ouvrir l'élément en focus | Global |
| `Space` | Cocher, activer sans déclencher (toggle, checkbox) | Global |
| `Cmd/Ctrl+S` | Sauvegarder | Vues avec édition |
| `Cmd/Ctrl+F` | Recherche locale dans la zone (table, logs, code) | Zones de contenu |
| `Cmd/Ctrl+C` | Copier la valeur en focus ou sélectionnée | Valeurs techniques |

- **KEYB-001 (MUST)** — La liste canonique ci-dessus est fermée et réservée. Un raccourci existant ne peut être réattribué par aucune vue ni aucun plugin. Un nouveau raccourci passe par l'extension de cette table (même processus que COLOR-STATE-003 pour les états).

## 2. Règles d'attribution et de découverte

- **KEYB-002 (MUST)** — Pas de conflit : un raccourci correspond à exactement une action dans un contexte donné, et une action fréquente (UX-007) a au plus un raccourci. Les modificateurs réservés OS (`Cmd/Ctrl+W`, `Cmd/Ctrl+Q`, `Alt+Tab`) ne sont jamais utilisés. Les raccourcis spécifiques à une vue sont préfixés `g` puis une touche (séquence en deux temps, ex. `g` puis `a` = aller à Agents), jamais une touche nue hors liste canonique. Séquences figées pour Orbit v1 (UI-EVOL-05, commanditaire 2026-11-28) : `g d` Dashboard, `g p` Plugins, `g l` Logs ; les autres séquences sont attribuées à l'implémentation dans le respect de KEYB-001.
- **KEYB-003 (MUST)** — Découverte : tout raccourci est affiché dans l'item de menu correspondant (aligné à droite, `type.caption`, `text.muted`, format `⌘K` / `Ctrl+K` selon l'OS détecté) et dans le tooltip du bouton équivalent. L'écran d'aide (`?`) liste tous les raccourcis actifs dans le contexte courant, groupés par domaine, rendu en tableau `type.body.md` / `type.mono.md` pour les touches. Une action accessible au clavier mais invisible dans l'aide est un défaut.

## 3. Navigation clavier générale

- **KEYB-004 (MUST)** — Navigation complète au clavier : `Tab`/`Shift+Tab` parcourt tous les éléments interactifs dans l'ordre visuel (focus ring `color.border.focus` 2 px, jamais supprimé) ; `↑`/`↓` se déplacent dans une liste ou un menu avec wrap-around ; `Enter` active ; `Space` coche ; `Escape` ferme en cascade — l'ordre de fermeture est : tooltip → menu/popover → dropdown → side panel en overlay → modale → palette, un seul niveau par pression, jamais tout fermer d'un coup. Les listes gèrent `Home`/`End` (premier/dernier item).

## 4. Recherche globale — command palette

Point d'entrée unique de la recherche et des actions globales : `Cmd/Ctrl+K`, bouton dans le header global (visible en permanence, DASH-001/SEARCH-004), et item « Search » dans tous les menus.

- **SEARCH-001 (MUST)** — La command palette est l'unique point d'entrée de la recherche globale et des actions : toute fonction de recherche et tout déclenchement d'action global passe par elle (UX-001). Rendue au niveau 4 : `surface.secondary`, `radius.xl`, `shadow.lg`, overlay `rgba(11,14,20,0.60)` non interactif, `z.overlay` (LAYOUT-Z-001), largeur 640 px fixe, ancrée à 20 % de la hauteur de la fenêtre. Elle s'ouvre en `duration.slow` (patron `modal`) et se ferme sur `Escape` ou clic extérieur (SURF-009).
- **SEARCH-002 (MUST)** — La recherche est fuzzy (tolérance aux fautes de frappe et aux préfixes manquants, scoring par correspondance exacte > préfixe > sous-chaîne > fuzzy) et couvre cinq groupes de résultats, dans cet ordre : Vues (navigation), Actions (commandes exécutables), Objets (agents, builds, PRs — ouverture directe), Écosystème (outils, capacités, notifications non lues, objets des plugins — extension validée pour Orbit v1, UI-DEC-V11), Paramètres. Chaque groupe est limité à 5 résultats affichés, en-tête de groupe `type.label`, item = icône + libellé + chemin contextuel (`type.caption`, `text.muted`) + raccourci éventuel. Aucun résultat = état empty standard (EMPTY-003, sans bouton d'action).
- **SEARCH-003 (MUST)** — La palette est intégralement opérable au clavier : focus dans l'input à l'ouverture, `↑`/`↓` naviguent entre tous les résultats tous groupes confondus (avec wrap-around), `Enter` exécute, `Tab` bascule vers les détails de l'item, `Escape` ferme (KEYB-004). La sélection est mise en évidence par SURF-005 (fond `surface.selected` + barre gauche 2 px). La requête et la sélection sont conservées si la palette est rouverte dans la même session.
- **SEARCH-004 (MUST)** — Interaction recherche → résultat : `Enter` déclenche une navigation directe (pas de page de résultats intermédiaire) vers la vue ou l'objet, et la cible met en évidence l'élément trouvé : scroll jusqu'à lui + flash de fond `rgba(59,158,255,0.12)` pendant 1,5 s + sélection SURF-005. Si l'élément est derrière un filtre actif, le filtre est ajusté et signalé par toast d'information (« Filter adjusted to show orbit-agent-7 »).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| KEYB-001 | Liste canonique fermée et réservée | MUST |
| KEYB-002 | Pas de conflit, séquences `g` pour le contexte vue | MUST |
| KEYB-003 | Raccourcis affichés dans menus et tooltips, aide `?` complète | MUST |
| KEYB-004 | Navigation clavier complète, Escape en cascade | MUST |
| SEARCH-001 | Palette unique, niveau 4, 640 px, Escape/clic extérieur | MUST |
| SEARCH-002 | Fuzzy, cinq groupes ordonnés, 5 résultats par groupe (Écosystème ajouté pour Orbit v1) | MUST |
| SEARCH-003 | Palette intégralement clavier, sélection et requête conservées | MUST |
| SEARCH-004 | Navigation directe + mise en évidence de la cible | MUST |
