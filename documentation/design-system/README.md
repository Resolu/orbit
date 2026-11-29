# Orbit Design System

**Source de vérité officielle de toutes les décisions d'interface d'Orbit et de ses plugins.**

Cette documentation est écrite pour être consommée par des agents IA chargés de développer les interfaces d'Orbit. Elle est prescriptive : les règles s'y appliquent telles quelles, avec un identifiant unique, un niveau d'obligation et une justification.

## 1. Philosophie en une phrase

Orbit est un **Developer Control Center** (70 % developer / 30 % mission control, références Linear, Vercel, Grafana) : un thème sombre hybride graphite/bleu nuit, une couleur signature bleu électrique réservée aux actions et à la sélection, des surfaces structurées plutôt que des cartes empilées, des animations courtes et utiles, et une densité d'information maîtrisée pour des sessions de travail longues.

## 2. Les 10 règles absolues (à connaître avant d'écrire une ligne)

1. **TOKEN-001** — Un composant ne consomme que des tokens sémantiques (`color.surface.primary`, `space.4`…). Aucune valeur brute. Valeurs et contrats : `tokens/README.md` et `tokens/tokens.json`.
2. **COMP-USE-001** — Si un composant du catalogue couvre le besoin, son utilisation est obligatoire. Créer un équivalent local est un défaut bloquant.
3. **COLOR-002** — Un seul accent dominant par vue : un seul bouton primaire visible.
4. **SURF-002** — Jamais de carte dans une carte. Maximum 2 niveaux de surface imbriqués.
5. **COLOR-STATE-001/002** — Les neuf états fonctionnels (idle, pending, running, paused, completed, failed, cancelled, offline, unknown) sont rendus uniquement par le Status Indicator, jamais par la couleur seule.
6. **ANIM-004** — Toute animation appartient à un patron nommé, durée ≤ 320 ms, désactivée sous `prefers-reduced-motion`.
7. **UX-006** — Toute interface implémente explicitement 8 états : loading, empty, error, success, disabled, read-only, partial data, offline.
8. **A11Y (toutes)** — WCAG 2.2 AA est non négociable : contrastes vérifiés (`tokens/README.md` §2.11), clavier complet, focus visible, noms accessibles.
9. **PLUGIN-001** — Un plugin ne définit jamais la palette, la typo, les espacements, les rayons ou les composants communs. Il consomme l'API de design d'Orbit (`plugins/component-api.md`).
10. **V-01 à V-37** — Toute interface passe la checklist de `validation/checklist.md` avant fusion.

## 3. Organisation de la documentation

```
design-system/
├── README.md                    <- ce fichier : entrée unique
├── principles/                  <- pourquoi : identité, principes visuels et UX
│   ├── identity.md              <- direction artistique, ce qu'Orbit n'est jamais
│   ├── visual-principles.md
│   └── ux-principles.md
├── tokens/                      <- LES VALEURS (source de vérité machine)
│   ├── README.md                <- définition de tous les tokens + contrastes WCAG
│   └── tokens.json              <- source machine importable
├── foundations/                 <- comment combiner les valeurs
│   ├── colors.md, typography.md, spacing.md, surfaces.md,
│   ├── borders.md, shadows.md, icons.md, animations.md
├── components/                  <- le catalogue, un domaine par fichier
│   ├── README.md                <- règles transverses des composants
│   ├── buttons.md, navigation.md, forms.md, cards.md,
│   ├── tables.md, feedback.md, data-display.md, monitoring.md
├── patterns/                    <- comment combiner les composants
│   ├── layouts.md, dashboards.md, empty-states.md, error-handling.md,
│   ├── asynchronous-operations.md, data-density.md,
│   ├── keyboard-and-search.md, time-and-i18n.md
├── plugins/                     <- le contrat des plugins
│   ├── integration.md, component-api.md, isolation.md
├── accessibility/
│   └── guidelines.md
└── validation/
    └── checklist.md             <- V-01 à V-37, exécutable en revue de PR
```

## 4. Ordre de lecture recommandé pour un agent IA

