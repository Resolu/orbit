# Monitoring

Composants du domaine opérationnel : agents, tâches, builds, exécutions, connexions, flux temps réel. Ces composants réutilisent Status Indicator (COLOR-STATE-001) et les 9 états canoniques (`color.state.*`) — aucune couleur ni état local (COLOR-STATE-003).

## 1. Agent Status, Task Status, Build Status

**1 Objectif** — Rendre le statut d'une entité opérationnelle (agent, tâche, build) avec ses attributs propres, sur la base unique du Status Indicator.
**2 Cas d'utilisation** — Ligne de la liste des agents ; file de tâches ; historique de builds.
**3 Variantes** — Compact (dot seul + tooltip) ; standard (dot + libellé) ; badge (dot + libellé en pill, cf. data-display.md STATUS-004).
**4 Dimensions** — Dot 8 px inline / 12 px standalone ; badge : hauteur 20 px (BADGE-003). Cellule de table : hauteur selon densité (TABLE-001).
**5 Espacements** — Gap dot-libellé `space.2` ; en cellule de table, alignement vertical centré.
**6 Couleurs** — Mapping strict sur `color.state.*` (tokens/README.md §2.10) :
- Agent : idle → `idle`, running → `running`, paused → `paused`, hors ligne → `offline`, inconnu → `unknown`, démarrage en attente → `pending`.
- Tâche : en attente → `pending`, en cours → `running`, en pause → `paused`, terminée → `completed`, échouée → `failed`, annulée → `cancelled`, jamais lancée → `idle`.
- Build : en file → `pending`, en cours → `running`, réussi → `completed`, échoué → `failed`, annulé → `cancelled`.
**7 Typographie** — Libellé : `type.body.sm` (standard) / `type.caption` (inline) ; durée en cours : `type.mono.sm` `tabular-nums` (TYPO-001).
**8 États** — Statique ; running : pulse `state-pulse` en renfort (STATUS-003) ; chargement du statut : dot `unknown` + libellé, jamais de suppression de l'indicateur (UX-010).
**9 Interactions** — Clic : ouvre le détail (navigation, UX-001) ; tooltip au survol : état complet + horodatage de dernière transition (TIP-001).
**10-11** — Compact : dot 6 px + glyphe en tooltip. Incorrect : un état « booting » vert local à un plugin ; correct : `pending` (COLOR-STATE-003). Incorrect : Build Status avec sa propre palette ; correct : mapping ci-dessus.

- **AGENT-001 (MUST)** — Agent Status : mapping idle/running/paused/offline/unknown/pending exclusivement sur `color.state.*`, rendu par Status Indicator (COLOR-STATE-001).
- **AGENT-002 (MUST)** — Statut chargé : dot `unknown` + libellé pendant le chargement, jamais d'absence d'indicateur (UX-010).
- **TASK-001 (MUST)** — Task Status : mapping pending/running/paused/completed/failed/cancelled/idle exclusivement sur `color.state.*` (COLOR-STATE-001) ; durée en cours en `type.mono.sm` `tabular-nums`.
- **TASK-002 (MUST)** — Clic sur un statut de tâche : navigation vers le détail de l'exécution (UX-001) ; tooltip avec horodatage de dernière transition.
- **BUILD-001 (MUST)** — Build Status : mapping pending/running/completed/failed/cancelled exclusivement sur `color.state.*` ; un build en file affiche `pending`, jamais une variante locale.
- **BUILD-002 (MUST)** — Build en échec : statut + lien direct vers les logs de l'exécution dans la même ligne (accessibilité UX-001) ; le rouge n'est jamais porteur seul (COLOR-006).

## 2. Execution Timeline

