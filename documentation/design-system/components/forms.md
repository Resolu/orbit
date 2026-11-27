# Forms

Formulaires : layout commun, champs de saisie, sélecteurs, contrôles binaires, Slider, Date Picker, Search Input. Validation et accessibilité : A11Y-017, A11Y-018, A11Y-019.

## 1. Form Layout

**1 Objectif** — Structure commune de tout formulaire : labels, champs, aide, erreurs, actions.
**2 Cas d'utilisation** — Configuration d'agent, création de tâche, paramètres de plugin.
**3 Variantes** — Colonne simple ; deux colonnes (wide uniquement) ; inline (dans une toolbar ou un panneau, sans label visible au-dessus : interdit hors champs avec label externe, A11Y-017).
**4 Dimensions** — Champ : `layout.control.height.md` (32 px), texte multi-lignes : hauteur initiale 3 lignes. Radius `radius.md`.
**5 Espacements** — Label au-dessus du champ, écart label-champ `space.1half` (6 px). Écart entre champs : `space.4` (16 px). Écart entre groupes de champs : `space.6` (24 px). Aide sous le champ : écart `space.half` (2 px), erreur sous le champ : écart `space.1`.
**6 Couleurs** — Label : `color.text.secondary` ; marqueur requis « * » : `color.feedback.error.fg` (A11Y-019) ; aide : `color.text.muted` ; erreur : `color.feedback.error.fg`.
**7 Typographie** — Label : `type.label` (12/16, weight 500) ; aide et erreur : `type.caption` ; texte des boutons : cf. buttons.md.
**8 États** — Le champ invalide : bordure 1 px `color.feedback.error.border` (BORD-005), message d'erreur lié via `aria-describedby` (A11Y-018), glyphe `circle-alert` 16 px à droite du message. Formulaire soumis avec erreurs : focus sur le premier champ invalide (A11Y-018).
**9 Interactions** — `Tab` suit l'ordre visuel ; `Enter` dans un champ mono-ligne soumet le formulaire. Chaque contrôle a un label visible permanent (A11Y-017).
**10 Responsive** — Compact : colonne unique obligatoire, largeur de champ 100 % ; Regular : colonne unique ou 2 colonnes (wide) ; Wide : 2 colonnes autorisées, contenu max `layout.content.max`.
**11 Erreurs à éviter** — Incorrect : label en placeholder seul (A11Y-017) ; correct : label visible + placeholder d'exemple. Incorrect : erreur seulement par bordure rouge ; correct : bordure + message texte lié (COLOR-006, A11Y-018).

- **FORM-001 (MUST)** — Label : `type.label` (12 px, weight 500), au-dessus du champ, écart `space.1half` ; jamais en placeholder (A11Y-017).
- **FORM-002 (MUST)** — Écart entre champs `space.4`, entre groupes `space.6` ; ces valeurs ne sont jamais locales au formulaire.
- **FORM-003 (MUST)** — Erreur de champ : bordure `color.feedback.error.border` + message descriptif `color.feedback.error.fg` lié par `aria-describedby`, focus sur le premier champ invalide à la soumission (BORD-005, A11Y-018).
- **FORM-004 (MUST)** — Champs requis : marqueur « * » `color.feedback.error.fg` après le label + `required` dans le nom accessible (A11Y-019).
- **FORM-005 (MUST)** — À la fermeture d'un formulaire modifié non sauvegardé : Confirmation Dialog (UX-012).
- **FORM-006 (SHOULD)** — Deux colonnes maximum, en wide uniquement ; les champs longs (textarea) occupent la largeur des deux colonnes.

## 2. Text Input