| Situation | Lecture minimale |
|---|---|
| Découvrir le système | Ce README → `tokens/README.md` → `principles/visual-principles.md` → `principles/ux-principles.md` |
| Développer une vue | Tokens → `foundations/` concernées → `components/README.md` + fichiers des composants utilisés → `patterns/layouts.md` |
| Développer un composant | Tokens → `foundations/` → `components/README.md` (COMP-USE-*) → un composant existant comme modèle de format |
| Développer une vue de supervision / dashboard | `patterns/dashboards.md` → `components/monitoring.md` → `patterns/data-density.md` |
| Développer un plugin | `plugins/integration.md` → `plugins/component-api.md` → `plugins/isolation.md` → puis « Développer une vue » |
| Revue de PR | `validation/checklist.md` (V-01 à V-37), chaque point référant à sa règle source |

Ne jamais consulter un seul fichier isolément : les composants supposent les fondations, les patterns supposent les composants.

## 5. Convention des règles

- Chaque règle a un **identifiant unique** (ex. `BTN-001`, `UX-005`, `PLUGIN-ISO-003`) et un niveau :
  - **MUST** — obligatoire. Un échec bloque la fusion.
  - **SHOULD** — fortement recommandé. Dérogation admise uniquement si justifiée par écrit dans la PR.
  - **MAY** — facultatif, recommandation contextuelle.
- Chaque fichier se termine par son **registre des règles** (ID / titre / niveau).
- Les règles se référencent entre elles par ID ; aucun doublon de définition dans le système.

## 6. Registre central des règles

Index complet des 436 règles du système (399 règles + 37 points de checklist V-xx). Pour le détail et la justification d'une règle, ouvrir le fichier indiqué.


### Principes — Identité (`principles/identity.md`)

| ID | Titre | Niveau |
|---|---|---|
| VIS-ID-001 | Pas de dashboard surchargé | MUST |
| VIS-ID-002 | Pas de terminal déguisé | MUST |
| VIS-ID-003 | Pas d'effets futuristes/lumineux | MUST |
| VIS-ID-004 | Pas d'assemblage de plugins | MUST |
| VIS-ID-005 | Pas de SaaS générique/marketing | MUST |

### Principes — Visuel (`principles/visual-principles.md`)

| ID | Titre | Niveau |
|---|---|---|
| VIS-001 | Trois plans | MUST |
| VIS-002 | Grille implicite 4 px | MUST |
| VIS-003 | Pas de donnée sans fonction | MUST |
| VIS-004 | Densité symétrique | MUST |
| VIS-005 | Contenu critique sans scroll | SHOULD |
| VIS-006 | Pas de stylisation locale | MUST |
| VIS-007 | Rendu déterministe | MUST |
| VIS-008 | Le vide comme outil | SHOULD |
| VIS-009 | Cinq états interactifs obligatoires | MUST |

### Principes — UX (`principles/ux-principles.md`)

| ID | Titre | Niveau |
|---|---|---|
| UX-001 | 2 interactions max pour les actions fréquentes | MUST |
| UX-002 | Feedback ≤ 200 ms | MUST |
| UX-003 | Modales = décisions, pas information | MUST |
| UX-004 | Préservation du contexte de navigation | MUST |
| UX-005 | Confirmation des opérations irréversibles | MUST |
| UX-006 | Huit états d'interface explicites | MUST |
| UX-007 | Raccourcis clavier conventionnés | MUST |
| UX-008 | Opérations longues : état persistant | MUST |
| UX-009 | Actions destructives isolées | SHOULD |
| UX-010 | Données partielles : pas de masquage | MUST |
| UX-011 | Drag-and-drop = raccourci seulement | SHOULD |
| UX-012 | Protection du travail non sauvegardé | MUST |
| UX-013 | Max 7 actions par zone | SHOULD |

### Tokens (`tokens/README.md`)

