# Data Display

Badge, Status Indicator, Tooltip, Avatar, Progress Bar, Progress Ring, Skeleton Loader, Empty State, Timeline, Activity Feed, Log Viewer, Code Block.

## 1. Badge

**1 Objectif** — Métadonnée courte : compteur, catégorie, version, tag.
**2 Cas d'utilisation** — Version de plugin « v1.4.2 », tag « prod », compteur de lignes.
**3 Variantes** — Neutre (défaute) ; état (fondé sur les 9 états, cf. Status Indicator) ; accent (sélection/activité liée à l'accent) ; avec dot 6 px.
**4-5 Dimensions/Espacements** — Hauteur 20 px (valeur locale), padding horizontal `space.1half`, radius `radius.sm` (ou `radius.full` pour pill de compteur, RADIUS-002). Gap icône/dot-texte : `space.1`.
**6 Couleurs** — Neutre : fond `color.surface.hover`, texte `color.text.secondary` ; état : fond `rgba(state.dot, 0.12)`, texte = texte d'état du token, bordure `rgba(state.dot, 0.40)` ; accent : fond `rgba(59,158,255,0.12)`, texte `color.accent.300`, bordure `rgba(59,158,255,0.40)` ; dot : 6 px, `radius.full`.
**7 Typographie** — `type.micro` (badge compact uniquement, TYPO-SCALE-002 : jamais en lecture continue) ; valeurs techniques : `type.mono.sm`.
**8-9 États/Interactions** — Statique ; si cliquable (filtre) : hover `color.surface.active`, focus A11Y-005, `Enter` active, curseur pointer. Un badge interactif est un filtre déclaré, pas un bouton déguisé.
**10-11** — Compact : hauteur 18 px en ligne de table dense. Incorrect : badge avec texte de plus de 20 caractères ; correct : troncature ou reformulation. Incorrect : badge d'état sans glyphe ni libellé (COLOR-006).

- **BADGE-001 (MUST)** — Neutre : fond `color.surface.hover`, texte `color.text.secondary` ; accent : triade tint accent `rgba(59,158,255,0.12/0.40)` + `color.accent.300`.
- **BADGE-002 (MUST)** — Badge d'état : fond `rgba(state.dot, 0.12)`, texte du token d'état, bordure `rgba(state.dot, 0.40)` — jamais la primitive nue (COLOR-003, COLOR-STATE-002).
- **BADGE-003 (MUST)** — Hauteur 20 px, padding `space.1half`, `type.micro` ou `type.mono.sm` ; texte ≤ 20 caractères, tronqué au-delà.
- **BADGE-004 (SHOULD)** — Badge cliquable = filtre : comportement et états de bouton (BTN-006) ; sinon statique.

## 2. Status Indicator

**1 Objectif** — Rendre l'un des 9 états fonctionnels (tokens/README.md §2.10) de façon unique dans toute l'application (COLOR-STATE-001).
**2 Cas d'utilisation** — Statut d'agent, tâche, build, plugin, connexion.
**3 Variantes** — Dot (8 ou 12 px) ; dot + libellé ; badge (cf. Badge) ; icône de glyphe seule dans une cellule dense (avec tooltip libellé).
**4-5 Dimensions/Espacements** — Dot : 8 px (inline) / 12 px (standalone), `radius.full`, gap dot-libellé `space.2`. En version badge : cf. BADGE.
**6 Couleurs** — Dot : token `color.state.<n>` (colonne « Dot / icône ») ; texte : colonne « Texte » du même token ; glyphe obligatoire de la table des états (COLOR-STATE-002) : cercle vide, horloge, pulse, pause, check, croix, cercle barré, slash, point d'interrogation.
**7 Typographie** — Libellé : `type.body.sm` (standalone) / `type.caption` (inline).
**8-9 États/Interactions** — Statique ; running et pending : `state-pulse` en boucle 2 s sur le dot (renfort uniquement : le glyphe + le libellé portent l'état, ANIM-008, ANIM-012) ; alternative texte obligatoire pour les technologies d'assistance (A11Y-011). Interactif : le clic ouvre le détail ; focus ring A11Y-005.
**10-11** — Compact : dot 6 px + glyphe en tooltip. Incorrect : dixième état « en cours de lecture » local à un plugin (COLOR-STATE-003) ; correct : mapping sur `running`. Incorrect : dot coloré sans glyphe ni libellé accessible.

- **STATUS-001 (MUST)** — Seuls les 9 états du token existent, rendus avec le dot, le glyphe et le texte de la table `color.state.*` ; tout nouveau besoin passe par l'extension de la table (COLOR-STATE-001, COLOR-STATE-003).
- **STATUS-002 (MUST)** — Glyphe d'état obligatoire à côté du dot dès que l'indicateur n'est pas accompagné d'un libellé texte (COLOR-STATE-002, A11Y-003) ; `aria-label` expose « <Objet> : <état> » (A11Y-009).
- **STATUS-003 (MUST)** — Pulse `state-pulse` 2 s réservé à running/pending, en renfort du glyphe, jamais seul (ANIM-008, ANIM-012, A11Y-011).
- **STATUS-004 (SHOULD)** — Badge d'état : fond `rgba(dot, 0.12)`, bordure `rgba(dot, 0.40)`, libellé `type.caption` — composition BADGE + STATUS (COLOR-010).

## 3. Tooltip

**1 Objectif** — Révéler une information complémentaire au survol ou au focus : libellé tronqué, raccourci, valeur complète.
**2 Cas d'utilisation** — Sidebar collapsed (SIDEBAR-005), ID tronqué (TYPO-007), Icon Button (ICON-005).
**3 Variantes** — Simple (texte) ; riche (titre + description, max 2 lignes de description).
**4-5 Dimensions/Espacements** — Padding `space.1` / `space.2`, radius `radius.md`, largeur max 240 px (valeur locale), niveau 3, `z.tooltip`, `shadow.md`, position : sous l'élément par défaut, au-dessus si manque de place, offset 4 px.
**6-7 Couleurs/Typographie** — Fond `color.surface.secondary`, bordure `color.border.default`, texte `color.text.primary`. `type.caption` (simple) ; titre `type.label` + description `type.caption` (riche).
**8-9 États/Interactions** — Apparition après délai 300 ms (valeur locale), `slide-in` `duration.fast` ; disparaît en `fade-out` `duration.fast` au retrait du pointeur ou du focus. Au clavier : apparaît au focus de l'élément déclencheur, n'est jamais focusable lui-même. `Escape` ferme (A11Y-007). Non interactif : ne capte jamais le pointeur.
**10-11** — Compact : largeur max 200 px. Incorrect : tooltip porteur d'une information absente du DOM (contenu caché aux lecteurs d'écran) ; correct : information dupliquée via `aria-label`/`aria-describedby`.

- **TIP-001 (MUST)** — Délai d'apparition 300 ms, disparition immédiate au retrait, patron `slide-in`/`fade-out` à `duration.fast`, `z.tooltip` (ANIM-004, LAYOUT-Z-001).
- **TIP-002 (MUST)** — Fond `color.surface.secondary` + bordure `color.border.default` + `shadow.md` (niveau 3, SHADOW-002) ; largeur max 240 px.
- **TIP-003 (MUST)** — Le contenu du tooltip est exposé de façon accessible : `aria-describedby` ou `aria-label` sur le déclencheur ; le tooltip lui-même n'est pas focusable (A11Y-009).
- **TIP-004 (MUST)** — Interdit de mettre dans un tooltip une information critique non disponible ailleurs : le tooltip accélère, il ne remplace pas (COLOR-006, UX-003).

## 4. Avatar

**1 Objectif** — Identifier un agent, un utilisateur, un service.
**2 Cas d'utilisation** — Ligne d'agent, auteur d'un commentaire, compte connecté.
**3 Variantes** — Image ; initiales (fallback) ; avec dot de statut (Status Indicator en coin).
**4-5 Dimensions/Espacements** — Tailles : 16 / 20 / 24 / 32 px, `radius.full` (RADIUS-002). Dot de statut : 6/8 px, décalé en bas-droite, bordure 2 px `color.surface.primary`.
**6-7 Couleurs/Typographie** — Fallback initiales : fond `color.surface.active`, texte `color.text.primary` ; initiales : `type.micro` (16-20 px), `type.caption` (24-32 px).
**8-9 États/Interactions** — Statique ; si cliquable : hover ring `color.border.focus` 2 px, focus A11Y-005. Échec de chargement d'image : bascule automatique en initiales, jamais d'icône cassée.
**10-11** — Compact : 16 px dans les lignes denses. Incorrect : avatar 40 px dans une ligne de table de 36 px ; correct : 20 px aligné.

- **AVATAR-001 (MUST)** — Tailles fermées : 16/20/24/32 px, `radius.full` ; toute autre taille est un défaut.
- **AVATAR-002 (MUST)** — Fallback initiales obligatoire (fond `color.surface.active`, texte `color.text.primary`) ; jamais d'icône d'image cassée.
- **AVATAR-003 (MAY)** — Dot de statut en coin bas-droite via Status Indicator (STATUS-001), bordure 2 px `color.surface.primary` pour le détacher.

## 5. Progress Bar et Progress Ring

**1 Objectif** — Progression déterminée (valeur connue) ou indéterminée d'une opération.
**2 Cas d'utilisation** — Progression de build (barre dans la ligne de table), progression d'upload (ring dans un panneau).
**3 Variantes** — Barre : déterminée / indéterminée ; avec pourcentage en mono à droite. Ring : déterminé avec valeur au centre ; indéterminé (arc en rotation).
**4-5 Dimensions/Espacements** — Barre : hauteur 4 px, radius `radius.full`, largeur = conteneur. Ring : diamètre 16 px (inline) / 24 px (panneau), trait 2.5 px, valeur locale.
**6-7 Couleurs/Typographie** — Piste : `color.surface.active` ; remplissage : `color.action.primary.bg` ; échec : `color.state.failed` ; pourcentage : `type.caption` mono `tabular-nums` (TYPO-008).
**8-9 États/Interactions** — Déterminée : patron `progress` (`duration.base`, `easing.standard`) sur width ; indéterminée : patron `indeterminate` (`easing.linear`) — boucle réservée à l'opération en cours (ANIM-012). `role="progressbar"` avec `aria-valuenow/min/max` ou `aria-busy` si indéterminé (A11Y-011 : libellé « Loading » exposé).
**10-11** — Compact : barre 2 px de haut dans les lignes denses. Incorrect : barre indéterminée pour une progression connue ; correct : pourcentage + barre déterminée (UX-008).

- **PROG-001 (MUST)** — Barre : hauteur 4 px, piste `color.surface.active`, remplissage `color.action.primary.bg`, patrons `progress`/`indeterminate` uniquement (ANIM-004, ANIM-012).
- **PROG-002 (MUST)** — `role="progressbar"` : `aria-valuenow/min/max` si déterminé, `aria-busy="true"` + libellé si indéterminé (A11Y-011).
- **PROG-003 (MUST)** — Ring : 16/24 px, trait 2.5 px, mêmes tokens de couleur ; valeur au centre en `type.mono.sm` `tabular-nums`.
- **PROG-004 (MUST)** — Échec de l'opération suivie : remplissage `color.state.failed` + glyphe croix (COLOR-STATE-002), l'erreur est également signalée hors du composant (toast ou Alert).

## 6. Skeleton Loader

**1 Objectif** — Placeholder de chargement respectant la géométrie exacte du contenu final.
**2 Cas d'utilisation** — Table en chargement (TABLE-007), metric cards au démarrage, side panel.
**3 Variantes** — Bloc (texte : hauteur de ligne `type.*` correspondante) ; cercle (avatar) ; ligne de table.
**4-5 Dimensions/Espacements** — Reprend exactement les dimensions du contenu cible (rayon `radius.sm` pour les blocs). Écart entre skeletons : identique à l'écart final du contenu.
**6-7 Couleurs/Typographie** — Fond `color.surface.hover`, animé par patron `shimmer` : voile plus clair (`color.surface.active`, valeur locale) en translation 1.5 s en boucle, `easing.linear` (COLOR-005 : seul dégradé autorisé avec les masques).
**8-9 États/Interactions** — Statique hors boucle shimmer ; remplacement par le contenu réel en `fade-in` `duration.base`. Aucune interaction ; pas d'aria sur les skeletons eux-mêmes, la zone est annoncée « Loading » (A11Y-011).
**10-11** — Compact : densité compacte reproduite. Incorrect : spinner au milieu d'une table à la place de skeletons ; correct : 5 lignes squelettes (TABLE-007). Incorrect : skeleton de géométrie différente du contenu final (saut de layout).

- **SKEL-001 (MUST)** — Géométrie identique au contenu final (hauteurs, écarts, radius) ; zéro saut de layout à l'arrivée des données.
- **SKEL-002 (MUST)** — Fond `color.surface.hover` + voile shimmer `color.surface.active`, patron `shimmer` 1.5 s `easing.linear`, désactivé sous `prefers-reduced-motion` (ANIM-002, ANIM-012).
- **SKEL-003 (MUST)** — Zone annoncée « Loading » via `aria-live="polite"`/`aria-busy` ; les skeletons individuels sont ignorés par les lecteurs d'écran (A11Y-011).

## 7. Empty State

**1 Objectif** — Zone vide : expliquer, rassurer, proposer l'action suivante.
**2 Cas d'utilisation** — Aucun agent configuré ; aucun résultat de filtre ; aucun build aujourd'hui.
**3 Variantes** — Première utilisation (avec action « créer ») ; aucun résultat de filtre (avec action « réinitialiser les filtres ») ; vide sans action possible.
**4-5 Dimensions/Espacements** — Icône 32 px centrée, titre, description (max 2 lignes), action. Gaps internes : `space.3`. Centré verticalement et horizontalement dans la zone, padding `space.8` minimum.
**6-7 Couleurs/Typographie** — Icône : `color.text.muted` (ICON-002 : 32 px réservé aux empty states) ; titre : `type.title.md` `color.text.primary` ; description : `type.body.sm` `color.text.secondary` ; action : Button Secondary.
**8-9 États/Interactions** — Statique ; action principale unique (Button), liens secondaires éventuels en Tertiary. L'état vide est annoncé : `aria-live="polite"` sur le conteneur.
**10-11** — Compact : icône 24 px, description une ligne. Incorrect : zone vide silencieuse sans explication ; correct : titre + description + action. Incorrect : icône emoji (ICON-007).

- **COMP-EMPTY-001 (MUST)** — Structure : icône Lucide 32 px `color.text.muted` + titre `type.title.md` + description ≤ 2 lignes `type.body.sm` + au plus une action Button (ICON-002, ICON-007). L'action est Secondaire par défaut ; primaire uniquement si elle est la raison d'être de la vue (EMPTY-003).
- **COMP-EMPTY-002 (MUST)** — Trois variantes sémantiques : première utilisation (action de création), aucun résultat (action de réinitialisation des filtres), vide sans action — jamais d'empty state sans explication.
- **COMP-EMPTY-003 (MUST)** — Annoncé via `aria-live="polite"` ; la zone vide conserve le même padding vertical que le contenu chargé (pas de saut).

## 8. Timeline

**1 Objectif** — Suite d'événements ordonnés dans le temps pour un même objet.
**2 Cas d'utilisation** — Historique d'un agent (créé, démarré, échec, redémarré).
**3 Variantes** — Verticale (panneau, détail) ; horizontale (header de vue, ≤ 6 étapes).
**4-5 Dimensions/Espacements** — Rail vertical 1 px `color.border.subtle`, nœuds : dot 8 px aligné sur la ligne ; item : 36 px minimum, gap vertical `space.3`. Horizontale : nœuds espacés de `space.6` minimum, connectés par rail 1 px.
**6-7 Couleurs/Typographie** — Nœud : `color.state.*` selon l'événement (glyphe si terminé/échoué, COLOR-STATE-002) ; libellé : `type.body.sm` `color.text.primary` ; horodatage : `type.caption` `color.text.muted`, relatif ; valeurs techniques en mono (TYPO-001).
**8-9 États/Interactions** — Statique ; item cliquable si détail disponible ; focus A11Y-005. Le nouvel événement entre en `slide-in` (ANIM-011).
**10-11** — Compact : horodatage masqué, tooltip. Incorrect : timeline qui mélange plusieurs objets ; correct : un objet par timeline, regroupement en Activity Feed sinon.

- **TIMELINE-001 (MUST)** — Rail 1 px `color.border.subtle`, nœuds 8 px `color.state.*` avec glyphe obligatoire pour completed/failed (COLOR-STATE-002).
- **TIMELINE-002 (MUST)** — Libellé `type.body.sm` + horodatage relatif `type.caption` `color.text.muted` ; valeurs techniques en `font.mono` (TYPO-001).
- **TIMELINE-003 (SHOULD)** — Horizontale limitée à 6 étapes ; au-delà, basculer en verticale ou en Execution Timeline (monitoring.md).

## 9. Activity Feed

**1 Objectif** — Flux chronologique d'événements de plusieurs sources (agents, builds, tâches).
**2 Cas d'utilisation** — Panneau d'activités global ; onglet activité d'une vue.
**3 Variantes** — Global (multi-sources, avec origine) ; par objet (sans origine).
**4-5 Dimensions/Espacements** — Items : 44 px (2 lignes), padding horizontal `space.4` ; avatar/icône 20 px, gap `space.3` ; séparées par `color.border.subtle`.
**6-7 Couleurs/Typographie** — Hover `color.surface.hover` ; texte d'événement : `type.body.sm` `color.text.primary` avec entités en `color.text.link` (objet cliquable) ; horodatage : `type.caption` `color.text.muted`.
**8-9 États/Interactions** — Loading : 5 items skeletons (EMPTY-002) ; vide : Empty State (COMP-EMPTY-002) ; échec partiel : événements disponibles + bandeau (UX-010). Le nouvel item entre seul en `slide-in` (ANIM-011) ; pause de l'auto-scroll quand l'utilisateur remonte (voir STREAM-003). Clic sur une entité : navigation (UX-001).
**10-11** — Compact : 36 px par item. Incorrect : feed qui pousse le contenu sous l'utilisateur pendant sa lecture ; correct : ancrage bas + bouton « N nouveaux ».

- **FEED-001 (MUST)** — Item : source (avatar/icône 20 px) + événement `type.body.sm` (entités cliquables `color.text.link`) + horodatage relatif `type.caption`.
- **FEED-002 (MUST)** — Nouveau contenu : seul le nouvel item s'anime (`slide-in`, ANIM-011) ; auto-scroll suspendu dès que l'utilisateur remonte, indicateur « N nouveaux » non intrusif.
- **FEED-003 (MUST)** — États : skeletons au chargement, Empty State si vide, bandeau d'erreur sans masquer les événements disponibles (UX-006, UX-010).

## 10. Log Viewer

**1 Objectif** — Consulter un flux de logs techniques, chercher, filtrer par niveau.
**2 Cas d'utilisation** — Logs d'exécution d'un agent ; logs de build.
**3 Variantes** — Intégré (panneau, onglet) ; plein écran (détail d'exécution).
**4-5 Dimensions/Espacements** — Fond `color.background.inset` + bordure `color.border.subtle` (niveau 0i, COLOR-009), radius `radius.lg`, padding `space.3`. Toolbar au-dessus : hauteur 36 px (recherche, niveau, auto-scroll, copier). Lignes : `layout.row.height.compact` (28 px).
**6 Couleurs** — Texte : `color.text.primary` ; timestamps et métadonnées : `color.text.muted` ; niveaux : error `color.feedback.error.fg`, warn `color.feedback.warning.fg`, info `color.text.secondary`, debug `color.text.muted` (triade COLOR-003 pour error/warn).
**7 Typographie** — `type.mono.md` (`font.mono` obligatoire, TYPO-001), `tabular-nums` pour les timestamps, sélection activée (TYPO-010).
**8-9 États/Interactions** — Loading : skeletons de lignes ; vide : Empty State ; erreur de flux : bandeau inline (UX-010). Recherche : Search Input (SEARCH-001), matches surlignés fond `rgba(59,158,255,0.12)` + navigation entre matches (`Enter` suivant). Auto-scroll : activé par défaut en fin de flux, suspendu dès que l'utilisateur remonte (FEED-002). Filtrage par niveau : Button Group Segmented ou Select. Copie : sélection + bouton `copy` (TYPO-003). Virtualisation de rendu au-delà de 500 lignes — seuil dérogatoire au seuil général DATA-001 (> 200 lignes), justifié par le débit des flux en continu (rétention bornée, LOG-005).
**10-11** — Compact : `type.mono.sm`, toolbar 28 px. Incorrect : logs en `font.sans` ; correct : mono (TYPO-001). Incorrect : niveau marqué par couleur seule ; correct : préfixe texte ERROR/WARN (COLOR-006).

- **LOG-001 (MUST)** — Conteneur niveau 0i : fond `color.background.inset`, bordure `color.border.subtle`, texte `type.mono.md`, sélectionnable (TYPO-001, TYPO-010, COLOR-009).
- **LOG-002 (MUST)** — Niveaux error/warn/info/debug : couleur + préfixe texte explicite ; timestamps en tête de ligne, `tabular-nums`.
- **LOG-003 (MUST)** — Auto-scroll en fin de flux par défaut, suspendu au remontée utilisateur, bouton de retour au bas (« N nouvelles lignes ») ; jamais de défilement forcé pendant la lecture.
- **LOG-004 (MUST)** — Recherche intégrée (debounce 300 ms, matches surlignés tint accent, navigation `Enter`), filtre par niveau, copie de sélection (SEARCH-001, TYPO-003).
- **LOG-005 (MUST)** — Virtualisation de rendu au-delà de 500 lignes — seuil dérogatoire au seuil général DATA-001 (> 200 lignes), justifié par le débit des flux en continu ; rétention bornée (les lignes les plus anciennes sont paginées, pas accumulées).

## 11. Code Block

**1 Objectif** — Afficher du code, une commande, un diff court, avec copie en un clic.
**2 Cas d'utilisation** — Commande d'installation dans la doc ; extrait de config ; payload JSON.
**3 Variantes** — Simple (une commande) ; multi-lignes avec langage affiché ; avec numéros de ligne.
**4-5 Dimensions/Espacements** — Conteneur : niveau 0i (`color.background.inset`, `color.border.subtle`, radius `radius.lg`, COLOR-009), padding `space.3` / `space.4`. Header optionnel : hauteur 28 px (langage à gauche, `copy` à droite). Numéros de ligne : colonne fixe, `color.text.muted`.
**6-7 Couleurs/Typographie** — Code : `color.text.primary` en `type.mono.md` ; coloration syntaxique : limitée à 5 rôles (mot-clé `color.accent.400`, chaîne `color.state.completed` #3FB950, commentaire `color.text.muted`, nombre `color.state.pending` #B083F0, ponctuation `color.text.secondary` — valeurs locales) ; langage : `type.caption` `color.text.muted`.
**8-9 États/Interactions** — Sélection activée (TYPO-010) ; bouton `copy` : au hover du header ou toujours visible si multi-lignes, feedback « Copied » (toast TOAST-004 ou swap d'icône `check` 1,5 s) ; wrap : désactivé par défaut, scroll horizontal interne toléré ici (contenu technique) ; langage affiché si connu.
**10-11** — Compact : padding `space.2`. Incorrect : code block dans une carte inset décorative (COLOR-009) ; correct : réservé au contenu technique.

- **CODE-001 (MUST)** — Conteneur niveau 0i : `color.background.inset` + `color.border.subtle` + `radius.lg` ; code en `type.mono.md`, sélectionnable (COLOR-009, TYPO-001, TYPO-010).
- **CODE-002 (MUST)** — Bouton `copy` obligatoire, feedback « Copied » (toast ou icône `check` 1,5 s) ; langage affiché en `type.caption` si connu.
- **CODE-003 (SHOULD)** — Coloration syntaxique : 5 rôles maximum, tokens du système uniquement, pas de thème externe (VIS-006).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| BADGE-001 | Badge neutre et accent standardisés | MUST |
| BADGE-002 | Badge d'état sur la triade du token | MUST |
| BADGE-003 | Dimensions et typographie du badge | MUST |
| BADGE-004 | Badge cliquable = filtre | SHOULD |
| STATUS-001 | 9 états fermés, Status Indicator obligatoire | MUST |
| STATUS-002 | Glyphe + nom accessible | MUST |
| STATUS-003 | Pulse en renfort uniquement | MUST |
| STATUS-004 | Badge d'état : composition standard | SHOULD |
| TIP-001 | Délai 300 ms, patrons animés, z.tooltip | MUST |
| TIP-002 | Surface niveau 3, largeur max 240 px | MUST |
| TIP-003 | Contenu accessible via aria | MUST |
| TIP-004 | Tooltip n'est pas l'unique porteur | MUST |
| AVATAR-001 | Tailles 16/20/24/32 px | MUST |
| AVATAR-002 | Fallback initiales obligatoire | MUST |
| AVATAR-003 | Dot de statut en coin | MAY |
| PROG-001 | Barre 4 px, patrons progress/indeterminate | MUST |
| PROG-002 | role progressbar et aria | MUST |
| PROG-003 | Ring 16/24 px, valeur mono | MUST |
| PROG-004 | Échec : couleur + glyphe + signal externe | MUST |
| SKEL-001 | Géométrie identique au contenu final | MUST |
| SKEL-002 | Shimmer standardisé, reduced-motion | MUST |
| SKEL-003 | Zone annoncée Loading | MUST |
| COMP-EMPTY-001 | Structure icône/titre/description/action | MUST |
| COMP-EMPTY-002 | Trois variantes sémantiques | MUST |
| COMP-EMPTY-003 | Annonce aria-live, pas de saut | MUST |
| TIMELINE-001 | Rail et nœuds d'état standardisés | MUST |
| TIMELINE-002 | Libellé + horodatage relatif | MUST |
| TIMELINE-003 | Horizontale ≤ 6 étapes | SHOULD |
| FEED-001 | Item : source + événement + horodatage | MUST |
| FEED-002 | Animation du seul nouvel item, auto-scroll maîtrisé | MUST |
| FEED-003 | États loading/empty/error | MUST |
| LOG-001 | Conteneur inset, mono, sélectionnable | MUST |
| LOG-002 | Niveaux : couleur + préfixe texte | MUST |
| LOG-003 | Auto-scroll suspendu à la lecture | MUST |
| LOG-004 | Recherche, filtre, copie | MUST |
| LOG-005 | Virtualisation et rétention bornées | MUST |
| CODE-001 | Conteneur inset, mono | MUST |
| CODE-002 | Copie + langage affiché | MUST |
| CODE-003 | Coloration limitée aux tokens | SHOULD |