**1-2 Objectif/Usage** — Saisie de texte mono-ligne : nom d'agent, chemin, URL.
**3 Variantes** — Standard ; avec icône (préfixe) ; avec bouton d'action suffixe (clear, copier) ; mono (`font.mono` pour valeurs techniques : TYPO-001).
**4-5 Dimensions/Espacements** — Hauteur `layout.control.height.md` (sm 28 en dense). Padding horizontal `space.3`. Radius `radius.md`. Largeur min 200 px (valeur locale), max selon grille du formulaire.
**6 Couleurs** — Fond `color.background.primary`, texte `color.text.primary`, bordure `color.border.strong` ; placeholder `color.text.muted` ; focus : bordure `color.border.focus` + anneau A11Y-005 ; erreur : `color.feedback.error.border` (BORD-005) ; disabled : fond `color.surface.hover`, texte `color.text.disabled`.
**7 Typographie** — `type.body.md` ; variante mono : `type.mono.md` (TYPO-001).
**8 États** — Default, focus, disabled, read-only : bordure `color.border.strong` + fond `color.background.primary`, curseur default, non modifiable, `aria-readonly` ; loading (validation async) : spinner 14 px suffixe, valeur éditable ; error : cf. FORM-003.
**9 Interactions** — Saisie libre ; `Enter` soumet le formulaire ; clear : bouton suffixe 16 px si contenu non vide.
**10-11** — Compact : sm. Incorrect : texte du placeholder en gris `color.text.disabled` ; correct : `color.text.muted`.

- **INPUT-001 (MUST)** — Fond `color.background.primary`, bordure `color.border.strong` 1 px, focus `color.border.focus` + anneau 2 px (A11Y-005), hauteur `layout.control.height.*`.
- **INPUT-002 (MUST)** — Read-only : fond inchangé, bordure `color.border.strong`, `aria-readonly="true"`, contenu sélectionnable (TYPO-010).
- **INPUT-003 (MUST)** — Une valeur technique (chemin, ID, URL) est saisie/affichée en `font.mono` (TYPO-001) et copiable au hover (TYPO-003).

## 3. Textarea

**1-3 Objectif/Usage/Variantes** — Texte multi-lignes : description, prompt d'agent. Variante auto-resize (croît jusqu'à 10 lignes, puis scroll interne).
**4-7** — Hauteur initiale 3 lignes (`type.body.md` = 60 px + padding), redimensionnable par poignée. Padding `space.3`. Couleurs et états : identiques au Text Input.
**8-9** — `Enter` insère un saut de ligne ; `Ctrl+Enter` soumet si le formulaire le permet. Compteur de caractères optionnel : `type.caption` `color.text.muted`, aligné à droite sous le champ.
**10-11** — Compact : hauteur initiale 2 lignes. Incorrect : textarea non redimensionnable de hauteur figée à 1 ligne ; correct : 3 lignes min, resize vertical.

- **INPUT-004 (MUST)** — Textarea : hauteur initiale 3 lignes, resize vertical, `Ctrl+Enter` soumet quand le formulaire est soumissible ; couleurs et états du Text Input.

## 4. Select

**1-3 Objectif/Usage/Variantes** — Choix unique dans une liste fermée. Variante : avec groupe d'options (headers `type.label`) ; avec état d'option (dot + libellé, cf. Status Indicator pour les états canoniques).
**4-5** — Mêmes dimensions que Text Input. Largeur du panneau d'options : au minimum celle du champ, max 320 px (MENU-006).
**6-7** — Champ : comme Text Input, chevron `chevron-down` 16 px `color.text.muted` à droite. Panneau d'options : MENU-001 (surface de niveau 2). Option sélectionnée : coche `check` 16 px.
**8-9 États/Interactions** — Champ : focus, disabled, error comme Text Input ; open : bordure `color.border.focus`. Options : hover `color.surface.hover`, sélectionnée `color.surface.selected` (SURF-005), disabled `color.text.disabled`. Clavier : `Enter`/`Space`/`ArrowDown` ouvrent, flèches naviguent, `Enter` sélectionne et ferme, `Escape` ferme sans changer (A11Y-007), saisie de première lettre saute aux options correspondantes.
**10-11** — Compact : sm. Incorrect : Select pour une liste > 50 options sans recherche ; correct : Search Input intégrée dans le panneau (premier item focusable).