| ID | Titre | Niveau |
|---|---|---|
| TOKEN-001 | Consommation de tokens sémantiques uniquement | MUST |
| TOKEN-002 | Token d'abord, valeur ensuite | MUST |
| TOKEN-003 | tokens.json source de vérité, CSS variables d'exécution | MUST |
| TOKEN-004 | Couche sémantique thémable sans renommage | MUST |
| TOKEN-005 | Interdiction des tokens locaux de contournement | MUST |
| TOKEN-006 | Pas de token à usage unique sans risque | SHOULD |
| COLOR-STATE-001 | États rendus via Status Indicator | MUST |
| COLOR-STATE-002 | Jamais la couleur seule pour un état | MUST |
| COLOR-STATE-003 | Pas d'état ni de couleur d'état locale à un plugin | MUST |
| TYPO-SCALE-001 | Échelle typographique fermée | MUST |
| TYPO-SCALE-002 | micro interdit en lecture continue | MUST |
| RADIUS-001 | Échelle de rayons fermée, rayon interne cohérent | MUST |
| RADIUS-002 | radius.full fonctionnel uniquement | MAY |
| SHADOW-001 | Pas d'ombre sous le niveau 2 | MUST |
| SHADOW-002 | Superposé = bordure + ombre | MUST |
| ANIM-001 | Durée max 320 ms hors boucles | MUST |
| ANIM-002 | prefers-reduced-motion obligatoire | MUST |
| ANIM-003 | Animation jamais seule porteuse d'état | MUST |
| LAYOUT-BP-001 | Validation aux trois régimes de largeur | MUST |
| LAYOUT-BP-002 | Colonnes primary/secondary, pas de scroll horizontal par défaut | MUST |
| LAYOUT-Z-001 | Z-index par couches nommées uniquement | MUST |

### Fondations — Couleurs (`foundations/colors.md`)

| ID | Titre | Niveau |
|---|---|---|
| COLOR-001 | Accent réservé aux actions, liens, sélection, focus | MUST |
| COLOR-002 | Un seul accent dominant par vue | MUST |
| COLOR-003 | Triade fg/bg/border de feedback uniquement | MUST |
| COLOR-004 | Pas de noir/blanc purs comme fonds | MUST |
| COLOR-005 | Dégradés : masquage et shimmer uniquement | MUST |
| COLOR-006 | Jamais la couleur seule | MUST |
| COLOR-007 | Seuils de contraste AA et exceptions closes | MUST |
| COLOR-008 | Budget de couleurs par vue | SHOULD |
| COLOR-009 | Inset réservé aux zones techniques | SHOULD |
| COLOR-010 | Tints plafonnés à 12 % | MAY |

### Fondations — Typographie (`foundations/typography.md`)

| ID | Titre | Niveau |
|---|---|---|
| TYPO-001 | Données techniques en mono | MUST |
| TYPO-002 | Mono interdite sur les libellés d'interface | MUST |
| TYPO-003 | Valeurs techniques copiables | SHOULD |
| TYPO-004 | Hiérarchie par taille/graisse, pas par couleur | MUST |
| TYPO-005 | Saut hiérarchique = 2 niveaux minimum | MUST |
| TYPO-006 | 75 caractères max par ligne de lecture | MUST |
| TYPO-007 | Troncature centrale des valeurs longues + tooltip | MUST |
| TYPO-008 | Nombres alignés à droite, tabular-nums | MUST |
| TYPO-009 | Graisse max 600 | SHOULD |
| TYPO-010 | Texte informatif sélectionnable | MUST |

### Fondations — Espacements (`foundations/spacing.md`)

| ID | Titre | Niveau |
|---|---|---|
| SPACE-001 | Échelle fermée, multiples de 4 | MUST |
| SPACE-002 | Interne < inter-groupes | MUST |
| SPACE-003 | Pas de valeurs hors échelle | MUST |
| SPACE-004 | Icône-texte = 8 px | MUST |
| SPACE-005 | Marges négatives interdites | SHOULD |
| SPACE-006 | Hauteurs issues des tokens layout.* | MUST |

### Fondations — Surfaces (`foundations/surfaces.md`)

| ID | Titre | Niveau |
|---|---|---|
| SURF-001 | Identification fond+bordure, imbrication max 2 niveaux | MUST |
| SURF-002 | Pas de carte dans une carte | MUST |
| SURF-003 | Overlay 60 %, non interactif | MUST |
| SURF-004 | Hover/active standardisés | MUST |
| SURF-005 | Rendu de la sélection | MUST |
| SURF-006 | Ne pas encarter sans fonction | SHOULD |
| SURF-007 | Pas de carte pleine page en vue racine | MUST |
| SURF-008 | 1–4 surfaces par vue | SHOULD |
| SURF-009 | Fermeture des superposés | MUST |

### Fondations — Bordures (`foundations/borders.md`)

| ID | Titre | Niveau |
|---|---|---|
| BORD-001 | Trois rôles de bordure fermés | MUST |
| BORD-002 | 1 px partout, exceptions listées | MUST |
| BORD-003 | Dividers subtiles avec respiration | MUST |
| BORD-004 | Bordure seule au niveau 1 | SHOULD |
| BORD-005 | Bordures d'état | MUST |

