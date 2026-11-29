# Feedback

Toast, Notification, Alert, Confirmation Dialog, Error State, Loading State, Success State. Principes associés : UX-002, UX-003, UX-005, UX-008, A11Y-010, A11Y-015.

## 1. Toast

**1 Objectif** — Confirmer une action ou signaler un résultat, sans interrompre (UX-003 : jamais une modale pour informer).
**2 Cas d'utilisation** — « Copied », « Task created », échec de sauvegarde, erreur critique persistante.
**3 Variantes** — 4 niveaux : success, warning, error, info (triade `color.feedback.*`). Erreur critique : variante persistante.
**4 Dimensions** — Largeur 320 px fixe (valeur locale), padding `space.3`, radius `radius.lg`, niveau 4 : fond `color.surface.secondary`, bordure 1 px `color.feedback.<n>.border`, ombre `shadow.md`, `z.toast` (LAYOUT-Z-001).
**5 Espacements** — Interne : icône 20 px à gauche, gap `space.2` (SPACE-004), message, bouton close `x` (Icon Button sm) à droite, action éventuelle à droite du message.
**6 Couleurs** — Fond `color.surface.secondary`, texte `color.text.primary`, icône et bordure : `color.feedback.<n>.fg` / `.border` (COLOR-003). Action : `color.text.link`.
**7 Typographie** — Message : `type.body.sm` ; titre court optionnel : `type.label`.
**8 États** — Default ; entrée : `slide-in` (fade + translation 4 px, `duration.base`, `easing.entry`), sortie : `fade-out` `duration.fast` ; hover : pause du compte à rebours ; erreur critique : persistant (A11Y-015). Pas d'état disabled/loading.
**9 Interactions** — Empilées, la plus récente en bas ; quota maximum 3 toasts simultanés, le surplus remplace le plus ancien non critique (valeur locale). `Escape` ferme le toast focusé. Fermeture au clic sur `x` ou sur l'action. Zone `aria-live="polite"` (erreur : `role="alert"`, A11Y-010).
**10 Responsive** — Position fixe : bas-droit, décalage `space.4` des bords ; compact : largeur 280 px.
**11 Erreurs à éviter** — Incorrect : toast pour une opération ≥ 2 s sans état persistant ailleurs (UX-008) ; correct : toast + progression dans le panneau d'activités. Incorrect : toast de niveau success pour signaler un échec partiel.

- **TOAST-001 (MUST)** — Position : bas-droit, décalage `space.4`, empilement vertical de 3 maximum (le plus ancien non critique est remplacé), `z.toast`.
- **TOAST-002 (MUST)** — Durée : 5 s par défaut (valeur locale), 8 s minimum pour les toasts d'erreur (ERR-005, ASYNC-005), compte à rebours suspendu au hover ; l'erreur critique est persistante tant que l'utilisateur ne l'a pas fermée (A11Y-015).
- **TOAST-003 (MUST)** — Triade `color.feedback.*` (fg/border) sur fond `color.surface.secondary` + `shadow.md` (COLOR-003, SHADOW-002) ; icône de niveau obligatoire (`circle-check`, `triangle-alert`, `circle-alert`, `info`).
- **TOAST-004 (MUST)** — Annonces : `aria-live="polite"` par défaut, `role="alert"` pour error (A11Y-010) ; bouton close toujours présent ; `Escape` ferme le toast focusé.
- **TOAST-005 (MUST)** — Une opération longue (≥ 2 s) ne se contente jamais d'un toast : état persistant dans un lieu prévisible (UX-008).

## 2. Notification (centre de notifications)

**1 Objectif** — Historique persistant des événements (build terminé, agent en échec, plugin à mettre à jour), consultable sans urgence.
**2 Cas d'utilisation** — Cloche `bell` dans le header avec badge compteur ; panneau listant les notifications groupées par jour.
**3 Variantes** — Non lue (dot accent 8 px) / lue ; avec action primaire ; groupe pliable par catégorie.
**4-5 Dimensions/Espacements** — Item : 64 px minimum (titre + message + horodatage), padding `space.3` ; icône de catégorie 20 px, gap `space.3`. Panneau : `layout.panel.width.default`, `z.panel`, niveau 3.
**6-7 Couleurs/Typographie** — Item non lu : fond `rgba(59,158,255,0.12)` (tint accent) ; lue : `color.surface.primary`. Titre : `type.label` ; message : `type.body.sm` tronqué en fin ; horodatage : `type.caption` `color.text.muted`.
**8-9 États/Interactions** — Non lue/lue ; hover `color.surface.hover` ; actions : marquer tout comme lu, vider. Clic : navigue vers la source et marque lue. Clavier : liste navigable aux flèches (A11Y-008). Badge compteur sur la cloche : `type.micro`, fond `color.action.danger.bg` si erreur non lue, sinon `color.accent.500`.
**10-11** — Compact : panneau plein écran. Incorrect : notification qui duplique un toast simultané pour le même événement ; correct : toast immédiat OU notification, selon la criticité (erreur critique : les deux).