**1 Objectif** — Décomposer une exécution (agent, build, workflow) en étapes avec durées, horizontale ou verticale.
**2 Cas d'utilisation** — Détail d'un build : Checkout (2,1 s) → Install (48 s) → Test (3 min 12 s) → Deploy (7 s).
**3 Variantes** — Horizontale (header de détail, ≤ 6 étapes, TIMELINE-003) ; verticale (panneau, nombre illimité) ; étape repliable (logs de l'étape).
**4-5 Dimensions/Espacements** — Nœuds : dot 12 px (`radius.full`), reliés par rail 1 px ; horizontal : nœuds espacés de `space.6` minimum ; vertical : items de 36 px (`layout.row.height.default`), gap `space.2`. Bloc d'étape : nom, durée, badge de statut.
**6-7 Couleurs/Typographie** — Nœud : `color.state.*` de l'étape (glyphes : check, croix, pulse, horloge, COLOR-STATE-002) ; rail des étapes terminées : `color.border.strong`, à venir : `color.border.subtle` ; nom d'étape : `type.body.md` ; durée : `type.mono.sm` `tabular-nums` `color.text.secondary` (TYPO-001, TYPO-008) ; horodatage de début : `type.caption` `color.text.muted`.
**8 États** — Étape : pending (horloge), running (pulse + durée qui s'incrémente en mono), completed (check + durée figée), failed (croix + durée), cancelled (cercle barré). Étape échouée : dépliable pour afficher les logs (LOG-001) ; reprise d'exécution : la nouvelle exécution ajoute ses étapes, sans réécrire l'historique (UX-010).
**9 Interactions** — Étape cliquable : déplie les logs et métriques de l'étape ; focus A11Y-005, `Enter` déplie, `Escape` replie. Étapes horizontales navigables aux flèches (A11Y-008).
**10 Responsive** — Compact : horizontale devient verticale automatiquement (même contenu) ; Wide : durées visibles sur toutes les étapes.
**11 Erreurs à éviter** — Incorrect : durée « ~3 min » en `font.sans` ; correct : `3m 12s` en mono `tabular-nums`. Incorrect : étapes qui changent de statut rétroactivement ; correct : append-only (UX-010).

- **EXEC-001 (MUST)** — Nœuds `color.state.*` 12 px + glyphe obligatoire, rails `color.border.strong` (terminé) / `color.border.subtle` (à venir) (COLOR-STATE-002).
- **EXEC-002 (MUST)** — Durées en `font.mono` `tabular-nums` (`type.mono.sm`) ; étape running : durée qui s'incrémente, figée au terme (TYPO-001, TYPO-008).
- **EXEC-003 (MUST)** — Historique append-only : une reprise n'écrase jamais les étapes précédentes ; étape failed dépliable vers les logs (UX-010, LOG-001).
- **EXEC-004 (MUST)** — Compact : bascule automatique horizontale → verticale, même contenu, aucune donnée perdue (LAYOUT-BP-001).

## 3. Live Activity Indicator

**1 Objectif** — Signaler qu'une entité produit de l'activité en temps réel (log qui s'écrit, exécution en cours).
**2 Cas d'utilisation** — Onglet « Logs » d'un agent running : point live à côté du titre.
**3 Variantes** — Point pulsant + libellé « Live » ; point pulsant seul (cellule dense, avec tooltip).
**4-5 Dimensions/Espacements** — Point 8 px + halo de pulse ; gap au libellé `space.2`. Position : à droite du titre de la zone, `space.2` du titre.
**6-7 Couleurs/Typographie** — Point : `color.state.running` (#45C4FF), pulse `state-pulse` 2 s (renfort, ANIM-008) ; libellé « Live » : `type.caption`, `color.state.running` (texte autorisé : couleur d'état = colonne Texte du token) ; alternative statique : libellé « Live » sans pulse sous `prefers-reduced-motion` (ANIM-002, A11Y-011).
**8-9 États/Interactions** — Deux états seulement : live (pulse) / arrêté (dot `idle` + libellé « Paused » si le flux est suspendu par l'utilisateur, sinon pas d'indicateur). Statique par nature ; non interactif.
**10-11** — Compact : point seul + tooltip « Live ». Incorrect : point cyan pulsant sans libellé ni alternative texte (ANIM-008, A11Y-011) ; correct : « Live » + `aria-label`.

- **LIVE-001 (MUST)** — Point 8 px `color.state.running` + pulse `state-pulse` 2 s en renfort d'un libellé « Live » exposé visuellement et via `aria-label` (ANIM-008, A11Y-011, COLOR-STATE-002).
- **LIVE-002 (MUST)** — Flux suspendu par l'utilisateur : dot `color.state.idle` + libellé « Paused » ; reprise au clic sur l'indicateur ou le bouton de retour au bas (LOG-003).

## 4. Connection Status

**1 Objectif** — État de la connexion à une source distante (API, agent, plugin externe).
**2 Cas d'utilisation** — Indicateur dans le header d'un panneau de logs distants ; statut d'un agent.
**3 Variantes** — Compact (dot seul + tooltip) ; standard (icône + libellé) ; avec compteur de reconnexion.
**4-5 Dimensions/Espacements** — Icône 16 px (`plug-zap` connecté / `plug-off` déconnecté, ICON-008), gap `space.2` au libellé. Compteur : `type.mono.sm`.
**6-7 Couleurs/Typographie** — Connecté : `color.state.completed` (#3FB950) + libellé « Connected » ; déconnecté : `color.state.failed` (#F85149) + « Disconnected » ; reconnexion en cours : `color.state.pending` (#B083F0) + « Reconnecting » + compteur de tentatives. Libellé : `type.caption`. Icône de niveau : glyphe obligatoire (COLOR-STATE-002).
**8 États** — Connecté, déconnecté, reconnexion (tentative n/N affichée). Déconnecté : le contenu du panneau reste visible mais marqué stale (bandeau Alert info « Dernières données il y a 2 min », UX-010, ALERT-001) ; les données ne sont jamais effacées.
**9 Interactions** — Clic : ouvre le détail de connexion (endpoint, dernière tentative) ; `Enter` au clavier. La reconnexion est automatique avec backoff, annulable depuis le détail.
**10-11** — Compact : dot seul + tooltip. Incorrect : panneau vidé à la déconnexion ; correct : données figées + bandeau (UX-010). Incorrect : libellé « Online » local ; correct : « Connected ».

- **CONN-001 (MUST)** — Trois états sur `color.state.*` : Connected (`completed`), Disconnected (`failed`), Reconnecting (`pending`) + glyphe `plug-zap`/`plug-off` ; libellés fixes, non localisables par plugin (COLOR-STATE-001, COLOR-STATE-003).
- **CONN-002 (MUST)** — Déconnexion : les données affichées restent visibles, marquées stale par un bandeau Alert info avec horodatage de fraîcheur (UX-010, ALERT-001).
- **CONN-003 (MUST)** — Reconnexion : tentatives affichées (`type.mono.sm`, ex. « attempt 3/10 »), backoff automatique, annulation possible depuis le détail.

## 5. Event Stream

**1 Objectif** — Afficher un flux d'événements temps réel haute fréquence sans dégrader l'interface.
**2 Cas d'utilisation** — Flux d'événements système ; sortie d'exécution à fort débit ; activité globale des agents.
**3 Variantes** — Brut (comme Log Viewer, réutilise LOG-001) ; structuré (items d'Activity Feed, FEED-001) ; filtrable par type d'événement.
**4-5 Dimensions/Espacements** — Hérite du conteneur : inset (LOG-001) ou surface (FEED-001). Lignes 28 px. Toolbar de filtres : 36 px.
**6-7 Couleurs/Typographie** — Comme le composant hôte ; type d'événement en Badge (BADGE-001) ; timestamps en mono `tabular-nums`.
**8 États** — Connexion : Connection Status dans la toolbar (CONN-001) ; vide : Empty State ; débit élevé : indicateur « n ev/s » en `type.mono.sm` dans la toolbar.
**9 Interactions** — Pause/reprise du flux (bouton pause dans la toolbar, LIVE-002) ; filtre par type (Select ou Button Group Segmented, BTN-013) ; recherche (SEARCH-001) ; virtualisation obligatoire (DATA-001).
**10 Responsive** — Compact : filtres réduits à un Select.
**11 Erreurs à éviter** — Incorrect : re-render complet à chaque événement à 100 ev/s (jank, ANIM-005) ; correct : batching + virtualisation (STREAM-002). Incorrect : animation de l'ensemble de la liste à chaque arrivée ; correct : ANIM-011.

- **STREAM-001 (MUST)** — Un flux temps réel est rendu par Log Viewer (brut) ou Activity Feed (structuré) ; pas de conteneur nouveau (COMP-USE-001).
- **STREAM-002 (MUST)** — Throttling de rendu : les événements sont groupés par lots de 100 ms maximum (valeur locale), la liste est virtualisée au-delà de 500 items — seuil dérogatoire au seuil général DATA-001 (> 200 lignes), justifié par le débit temps réel (ANIM-011).
- **STREAM-003 (MUST)** — Contrôles obligatoires dans la toolbar : pause/reprise (LIVE-002), filtre par type, Connection Status (CONN-001) ; auto-scroll suspendu à la remontée utilisateur (FEED-002).
- **STREAM-004 (MUST)** — Pause = le flux continue d'arriver en mémoire (compteur « n en attente » affiché) et se rejoue à la reprise ; les événements ne sont jamais perdus silencieusement.
- **STREAM-005 (SHOULD)** — Débit élevé : compteur « n ev/s » en `type.mono.sm` dans la toolbar pour rendre le détail perceptible (VIS-003).

## Tokens candidats

- Promu dans tokens/README.md depuis la v1.0 : `layout.exec.node.size` = 12 px (nœud d'Execution Timeline et de Timeline ; le point inline de statut reste `radius.full` + 8 px, documenté dans data-display.md).
- `stream.render.batch.ms` = 100 ms — paramètre de throttling du rendu (candidat à promotion en token technique).
- `stream.virtualize.threshold` = 500 items — seuil partagé avec LOG-005 (candidat à promotion) ; le seuil général des tables et listes reste 200 lignes (DATA-001).
- Couleurs de coloration syntaxique (data-display.md CODE-003) : si réutilisées au-delà du Code Block, promouvoir en tokens sémantiques `color.code.*`.

## Registre des règles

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