### Fondations — Ombres (`foundations/shadows.md`)

| ID | Titre | Niveau |
|---|---|---|
| SHADOW-003 | Cinq niveaux fermés | MUST |
| SHADOW-004 | Ombres neutres, pas de glow | MUST |
| SHADOW-005 | Ombre associée au mouvement | SHOULD |
| SHADOW-006 | Overlay standardisé | MUST |

### Fondations — Icônes (`foundations/icons.md`)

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

### Fondations — Animations (`foundations/animations.md`)

| ID | Titre | Niveau |
|---|---|---|
| ANIM-004 | Patrons nommés fermés | MUST |
| ANIM-005 | Propriétés animables limitées | MUST |
| ANIM-006 | Renvoi : voir UX-002 | MUST |
| ANIM-007 | Renvoi : voir ANIM-002 | MUST |
| ANIM-008 | État permanent lisible statiquement | MUST |
| ANIM-009 | Effets interdits | MUST |
| ANIM-010 | Pas d'animation bloquante | MUST |
| ANIM-011 | Listes : seul le nouvel élément s'anime | SHOULD |
| ANIM-012 | Boucles réservées aux indicateurs | MUST |
| ANIM-013 | Transitions de vues standardisées | MUST |
| ANIM-014 | Panneau : le conteneur s'anime, pas le contenu | MUST |

### Composants — Règles transverses (`components/README.md`)

| ID | Titre | Niveau |
|---|---|---|
| COMP-USE-001 | Composant du catalogue obligatoire s'il couvre le besoin | MUST |
| COMP-USE-002 | Pas de re-stylage local, variantes uniquement | MUST |
| COMP-USE-003 | Documentation à 11 sections + registre obligatoire | MUST |
| COMP-USE-004 | États standards selon la matrice | MUST |
| COMP-USE-005 | Tokens sémantiques exclusivement | MUST |
| COMP-USE-006 | Clavier, nom accessible, Escape | MUST |
| COMP-USE-007 | Variante de plus basse complexité suffisante | SHOULD |

### Composants — Boutons et actions (`components/buttons.md`)

| ID | Titre | Niveau |
|---|---|---|
| BTN-001 | Un seul Primary par vue, exception toolbar documentée | MUST |
| BTN-002 | Tailles via layout.control.* uniquement | MUST |
| BTN-003 | Ghost sans bordure/fond, Tertiary en lien | MUST |
| BTN-004 | Danger réservé aux actions destructives + confirmation | MUST |
| BTN-005 | Loading : spinner + libellé conservé | MUST |
| BTN-006 | Clavier Enter/Space et focus ring | MUST |
| BTN-007 | Ordre des groupes d'actions | SHOULD |
| BTN-008 | Icon Button : aria-label + tooltip | MUST |
| BTN-009 | Icon Button carré | MUST |
| BTN-010 | Split Button : un seul tab stop, chevron via Enter/ArrowDown | MUST |
| BTN-011 | Dropdown Button : ouverture seule, jamais d'action | MUST |
| BTN-012 | Au-delà de 7 items : sous-menus ou recherche | SHOULD |
| BTN-013 | Segmented : exclusivité + pattern radiogroup | MUST |
| BTN-014 | Segments accolés, conteneur unique | MUST |

### Composants — Navigation (`components/navigation.md`)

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

### Composants — Formulaires (`components/forms.md`)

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

### Composants — Cartes et panneaux (`components/cards.md`)

| ID | Titre | Niveau |
|---|---|---|
| CARD-001 | Carte : surface + bordure, sans ombre | MUST |
| CARD-002 | Carte cliquable : hover/focus/sélection | MUST |
| CARD-003 | Pas de carte dans une carte | MUST |
| CARD-004 | Carte en échec : bordure d'état | MUST |
| CARD-005 | Titre neutre, jamais en accent | SHOULD |
| CARD-006 | Deux niveaux de panel et rien d'autre | MUST |
| CARD-007 | Header de panel standardisé | MUST |
| CARD-008 | Panel redimensionnable : clamp + clavier | MUST |
| METRIC-001 | Valeur mono, tabular-nums | MUST |
| METRIC-002 | Delta avec glyphe directionnel | MUST |
| METRIC-003 | Sparkline encadrée | MAY |
| METRIC-004 | Donnée manquante : « — », pas de masquage | MUST |