- **NOTIF-001 (MUST)** — Non lue : fond tint accent `rgba(59,158,255,0.12)` + dot ; lue : fond `color.surface.primary` ; le badge de la cloche compte uniquement les non lues.
- **NOTIF-002 (MUST)** — Clic = navigation vers la source + marquage lu (UX-001) ; « Tout marquer comme lu » et « Vider » en actions du header.
- **NOTIF-003 (SHOULD)** — Groupement par jour, horodatage relatif en `type.caption` (il y a 4 min).

## 3. Alert (inline)

**1 Objectif** — Message de niveau de gravité affiché dans le flux d'une vue, non superposé.
**2 Cas d'utilisation** — Avertissement de configuration incomplète en haut d'un formulaire ; erreur partielle de données au-dessus d'une table (UX-010).
**3 Variantes** — success / warning / error / info (triade `color.feedback.*`, COLOR-003). Compacte (une ligne) ; avec actions (liens ou boutons Tertiary).
**4-5 Dimensions/Espacements** — Padding `space.3`, radius `radius.md`, bordure 1 px `color.feedback.<n>.border`. Icône 20 px, gap `space.2`. Full width de son conteneur.
**6-7 Couleurs/Typographie** — Fond `color.feedback.<n>.bg` (tint 12 %), texte `color.feedback.<n>.fg` pour le titre et `color.text.primary` pour le message détaillé, bordure `color.feedback.<n>.border` (COLOR-003, COLOR-010). Titre : `type.label` ; message : `type.body.sm`.
**8-9 États/Interactions** — Statique ; dismissible : bouton `x` (Icon Button sm) ; fermeture confirmée par rien (information non bloquante). Actions internes : liens `color.text.link` ou boutons Tertiary ; jamais de Primary dans une alerte (COLOR-002).
**10-11** — Compact : une ligne, message tronqué avec tooltip. Incorrect : alerte plein écran bloquante (UX-003) ; correct : Confirmation Dialog si décision requise.

- **ALERT-001 (MUST)** — Quatre niveaux strictement sur la triade `color.feedback.*` (bg 12 %, border 40 %, fg) — jamais la primitive nue (COLOR-003) ; glyphe de niveau obligatoire.
- **ALERT-002 (MUST)** — L'Alert est inline et non bloquante ; toute décision requise passe par une Confirmation Dialog (UX-003).
- **ALERT-003 (MUST)** — Actions internes : liens ou Tertiary uniquement ; pas de bouton Primary dans une alerte (COLOR-002).
- **ALERT-004 (SHOULD)** — Position : en tête de la zone concernée, jamais en pied après le contenu qu'elle concerne.

## 4. Confirmation Dialog