- **SELECT-001 (MUST)** — Select = champ + panneau d'options conforme MENU-001 ; navigation flèches, `Enter` sélectionne, `Escape` annule sans modifier (A11Y-007, A11Y-008).
- **SELECT-002 (MUST)** — L'option sélectionnée est marquée par coche `check` 16 px + fond `color.surface.selected` (SURF-005), jamais par la seule couleur du texte.
- **SELECT-003 (MUST)** — Au-delà de 10 options : recherche intégrée dans le panneau, focus dans la recherche à l'ouverture.

## 5. Multi Select

**1-3 Objectif/Usage/Variantes** — Choix multiple rendu en tags. Variante : panneau avec cases à cocher visibles.
**4-7** — Champ à hauteur croissante : `layout.control.height.md` par ligne de tags, padding vertical `space.1`. Tag : fond `color.surface.hover`, texte `color.text.primary`, croix `x` 12 px, radius `radius.sm`. Panneau d'options : comme Select + cases à cocher.
**8-9** — États du champ : cf. Text Input. Tags : focusable individuellement, `Backspace` sur tag focalisé ou sur champ vide supprime le dernier tag. Clavier du panneau : cf. Select ; `Space` (coche) sélectionne sans fermer.
**10-11** — Compact : tags tronqués au milieu (TYPO-007), total en suffixe (« +12 »). Incorrect : Multi Select sans limite visible avec 40 tags ; correct : affichage des 3 premiers tags + compteur « +37 » avec tooltip.

- **SELECT-004 (MUST)** — Multi Select : sélection par `Space` dans le panneau sans fermeture, tags supprimables individuellement (croix 12 px) et via `Backspace` ; champ annoncable : compteur de sélections dans le nom accessible (A11Y-009).
- **SELECT-005 (SHOULD)** — Au-delà de 3 tags affichés : premiers tags + compteur « +n » avec tooltip listant le reste.

## 6. Checkbox et Radio

**1-3 Objectif/Usage/Variantes** — Checkbox : choix multiple / accord. Radio : choix unique parmi 2-5 options exposées (au-delà : Select). Variante checkbox : avec description sous le label.
**4-5** — Boîte 16 px, radius `radius.sm` (checkbox) / cercle 16 px (radio). Label à droite, gap `space.2` (SPACE-004). Écart entre items : `space.2`.
**6-7** — Non cochée : fond `color.background.primary`, bordure `color.border.strong` ; cochée : fond `color.action.primary.bg`, coche `color.text.onAccent` (radio : disque intérieur 8 px) ; label : `type.body.md` `color.text.primary` ; description : `type.caption` `color.text.muted`.
**8 États** — Default, hover (bordure `color.border.focus` sans anneau), focus (anneau A11Y-005 sur la boîte), checked, disabled : opacité via `color.text.disabled` + non interactif ; read-only : coché et non modifiable, `aria-readonly` ; error : bordure `color.feedback.error.border` (BORD-005) ; indeterminate : tiret `minus` `color.text.onAccent` sur fond accent.
**9 Interactions** — Checkbox : `Space` bascule ; Radio : flèches dans le groupe (A11Y-008). Groupe : rôle `radiogroup`, label de groupe `type.label`.
**10-11** — Compact : gap `space.1half` entre items. Incorrect : radio rendu comme Select sans raison (COMP-USE-007) ; correct : radios visibles pour ≤ 5 options courtes.

- **CHECK-001 (MUST)** — Boîte 16 px : non cochée `color.background.primary` + bordure `color.border.strong` ; cochée `color.action.primary.bg` + glyphe `color.text.onAccent` ; indeterminate = glyphe `minus`.
- **CHECK-002 (MUST)** — Clavier : `Space` pour la checkbox, flèches pour le groupe radio (A11Y-004, A11Y-008) ; label cliquable associe le contrôle.
- **CHECK-003 (MUST)** — Checkbox avec description : label `type.body.md` + description `type.caption` `color.text.muted`, la description fait partie du nom accessible (A11Y-009).

## 7. Toggle