### Composants — Tableaux et listes de données (`components/tables.md`)

| ID | Titre | Niveau |
|---|---|---|
| TABLE-001 | Densités 28/36/44 px via layout.row.* | MUST |
| TABLE-002 | Colonnes primary/secondary, pas de scroll horizontal | MUST |
| TABLE-003 | Header sticky 36 px, z.sticky, tri standardisé | MUST |
| TABLE-004 | Sélection de ligne selon SURF-005 | MUST |
| TABLE-005 | Données techniques mono, troncature, tabular-nums | MUST |
| TABLE-006 | Actions par ligne : colonne fixe + menu | MUST |
| TABLE-007 | États de données : vide/loading/partiel | MUST |
| TABLE-008 | Virtualisation au-delà de 200 lignes | SHOULD |
| DLIST-001 | Ligne : icône + titre + métadonnées | MUST |
| DLIST-002 | Interactions identiques à la table | MUST |
| DLIST-003 | Statut via Status Indicator | SHOULD |
| KV-001 | Colonnes label/valeur standardisées | MUST |
| KV-002 | Copie au hover + confirmation | MUST |
| KV-003 | Valeurs longues en mode empilé | SHOULD |

### Composants — Feedback (`components/feedback.md`)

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

### Composants — Affichage de données (`components/data-display.md`)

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

### Composants — Supervision (`components/monitoring.md`)

| ID | Titre | Niveau |
|---|---|---|
| AGENT-001 | Mapping d'états agent sur color.state.* | MUST |
| AGENT-002 | Statut toujours visible, même en chargement | MUST |
| TASK-001 | Mapping d'états tâche + durée mono | MUST |
| TASK-002 | Clic = navigation, tooltip de transition | MUST |
| BUILD-001 | Mapping d'états build sur color.state.* | MUST |
| BUILD-002 | Échec : lien logs dans la ligne | MUST |
| EXEC-001 | Nœuds d'état standardisés avec glyphe | MUST |
| EXEC-002 | Durées mono, tabular-nums | MUST |
| EXEC-003 | Historique append-only, étape dépliable | MUST |
| EXEC-004 | Bascule horizontale/verticale en compact | MUST |
| LIVE-001 | Live : pulse + libellé + aria-label | MUST |
| LIVE-002 | Flux suspendu : dot idle + « Paused » | MUST |
| CONN-001 | Trois états de connexion fixés | MUST |
| CONN-002 | Déconnexion : données stale, pas d'effacement | MUST |
| CONN-003 | Reconnexion : compteur et annulation | MUST |
| STREAM-001 | Flux rendu par Log Viewer ou Activity Feed | MUST |
| STREAM-002 | Throttling 100 ms + virtualisation | MUST |
| STREAM-003 | Toolbar : pause, filtre, connexion | MUST |
| STREAM-004 | Pause sans perte d'événements | MUST |
| STREAM-005 | Compteur de débit affiché | SHOULD |

### Composants — Shared Components (`components/shared.md`)

| ID | Titre | Niveau |
|---|---|---|
| SHARED-001 | Consommation identique aux composants du catalogue (COMP-USE-001/002) | MUST |
| SHARED-002 | Une seule implémentation par composition, documentée ici | MUST |

### Patterns — Layouts et navigation (`patterns/layouts.md`)

| ID | Titre | Niveau |
|---|---|---|
| LAYOUT-010 | Cadre global structurel, non substituable | MUST |
| LAYOUT-011 | Un side panel par côté, bascule en overlay si trop étroit | MUST |
| LAYOUT-012 | Nav secondaire 200 px optionnelle | MAY |
| LAYOUT-013 | Redimensionnement : min 280 px, poignée 4 px, double-clic reset | MUST |
| LAYOUT-014 | Persistance des préférences par utilisateur et par vue | MUST |
| LAYOUT-015 | Régime compact : sidebar collapsée, tabs, colonnes secondary masquées | MUST |
| LAYOUT-016 | Fenêtres secondaires : mêmes tokens, always-on-top, jamais bloquantes | MUST |
| LAYOUT-017 | Scroll indépendant par zone, pas de scroll de page | MUST |
| LAYOUT-018 | Rien ne casse à 1024 px, min layout.panel.min respecté | MUST |

### Patterns — Dashboards (`patterns/dashboards.md`)