**1 Objectif** — Obtenir une décision explicite avant une action destructive ou bloquante (UX-005).
**2 Cas d'utilisation** — « Supprimer l'agent agent-07 » ; « Annuler le déploiement #128 ».
**3 Variantes** — Confirmation simple (boutons) ; confirmation renforcée : champ de saisie de confirmation pour les actions critiques (le nom exact de l'objet doit être retapé).
**4-5 Dimensions/Espacements** — Largeur 400 px (480 px en variante renforcée, valeurs locales), niveau 4 : fond `color.surface.secondary`, bordure `color.border.default`, ombre `shadow.lg`, overlay `rgba(11,14,20,0.60)` (SURF-003), `z.modal`, radius `radius.xl`. Padding `space.6`.
**6-7 Couleurs/Typographie** — Titre : `type.title.lg` ; description : `type.body.md` ; bouton destructif : Button Danger (BTN-004) aligné à droite, annulation : Secondary à gauche (UX-009 : espacé de `space.6` en renforcé). Champ de confirmation : cf. forms.md INPUT-001.
**8 États** — Entrée : patron `modal` (opacity + scale 0.97→1, `duration.slow`, ANIM-004) ; bouton destructif disabled tant que la saisie ne correspond pas exactement au nom attendu (variante renforcée) ; focus initial sur le bouton d'annulation.
**9 Interactions** — Focus trap (A11Y-006) ; `Tab` circulaire dans la modale ; `Escape` = annulation, sauf pour les confirmations destructives explicites où Escape annule aussi (jamais de confirmation par Escape) ; focus restitué au déclencheur à la fermeture (A11Y-006). `Enter` = action du bouton focusé. Le nom de l'objet et le verbe exact figurent dans le titre et la description (UX-005).
**10-11** — Compact : 360 px. Incorrect : « Êtes-vous sûr ? » sans nom d'objet ; correct : « Supprimer agent-07 ? Cette action est irréversible. Tapez agent-07 pour confirmer. »
**11bis Erreurs à éviter** — Incorrect : bouton destructif activable dans la variante renforcée avec saisie partielle ; correct : disabled jusqu'à correspondance exacte.

- **CONFIRM-001 (MUST)** — Toute opération irréversible exige une Confirmation Dialog nommant l'objet et le verbe exact (UX-005) ; le bouton de confirmation est un Button Danger (BTN-004).
- **CONFIRM-002 (MUST)** — Actions critiques (suppression d'agent, réinitialisation de config, annulation de déploiement) : variante renforcée avec champ de saisie du nom exact ; bouton destructif disabled jusqu'à correspondance exacte.
- **CONFIRM-003 (MUST)** — Niveau 4 : `shadow.lg`, overlay `rgba(11,14,20,0.60)` non interactif, `z.modal`, focus trap et restitution du focus (SURF-003, A11Y-006).
- **CONFIRM-004 (MUST)** — Focus initial sur l'annulation ; `Escape` annule toujours ; jamais de fermeture-confirmation par clic extérieur sur une modale destructive (SURF-009).

## 5. Error State, Loading State, Success State

**1 Objectif** — États de zone réutilisables (vue, panneau, widget) conformes aux huit états d'interface (UX-006).
**2 Cas d'utilisation** — Vue en échec de chargement ; panneau en attente de données ; opération terminée.
**3 Variantes** — Error : message + cause + action de récupération (« Retry ») ; Loading : Skeleton Loader (data-display.md) ou spinner centré si zone < 200 px de haut ; Success : confirmation inline dans le flux (jamais une modale, UX-003).
**4-5 Dimensions/Espacements** — Centrés verticalement dans la zone, padding `space.6` minimum ; icône 32 px (ICON-002), gap `space.3` entre icône, titre, message, action.
**6-7 Couleurs/Typographie** — Error : icône `circle-alert` `color.feedback.error.fg`, titre `type.title.md` `color.text.primary`, message `type.body.sm` `color.text.secondary` ; Loading : skeletons `color.surface.hover` ; Success : `circle-check` `color.feedback.success.fg`.
**8-9 États/Interactions** — Error : bouton Retry (Secondary) + lien « Voir les logs » si disponibles ; l'erreur est annoncée (A11Y-010). Loading : les données déjà présentes restent visibles avec skeletons partiels (UX-010). Success : auto-dismiss après 5 s si toast, persistant si inline.
**10-11** — Compact : icône 24 px, message sur une ligne. Incorrect : error state sans action de récupération ; correct : Retry + lien logs.

- **STATE-001 (MUST)** — Tout conteneur de données implémente les états loading / empty / error / success explicitement (UX-006) ; l'absence d'état error est un défaut de même rang que l'absence de l'état empty.
- **STATE-002 (MUST)** — Error State : icône 32 px `circle-alert` `color.feedback.error.fg` + titre `type.title.md` + description de la cause + action de récupération (Retry) obligatoire.
- **STATE-003 (MUST)** — Loading State : Skeleton Loader en priorité ; spinner centré réservé aux zones < 200 px de haut ; le contenu valide existant n'est jamais masqué (UX-010, A11Y-011).
- **STATE-004 (MUST)** — Success State : inline dans le flux ou toast ; jamais de modale de succès (UX-003).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| TOAST-001 | Position bas-droit, quota 3 | MUST |
| TOAST-002 | Durée 5 s, erreur critique persistante | MUST |
| TOAST-003 | Triade feedback + surface + icône | MUST |
| TOAST-004 | aria-live / role=alert, close, Escape | MUST |
| TOAST-005 | Opération longue : état persistant requis | MUST |
| NOTIF-001 | Lu / non lu : tints standardisés | MUST |
| NOTIF-002 | Clic = navigation + marquage lu | MUST |
| NOTIF-003 | Groupement par jour, horodatage relatif | SHOULD |
| ALERT-001 | Triade feedback, glyphe obligatoire | MUST |
| ALERT-002 | Inline non bloquante | MUST |
| ALERT-003 | Pas de Primary dans une alerte | MUST |
| ALERT-004 | En tête de zone concernée | SHOULD |
| CONFIRM-001 | Confirmation nommée des opérations irréversibles | MUST |
| CONFIRM-002 | Saisie de confirmation pour actions critiques | MUST |
| CONFIRM-003 | Niveau 4 : overlay, focus trap | MUST |
| CONFIRM-004 | Focus initial annulation, Escape = annuler | MUST |
| STATE-001 | Quatre états de zone obligatoires | MUST |
| STATE-002 | Error State : cause + action de récupération | MUST |
| STATE-003 | Loading : skeletons, pas de masquage | MUST |
| STATE-004 | Succès inline ou toast, jamais modale | MUST |