**1-3 Objectif/Usage/Variantes** — Bascule instantanée d'un réglage actif/inactif. Variante : avec libellé d'état (« Enabled » / « Disabled ») à droite.
**4-5** — Piste 28 × 16 px (valeur locale), pouce 12 px, radius `radius.full` (élément fonctionnellement circulaire, RADIUS-002). Label à gauche, gap `space.2`.
**6 Couleurs** — Off : piste `color.surface.active`, pouce `color.text.disabled` ; on : piste `color.action.primary.bg`, pouce `color.text.onAccent` ; piste off focus : bordure `color.border.focus`.
**7-9** — Typographie : label `type.body.md`. États : cf. Checkbox. Clavier : `Space` bascule, rôle `switch`, état annoncé (A11Y-009). Le changement prend effet immédiatement : un toast de confirmation n'est pas requis, un undo est offert si le réglage est à risque (UX-002).
**10-11** — Compact : piste 24 × 14 px. Incorrect : toggle pour déclencher une action (« Supprimer ») ; correct : Button Danger.

- **TOGGLE-001 (MUST)** — Piste 28 × 16 px, pouce 12 px, on : `color.action.primary.bg`, off : `color.surface.active` ; rôle ARIA `switch` avec état exposé (A11Y-009).
- **TOGGLE-002 (MUST)** — Toggle = réglage à effet immédiat ; toute action à conséquence destructive passe par un Button (BTN-004) et une Confirmation Dialog.

## 8. Slider

**1-3 Objectif/Usage/Variantes** — Choix d'une valeur numérique continue ou par paliers. Variante : avec valeur affichée en mono à droite ; avec deux poignées (range).
**4-5** — Piste 4 px de haut, radius `radius.full`, largeur min 160 px. Poignée 12 px, cercle. Zone de clic ≥ 24 px de haut (A11Y-013).
**6 Couleurs** — Piste : `color.surface.active` ; portion active : `color.action.primary.bg` ; poignée : `color.text.primary`, hover : anneau `color.border.focus` ; valeur : `color.text.primary`.
**7-9** — Valeur en `type.mono.md` (TYPO-001, TYPO-008). Clavier : flèches ±1 pas, `Page Up/Down` ±10 pas, `Home`/`End` extrêmes, rôle `slider` avec `aria-valuenow/min/max`. Hover poignée : scale 1.1, `duration.instant`.
**10-11** — Compact : valeur en `type.mono.sm`. Incorrect : slider sans valeur affichée pour un réglage précis ; correct : valeur mono visible ou tooltip à l'ajustement.

- **SLIDER-001 (MUST)** — Rôle `slider` avec `aria-valuenow/min/max`, clavier flèches/PageUp/PageDown/Home/End (A11Y-004).
- **SLIDER-002 (MUST)** — Piste 4 px, portion active `color.action.primary.bg`, valeur affichée en `font.mono` (TYPO-001).

## 9. Date Picker

**1-3 Objectif/Usage/Variantes** — Sélection d'une date ou d'une plage (start/end). Variante : avec heure (colonnes heures/minutes).
**4-5** — Champ : Text Input avec icône `calendar` 16 px préfixe. Calendrier : grille 7 colonnes, cellules 32 × 32 px, panel de niveau 2 (MENU-001), `z.dropdown`.
**6-7** — Cellule : `type.body.sm` `color.text.primary` ; jour hors mois : `color.text.muted` ; aujourd'hui : souligné ; sélection : fond `color.surface.selected` + bordure `color.border.selected` (SURF-005) ; plage : extrémités `color.surface.selected`, intervalle fond `rgba(59,158,255,0.12)` (tint accent).
**8-9 États/Interactions** — Cellules : hover `color.surface.hover`, focus anneau, disabled (dates hors limites) `color.text.disabled` non focusable. Clavier : flèches déplacent le focus de jour, `Enter` sélectionne, `Page Up/Down` changent de mois, `Escape` ferme (A11Y-007). Header : mois/année avec chevrons, navigation mois précédent/suivant.
**10-11** — Compact : cellules 28 × 28 px. Incorrect : saisie libre d'une date sans contrôle de format ; correct : champ contrôlé + calendrier.