| ID | Titre | Niveau |
|---|---|---|
| DASH-001 | Header : titre, filtres, actions, refresh fixe à droite | MUST |
| DASH-002 | Max 6 metric cards en haut, grille responsive, min 160 px | MUST |
| DASH-003 | Metric card = affichage pur, pas de conteneur imbriqué | MUST |
| DASH-004 | Une seule zone de contenu principal | MUST |
| DASH-005 | Polling 30 s par défaut, configurable 5-300 s, par vue | MUST |
| DASH-006 | Indicateur « Updated Xs ago » obligatoire | MUST |
| DASH-007 | Refresh manuel toujours disponible, jamais bloquant | MUST |
| DASH-008 | Refresh sans re-render animé global, seules les lignes changées bougent | MUST |
| DASH-009 | Vues plugin conformes aux mêmes règles | MUST |

### Patterns — États d'interface (`patterns/empty-states.md`)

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

### Patterns — Erreurs (`patterns/error-handling.md`)

| ID | Titre | Niveau |
|---|---|---|
| ERR-001 | Quatre catégories, un canal d'affichage par catégorie | MUST |
| ERR-002 | Titre + description exploitable + action de sortie | MUST |
| ERR-003 | Pas d'erreur technique brute, stacktrace en Code Block replié | MUST |
| ERR-004 | Offline : bandeau, Connection Status, backoff 1-60 s | MUST |
| ERR-005 | Validation inline, erreur métier en toast + état persistant, file d'attente | MUST |
| ERR-006 | Error Boundary par plugin, erreur limitée à la zone | MUST |
| ERR-007 | Pas de capture croisée, canaux globaux du core uniquement | MUST |

### Patterns — Opérations asynchrones (`patterns/asynchronous-operations.md`)

| ID | Titre | Niveau |
|---|---|---|
| ASYNC-001 | Cinq classes, seuils fixes 200 ms / 2 s / 30 s | MUST |
| ASYNC-002 | Jamais bloquer la navigation, état visible partout | MUST |
| ASYNC-003 | Annulation proposée si possible, explicite sinon | MUST |
| ASYNC-004 | Courte : bouton loading, contenu conservé | MUST |
| ASYNC-005 | Longue : progression dans la zone + badge + toast final | MUST |
| ASYNC-006 | Très longue : panneau d'activités, navigation libre, historique | MUST |
| ASYNC-007 | Irréversible : confirmation UX-005, toast + historique | MUST |
| ASYNC-008 | État final toujours persisté, jamais toast seul | MUST |

### Patterns — Densité de données (`patterns/data-density.md`)

| ID | Titre | Niveau |
|---|---|---|
| DATA-001 | Virtualisation obligatoire > 200 lignes | MUST |
| DATA-002 | Pagination 50/100/250 ou scroll infini, jamais les deux | MUST |
| DATA-003 | Tri + filtres obligatoires > 50 lignes | MUST |
| DATA-004 | Colonnes primary/secondary, sélection multiple avec bulk actions | MUST |
| DATA-005 | Auto-scroll intelligent + bouton « Resume follow » | MUST |
| DATA-006 | Buffer 10 000 lignes, recherche et filtre par niveau toujours actifs | MUST |
| DATA-007 | Timestamps relatifs, absolu en tooltip | MUST |
| DATA-008 | Virtualisation des listes > 200 items | MUST |
| DATA-009 | Gros exports : opération très longue, bouton non bloquant | MUST |

### Patterns — Clavier et recherche (`patterns/keyboard-and-search.md`)

| ID | Titre | Niveau |
|---|---|---|
| KEYB-001 | Liste canonique fermée et réservée | MUST |
| KEYB-002 | Pas de conflit, séquences `g` pour le contexte vue | MUST |
| KEYB-003 | Raccourcis affichés dans menus et tooltips, aide `?` complète | MUST |
| KEYB-004 | Navigation clavier complète, Escape en cascade | MUST |
| SEARCH-001 | Palette unique, niveau 4, 640 px, Escape/clic extérieur | MUST |
| SEARCH-002 | Fuzzy, cinq groupes ordonnés, 5 résultats par groupe | MUST |
| SEARCH-003 | Palette intégralement clavier, sélection et requête conservées | MUST |
| SEARCH-004 | Navigation directe + mise en évidence de la cible | MUST |

### Patterns — Temps et i18n (`patterns/time-and-i18n.md`)