- **DATE-001 (MUST)** — Calendrier : panel de niveau 2 (MENU-001), cellules 32 × 32 px, sélection SURF-005, plage en tint accent `rgba(59,158,255,0.12)`.
- **DATE-002 (MUST)** — Clavier : flèches jour à jour, `Enter` sélectionne, `Escape` ferme et restitue le focus au champ (A11Y-007).

## 10. Search Input

**1-3 Objectif/Usage/Variantes** — Filtrage d'une liste ou recherche globale. Variante : intégrée au panneau d'un Select (SELECT-003) ; globale (command palette).
**4-7** — Comme Text Input avec icône `search` 16 px préfixe, bouton clear `x` suffixe si non vide. Fond `color.background.primary` ; variante « dans un header de liste » : fond `color.surface.hover` sans bordure, hauteur `layout.control.height.sm`.
**8-9** — États du Text Input. Debounce des résultats : 300 ms (valeur locale). Clear : `Escape` vide le champ si le panneau de résultats est fermé, sinon ferme le panneau.
**10-11** — Compact : hauteur sm. Incorrect : recherche sans clear ; correct : bouton `x` suffixe.

- **COMP-SEARCH-001 (MUST)** — Icône `search` 16 px préfixe, clear `x` suffixe si contenu, debounce 300 ms avant filtrage (valeur locale, TOKEN-006 : candidat à promotion si réutilisé).
- **COMP-SEARCH-002 (MUST)** — Les résultats sont annoncés via `aria-live="polite"` (« n résultats ») (A11Y-010).

## Tokens candidats

- Promu dans tokens/README.md depuis la v1.0 : `type.button` (14/20, graisse 500).
- `layout.input.height.*` : non créé, réutilise `layout.control.height.*`.
- `debounce.search.ms` = 300 — logique de comportement, à promouvoir en token technique si partagé avec la recherche globale.
- Tailles locales documentées : largeur min Text Input 200 px, Slider largeur min 160 px, zone de clic Slider ≥ 24 px, Select/Multi Select panel max 320 px.

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| FORM-001 | Label type.label au-dessus, jamais placeholder | MUST |
| FORM-002 | Écarts champs/groupes standardisés | MUST |
| FORM-003 | Erreur : bordure + message lié + focus | MUST |
| FORM-004 | Requis : marqueur + nom accessible | MUST |
| FORM-005 | Protection du travail non sauvegardé | MUST |
| FORM-006 | Deux colonnes max en wide | SHOULD |
| INPUT-001 | Input : fond, bordure, focus standardisés | MUST |
| INPUT-002 | Read-only : aria-readonly, sélectionnable | MUST |
| INPUT-003 | Valeurs techniques en mono copiable | MUST |
| INPUT-004 | Textarea : 3 lignes, resize, Ctrl+Enter | MUST |
| SELECT-001 | Select : panneau MENU-001, clavier | MUST |
| SELECT-002 | Option sélectionnée : coche + fond | MUST |
| SELECT-003 | Recherche au-delà de 10 options | MUST |
| SELECT-004 | Multi Select : Space, tags, compteur | MUST |
| SELECT-005 | Au-delà de 3 tags : compteur +n | SHOULD |
| CHECK-001 | Checkbox/radio : couleurs cochées et indeterminate | MUST |
| CHECK-002 | Clavier Space/flèches | MUST |
| CHECK-003 | Description dans le nom accessible | MUST |
| TOGGLE-001 | Toggle 28x16, rôle switch | MUST |
| TOGGLE-002 | Toggle = réglage, pas d'action destructive | MUST |
| SLIDER-001 | Rôle slider et clavier complet | MUST |
| SLIDER-002 | Piste 4 px, valeur mono | MUST |
| DATE-001 | Calendrier : panel niveau 2, sélection standard | MUST |
| DATE-002 | Clavier du calendrier | MUST |
| COMP-SEARCH-001 | Search : icône, clear, debounce 300 ms | MUST |
| COMP-SEARCH-002 | Résultats annoncés aria-live | MUST |