| ID | Titre | Niveau |
|---|---|---|
| I18N-001 | Anglais référence, chaînes externalisées, zéro texte en dur | MUST |
| I18N-002 | Pas de texte dans les images | MUST |
| I18N-003 | Interpolation par placeholders, pluralisation gérée | MUST |
| I18N-004 | Nombres localisés, tabular-nums, techniques non localisés | MUST |
| TIME-001 | ISO 8601 en mono pour les données techniques | MUST |
| TIME-002 | Relatif par défaut + tooltip absolu, maj chaque minute | MUST |
| TIME-003 | Fuseau utilisateur, fuseau visible dans les tooltips | MUST |
| TIME-004 | Données distantes en local, original + fuseau en tooltip | MUST |

### Plugins — Intégration (`plugins/integration.md`)

| ID | Titre | Niveau |
|---|---|---|
| PLUGIN-001 | Interdiction de redéfinir les fondations | MUST |
| PLUGIN-002 | Pas de duplication de composant | MUST |
| PLUGIN-003 | Composants de domaine autorisés sur fondations | MUST |
| PLUGIN-ARCH-001 | Pas d'import inter-plugins | MUST |
| PLUGIN-ARCH-002 | Accès via API de design uniquement | MUST |
| PLUGIN-NAV-001 | Navigation via le système d'Orbit | MUST |
| PLUGIN-NAV-002 | Section de navigation à partir de 3 vues | MUST |
| PLUGIN-EXC-001 | Exceptions tracées | MUST |
| PLUGIN-EXC-002 | Exceptions locales | SHOULD |
| PLUGIN-CONTRIB-001 | Livrer puis migrer | SHOULD |

### Plugins — API de design (`plugins/component-api.md`)

| ID | Titre | Niveau |
|---|---|---|
| PLUGIN-API-001 | Accès via orbit.ui uniquement | MUST |
| PLUGIN-API-002 | API en lecture seule | MUST |
| PLUGIN-API-003 | Versionning et refus de chargement incompatible | MUST |
| PLUGIN-API-004 | Tokens résolus au rendu | MUST |
| PLUGIN-API-005 | Pas de surcharge de style des Core Components | MUST |
| PLUGIN-API-006 | Confirmations via dialogs.confirm | MUST |

### Plugins — Isolation (`plugins/isolation.md`)

| ID | Titre | Niveau |
|---|---|---|
| PLUGIN-ISO-001 | Scoping obligatoire des styles de plugin | MUST |
| PLUGIN-ISO-002 | --orbit-* en lecture seule | MUST |
| PLUGIN-ISO-003 | Priorité : hôte > core > plugin | MUST |
| PLUGIN-ISO-004 | Ressources tierces encapsulées | MUST |
| PLUGIN-ISO-005 | Superpositions via API uniquement | MUST |
| PLUGIN-ISO-006 | Pas de mutation du DOM hors racine | MUST |
| PLUGIN-ISO-007 | Couleurs métier déclarées | MUST |
| PLUGIN-ISO-008 | Couleur métier en tint de donnée uniquement | SHOULD |

### Accessibilité (`accessibility/guidelines.md`)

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

### Validation — Checklist (V-xx) (`validation/checklist.md`)

| ID | Titre | Niveau |
|---|---|---|
| V-01 | Aucune couleur hors tokens sémantiques (scan des valeurs hex/rgb en dur) | MUST |
| V-02 | Aucune police/taille/poids hors échelle typographique | MUST |
| V-03 | Tous les espacements ∈ échelle `space.*` (pas de 10/14/18/28/36 px) | MUST |
| V-04 | Rayons ∈ `radius.*` ; rayon interne ≤ rayon conteneur − padding | MUST |
| V-05 | Composants issus du catalogue ; toute création justifiée en PR | MUST |
| V-06 | Un seul accent dominant par vue ; pas de double bouton primaire | MUST |
| V-07 | Pas d'ombre au niveau 1, bordure+ombre aux niveaux 2+ | MUST |
| V-08 | Imbrication de surfaces ≤ 2 niveaux ; pas de carte dans une carte | MUST |
| V-09 | Icônes Lucide uniquement, tailles standard, pas d'emoji | MUST |
| V-10 | Hiérarchie visuelle : un seul `type.display`/`title.xl` par vue, sauts ≥ 2 niveaux | MUST |
| V-11 | Les 8 états d'interface sont implémentés (loading, empty, error, success, disabled, read-only, partial, offline) | MUST |
| V-12 | Toute action a un feedback ≤ 200 ms ; opérations async selon le pattern | MUST |
| V-13 | Opérations irréversibles confirmées avec nom de l'objet | MUST |
| V-14 | Contexte de navigation préservé (scroll, filtres, sélection) | MUST |
| V-15 | Aucune erreur technique brute ; erreurs exploitables + action de sortie | MUST |
| V-16 | Aucune modale purement informative | MUST |
| V-17 | Raccourcis clavier déclarés pour les actions fréquentes | MUST |
| V-18 | Données partielles : affichage + indicateur, pas de masquage | MUST |
| V-19 | Aucun style global ajouté hors Design System (pas de CSS global de plugin) | MUST |
| V-20 | Dimensions issues de `layout.*` (pas de hauteur de ligne/contrôle arbitraire) | MUST |
| V-21 | Vue validée en compact / regular / wide ; rien ne casse à 1024 px | MUST |
| V-22 | Tableaux : colonnes primary/secondary, pas de scroll horizontal par défaut ; virtualisation si > 200 lignes | MUST |
| V-23 | Animations : patrons nommés uniquement, ≤ 320 ms, propriétés animables limitées | MUST |
| V-24 | Z-index issus des couches nommées uniquement | MUST |
| V-25 | Listes temps réel : seuls les nouveaux éléments s'animent ; rafraîchissement selon pattern | SHOULD |
| V-26 | Contrastes ≥ 4.5:1 (texte) et 3:1 (indicateurs), exceptions §2.11 uniquement | MUST |
| V-27 | Navigation clavier complète, focus visible, focus trap sur modales, Escape en cascade | MUST |
| V-28 | Noms accessibles sur tous les contrôles ; Icon Buttons avec aria-label + tooltip | MUST |
| V-29 | aria-live sur les changements asynchrones ; alternative texte aux indicateurs animés | MUST |
| V-30 | prefers-reduced-motion pris en charge | MUST |
| V-31 | Labels visibles permanents ; erreurs liées aux champs (`aria-describedby`) | MUST |
| V-32 | Plugin consomme l'API de design d'Orbit (tokens, composants, services UI) ; aucune définition locale de couleur/typo/spacing | MUST |
| V-33 | Aucune duplication d'un Core Component ; réutilisation obligatoire | MUST |
| V-34 | Styles isolés (scoping) ; aucune fuite vers l'hôte | MUST |
| V-35 | États fonctionnels rendus via Status Indicator central | MUST |
| V-36 | Routes, entrées de navigation et raccourcis du plugin déclarés dans son manifeste | MUST |
| V-37 | Icônes du plugin déclarées et sans collision de sens | SHOULD |

## 7. Hypothèses et décisions assumées

- **Stack non encore implémentée** : au moment de la rédaction, le dépôt ne contient pas de code frontend. Le système est donc framework-agnostique : les tokens sont définis dans `tokens.json` et exposés en variables CSS `--orbit-*` ; les composants sont spécifiés par leur comportement, leurs états et leurs tokens, pas par leur implémentation. Cette convention sera alignée avec le framework retenu (composants fonctionnels attendus) sans changer les contrats documentés.
- **Anglais** : la langue de référence de l'interface est l'anglais (I18N-001) ; la documentation est en français car elle vise les agents de développement du projet.
- **Thème clair** : non livré en v1, mais l'architecture de tokens (primitives vs sémantiques, TOKEN-004) le permet sans renommer quoi que ce soit.
- **Exceptions WCAG documentées** : bordures de composants (< 3:1, rôle décoratif, cf. `tokens/README.md` §2.11) et `text.disabled`. Ce sont les deux seules.

## 8. Faire évoluer ce Design System

1. Nouveau token : proposition dans `tokens/README.md` + `tokens.json`, avec justification et impact sur les composants.
2. Nouveau composant : proposition issue d'un besoin plugin réel (PLUGIN-CONTRIB-001), documentée selon COMP-USE-003 (11 sections + registre).
3. Changement de règle MUST : nécessite une revue explicite, la mise à jour du registre de ce README et de `validation/checklist.md`.
4. Les « Tokens candidats » signalés en fin de fichiers de composants sont les évolutions en attente ; ils sont promus via le point 1.
