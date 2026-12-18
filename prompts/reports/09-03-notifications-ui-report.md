# Rapport — 09-03 UI des notifications

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** : les critères 1–8 sont remplis, aucun MUST de la checklist V-01..V-37
n'échoue sur le périmètre livré, `documentation/` est intacte et aucun commit n'a été
fait. Deux limites sont explicitement suivies (voir « Risques / limites ») : l'export des
demandes est assemblé côté UI à partir de l'API admin existante (pas d'endpoint de
streaming dédié) et la résolution de cible s'appuie sur le registre de navigation fourni
par le Core (il n'existe pas d'endpoint `resolve_target` pour les notifications
informatives). Aucune ne remet en cause un MUST.

Revue orchestrateur (rejouée) : typecheck/lint verts, Vitest **350/350**, E2E
notifications **5 passed**, `make test` complet **1481 passed, 4 warnings**. Points tranchés :
export client borné **accepté** (suivi : endpoint Core streamé), résolution via registre de
navigation **acceptée**, icône de source avec repli **acceptée**, son optionnel désactivé par
défaut **accepté**, réouverture automatique de la modale pour une demande critique déjà pending
au chargement **non retenue** (non intrusive ; la demande reste joignable via badge/centre) —
**accepté**. Promotion UI-EVOL-04 du Request Card au catalogue : consignée en **G8** de
`documentation-corrections.md` (proposition, non appliquée).

## Résumé

La surface UI des notifications est implémentée dans l'UI Host (Vue 3 + TS) et branchée
sur l'API d'administration de 09-01/09-02 et le canal `/api/core/events` de 04-04 :

- **Panneau de la cloche** : 320 px (niveau 3, `z.panel`), groupé par jour (NOTIF-003),
  horodatages relatifs, états lu/non lu conformes (tint accent + dot / surface primaire,
  NOTIF-001), filtres non lues/toutes (CUI-1305), « Tout marquer lu » et « Vider »
  (confirmé, CONFIRM-001) qui ne vide **que** la consultation locale (CUI-1304), lien
  « Voir tout l'historique ».
- **Page `/notifications`** : historique paginé (DATA-002), filtres catégorie / niveau /
  priorité / source / état de demande, groupement par jour, recherche (CUI-307), export
  CSV de l'historique des demandes (CUI-1316), clic → résolution de la cible puis
  marquage lu (NOTIF-002).
- **Toasts** : quota 3 avec remplacement du plus ancien non critique (TOAST-001), 5 s,
  pause au hover (comportement du `DsToastHost` existant), erreur critique persistante,
  `role="alert"` pour error / `aria-live="polite"` sinon (TOAST-004) ; `low` ne produit
  jamais de toast, `normal` un toast standard, `critical` un toast persistant
  (CUI-1306/1307).
- **Modale des demandes `critical`** (UI-DEC-P05) : niveau 4, overlay, focus trap, focus
  initial sur « Decide later », `Escape` = mise en attente explicite (la demande reste
  `pending`, 13 §4.2). Réglable, mais jamais désactivée silencieusement : le réglage
  affiche la parade CUI-1314.
- **Request Card** : source + titre, corps en texte pur (CUI-1302), contenu technique en
  `DsCodeBlock` copiable, actions du plugin, compte à rebours mono `tabular-nums` sous
  une minute (CUI-1313), état final et boutons désactivés après réponse (CUI-1309), carte
  `expired` conservée (CUI-208).
- **Badge** : ne compte que les non lues (CUI-1303), fond danger si une demande critique
  est en attente, absent à zéro (jamais « 0 », 13 §9).
- **Écrans de remplacement** (13 §8.1) : plugin désactivé (+ activation si possible),
  désinstallé, page inexistante (+ vue racine), permission insuffisante ; toujours un
  retour fonctionnel, notification consultable et marquée lue.
- **Réglages Paramètres > Notifications** (13 §6) : toasts par niveau, priorité minimale,
  durée, sources désactivées avec compteur, son (optionnel, off par défaut), modale des
  demandes critiques + parade, groupement par jour, horodatage relatif.
- **Temps réel / états** : événements `core.notification.created/read/request.resolved`
  consommés, réconciliation GET au resume (DEC-T13), loading skeletons, empty, error
  (bandeau dans le panneau, le reste continue), partial (EMPTY-007), perte de WebSocket
  → Connection Status et données figées jamais vidées (CONN-002).

## Fichiers créés / modifiés

### Créés

- `ui/src/types/notifications.ts` — contrat TS des notifications/demandes (miroir des
  modèles Core de 09-01/09-02).
- `ui/src/services/notifications.ts` — projections pures : source vérifiée, politique de
  canal (CUI-1306), cible bornée (CUI-1317/1318) et résolution 13 §8.1, groupement par
  jour, compte à rebours, CSV d'export, temps relatif.
- `ui/src/services/notification-events.ts` — seam étroit sur `/api/core/events` (parsers
  stricts, état de connexion, resume).
- `ui/src/stores/notifications.ts` — état unique (panneau, page, modale, toasts), actions
  de lecture/réponse, application des événements, export.
- `ui/src/components/notifications/NotificationBell.vue` — cloche + badge + abonnement
  temps réel + résolution des clics.
- `ui/src/components/notifications/NotificationPanel.vue`
- `ui/src/components/notifications/NotificationItem.vue`
- `ui/src/components/notifications/RequestCard.vue`
- `ui/src/components/notifications/CriticalRequestModal.vue`
- `ui/src/components/notifications/NotificationsPage.vue`
- `ui/src/components/notifications/NotificationTargetScreen.vue`
- `ui/tests/notifications.spec.ts` — 17 tests Vitest.
- `tests/e2e/test_notifications_ui.py` — 5 tests E2E réels (Core + Vite + Chromium) avec
  un petit plugin `notify-demo` installé dans l'environnement temporaire.
- `prompts/reports/09-03-notifications-ui-report.md` (ce rapport).

### Modifiés

- `ui/src/services/core-api.ts` — méthodes typées de l'API admin notifications
  (liste/counters/read-all/read/detail, demandes liste/détail/réponse).
- `ui/src/services/ui-preferences.ts` — préférences additives (toasts par niveau,
  sources désactivées, son, modale critique, groupement, temps relatif), défauts stables.
- `ui/src/i18n/en.ts` — clés `notifications.*` et réglages associés (anglais, I18N-001).
- `ui/src/components/AppShell.vue` — la cloche est rendue dans le slot header
  `notifications` (aucune autre modification du shell).
- `ui/src/components/pages/RouteView.vue` — branche de la route `notifications`.
- `ui/src/components/settings/NotificationsSettings.vue` — sections 13 §6.
- `ui/src/services/navigation-model.ts` et `ui/src/composables/useShellShortcuts.ts` —
  raccourci `g n` vers la page (V-17).

### Supprimés

Aucun.

## Composants concernés

Aucun composant du **catalogue** n'a été créé ni modifié. La surface compose des
composants `ds/` existants : DsButton, DsSegmented, DsSelect, DsSearchInput, DsToggle,
DsCheckbox, DsSlider, DsPanel, DsAlert, DsBadge, DsCodeBlock, DsConfirmationDialog,
DsConnectionStatus, DsEmptyState, DsErrorState, DsSkeleton, DsToastHost. COMP-USE-001
(V-05) est respecté.

La **Request Card** est aujourd'hui un composant applicatif
(`ui/src/components/notifications/RequestCard.vue`), pas une entrée du catalogue : la
promotion UI-EVOL-04 dans `documentation/design-system/` est **proposée** au décideur
humain, jamais appliquée (documentation intacte).

## Tests exécutés et résultats

| Commande | Résultat |
|---|---|
| `cd ui && npm run typecheck` | **PASS** (vue-tsc, aucune erreur) |
| `cd ui && npm run lint` | **PASS** (eslint, 0 avertissement) |
| `cd ui && npm run test` | **PASS** — 350 tests, 35 fichiers (dont 17 notifications) |
| `uv run pytest tests/e2e/test_notifications_ui.py -q --no-cov` | **PASS** — 5 tests |
| `uv run ruff check tests/e2e/test_notifications_ui.py` | **PASS** |
| `uv run ruff format --check tests/e2e/test_notifications_ui.py` | **PASS** |
| `make test` (pytest complet, couverture) | **PASS** — 1481 passed, 4 warnings (8 min) |

Backend non modifié : `ruff`/`mypy` complets n'étaient pas requis, mais le fichier de test
E2E ajouté passe `ruff check` et `ruff format --check`. Aucun flaky observé sur cette
exécution ; les tests connus pour être flaky sous charge n'ont pas échoué.

### Tests E2E réels (5)

1. `test_informative_cycle_panel_page_and_target` — badge non lues, entrée non lue du
   panneau, page `/notifications`, clic sur une notification informative → route du
   plugin cible + marquage lu, badge décrémenté.
2. `test_critical_request_modal_defer_and_answer` — réactivation du plugin pendant que
   la page est ouverte → toast critique persistant + modale niveau 4 ; « Decide later »
   laisse la demande `pending` (vérifié par l'API) ; nouvelle demande → « Approve »,
   modale fermée, carte finale « Accepted » ; double réponse API → `changed: false`
   (idempotence Core, CUI-1309).
3. `test_clear_empties_only_the_local_consultation` — « Vider » confirmé, panneau vidé,
   historique persistant intact (CUI-1304).
4. `test_expired_request_keeps_its_card_with_disabled_buttons` — après expiration, la
   carte reste visible en `expired`, boutons désactivés (CUI-208/1312/1313).
5. `test_disabled_plugin_shows_the_replacement_screen` — plugin désactivé en cours de
   route → écran « The plugin that sent this notification is disabled » +
   `data-target-status="disabled"` + bouton de retour.

### Tests Vitest (17)

Politique de toast (low/normal/critical, persistance), quota sans remplacement d'un toast
critique, « Vider » local seulement, résolution retirant la modale, réponse unique sur
double clic, perte de connexion sans effacement, texte pur (jamais de markup), compte à
rebours mono < 1 min, carte expirée conservée, résolution de cible (valide + 4 causes
invalides), lecture bornée de la référence, groupement par jour, mise en attente de la
modale, parade CUI-1314, badge à zéro + Connection Status, focus initial / `Escape`.

## Mapping des critères d'acceptation

| AC | Statut | Preuve |
|---|---|---|
| AC1 panneau + page, filtres, groupement, pagination, export | **PASS** | E2E 1/3/4 ; Vitest « Clear », groupement ; `next_cursor` → « Load more » ; export CSV assemblé depuis l'API admin |
| AC2 toasts TOAST-001..005, quota, erreur critique persistante | **PASS** | Vitest politique + quota ; E2E 2 (toast critique persistant + modale) |
| AC3 modale critique, « Decide later » → pending, jamais désactivée silencieusement | **PASS** | E2E 2 ; Vitest « defers » + parade CUI-1314 |
| AC4 badge = non lues, danger si critique en attente | **PASS** | E2E 1 ; Vitest badge à zéro ; style `--orbit-color-action-danger-bg` sur `pending_critical_requests > 0` |
| AC5 quatre écrans de remplacement implémentés et testés | **PASS** | Vitest : les 4 statuts ; E2E 5 : écran disabled réel. Removed/missing/forbidden sont couverts par tests unitaires (pas de scénario E2E réaliste sans manipuler le dépôt du plugin). |
| AC6 réglages Paramètres > Notifications (13 §6) | **PASS** | `NotificationsSettings.vue` : niveau, priorité min., durée, sources + compteur, son, modale + parade, groupement, temps relatif ; Vitest parade |
| AC7 checklist V-01..V-37, aucun MUST en échec | **PASS** | Voir section dédiée |
| AC8 documentation intacte, aucun commit | **PASS** | `git status` : `documentation/` absente des changements ; aucun commit (180 entrées préexistantes préservées) |

## Mapping des tests attendus (§8)

| Test §8 | Statut | Preuve |
|---|---|---|
| E2E cycle informatif | **PASS** | E2E 1 |
| E2E cycle demande critique (modale, defer, réponse, résolu, double clic) | **PASS** | E2E 2 + `changed: false` |
| Compte à rebours → `expired`, carte conservée, boutons désactivés | **PASS** | E2E 4 ; Vitest carte expirée |
| Cible invalide : 4 écrans | **PARTIAL** | Les 4 résolutions testées en Vitest ; l'écran désactivé testé en E2E réel. Les 3 autres causes ne sont pas scénarisées en E2E (voir limites) |
| « Vider » : confirmation, consultation vidée, historique intact | **PASS** | E2E 3 |
| Modale critique désactivée → parade affichée, demande joignable via le centre | **PASS** | Vitest parade ; le centre conserve toujours l'entrée (aucun réglage ne masque le centre) |
| Quota toasts → plus ancien non critique remplacé, jamais le critique | **PASS** | Vitest quota |
| Perte WebSocket → Connection Status, données figées jamais vidées | **PASS** | Vitest Bell : `Disconnected` affiché, entrées toujours présentes |
| A11y : focus trap (V-27), aria-live (V-29), clavier panneau, contrastes (V-26), reduced motion (V-30) | **PASS** | Vitest focus initial/Escape ; flèches du panneau ; tokens uniquement (scan V-01) ; aucune animation ajoutée (reduced motion respecté par le shell existant) |

## Checklist V-01..V-37 (panneau, page, modale, toasts)

| # | Résultat | Commentaire |
|---|---|---|
| V-01 | PASS | Scan de tokens vert après remplacement des couleurs en dur (tint accent, overlay, texte sur accent). |
| V-02 | PASS | Échelle typographique via tokens (`type.*`). |
| V-03 | PASS | Espacements via `space.*` / `layout.*` ; restent les largeurs de media queries et l'utilitaire `sr-only` (1 px), hors flux visuel. |
| V-04 | PASS | Rayons via `radius.*` (md/lg/xl/full). |
| V-05 | PASS | Uniquement des composants `ds/` existants ; aucune création catalogue. |
| V-06 | PASS | Un seul bouton primaire par carte ; actions secondaires/danger sinon. |
| V-07 | PASS | Panneau et modale niveaux 2+/4 : bordure + ombre (`shadow.lg`) ; items de liste sans ombre. |
| V-08 | PASS | Panneau (surface) > lignes de liste ; la Request Card est une ligne bordée, pas une carte dans une carte. |
| V-09 | PASS | Icônes du registre (`icons/registry.ts`) uniquement, aucune emoji. |
| V-10 | PASS | Un `h1` par page, `h2` par jour/section, `h3` par carte. |
| V-11 | PASS | Loading, empty, error, partial, disabled (réponse/expiré), read-only (historique), offline (Connection Status) ; success par toast. |
| V-12 | PASS | Boutons `loading`/désactivés immédiatement pendant la réponse ; bandeau d'erreur en cas d'échec. |
| V-13 | PASS | « Vider » confirmé avec l'objet et la conséquence ; les actions de demande sont définies par le plugin. |
| V-14 | PASS | Filtres conservés dans le store ; le contexte de scroll reste géré par le shell (04-03). |
| V-15 | PASS | `CoreApiError` typé, message + request id, jamais de stack ni de chemin. |
| V-16 | PASS | Aucune modale informative ; la modale critique exige une décision ou une mise en attente explicite. |
| V-17 | PASS | Raccourci `g n` ajouté ; flèches du panneau, `Escape`, focus trap. |
| V-18 | PASS | Partial affiché (EMPTY-007), données existantes jamais masquées. |
| V-19 | PASS | Aucun CSS global ajouté ; styles `scoped`. |
| V-20 | PASS | Largeurs de panneau via `layout.panel.*`, contrôles via `layout.control.*`. |
| V-21 | PASS | Panneau plein écran et actions empilées sous 1280 px ; rien ne casse à 1024 px (media queries compact). |
| V-22 | N/A | Aucun tableau de données. |
| V-23 | PASS | Aucune animation nouvelle ; les toasts réutilisent les patrons existants. |
| V-24 | PASS | `z.panel` / `z.modal` nommés uniquement. |
| V-25 | PASS | Aucune animation des listes temps réel (conforme au SHOULD par absence d'animation parasite). |
| V-26 | PASS | Triades sémantiques du DS ; non mesuré visuellement mais aucun contraste local inventé. |
| V-27 | PASS | Focus trap modale, focus initial annulation/« Decide later », `Escape` en cascade, focus restitué. |
| V-28 | PASS | Boutons avec `aria-label`, cloche nommée, contrôles étiquetés. |
| V-29 | PASS | `role`/`aria-live` des toasts, `role="status"` de la Connection Status, compte à rebours annoncé par `aria-label`. |
| V-30 | PASS | Aucune animation ajoutée ; le shell expose `data-reduced-motion` et les styles existants respectent `prefers-reduced-motion`. |
| V-31 | PASS | Labels visibles permanents (recherche, selects, toggles), pas d'erreur de champ ici. |
| V-32..V-37 | N/A | Surface native du Core, pas un plugin. |

## Risques / limites

1. **Export (CUI-1316/DATA-009)** : aucun endpoint d'export ou de streaming n'existe dans
   l'API admin. L'export CSV est assemblé côté UI à partir de `GET /notifications/requests`
   (une page bornée de 200 par état). Au-delà de 200 demandes d'un même état, l'export est
   incomplet. Un endpoint d'export Core-side streamé serait la solution complète
   (proposition, hors périmètre de consommation de 09-03).
2. **Résolution de cible** : il n'existe pas d'endpoint `resolve_target` pour les
   notifications informatives ; l'UI résout la référence bornée contre le registre de
   navigation du Core (snapshot `/api/core/navigation`) et l'état des plugins, et
   n'ouvre jamais une cible inconnue (CUI-1317). Pour les demandes, `GET .../requests/{id}`
   fournit la cible déjà résolue par le Core.
3. **Écrans de remplacement** : les quatre causes sont résolues et testées en Vitest ;
   seul « plugin désactivé » est joué en E2E réel. « Désinstallé », « page inexistante »
   et « permission insuffisante » exigeraient de manipuler le répertoire de plugin ou les
   grants dans l'environnement E2E.
4. **Icône de source** : l'icône du plugin est celle de sa vue enregistrée quand elle
   existe, sinon le glyphe de catégorie. Le modèle de notification ne transporte pas
   d'icône de plugin.
5. **Son** : implémenté comme bip Web Audio optionnel (désactivé par défaut) ; pas de
   fichier audio du design system à charger.
6. **UI-EVOL-04** : promotion de la Request Card au catalogue du design system à
   décider ; non appliquée ici.

## Décisions humaines requises

- Promouvoir (ou non) la **Request Card** dans le catalogue du design system
  (UI-EVOL-04) : le composant applicatif respecte déjà les tokens et les règles.
- Trancher l'**export volumineux** : endpoint Core streamé (DATA-009) ou export client
  borné accepté pour v1.
- Confirmer le comportement de `Escape` sur la modale critique (mise en attente
  explicite, jamais une réponse) et l'absence d'ouverture automatique de la modale au
  chargement de la page pour des demandes déjà en attente (elles restent joignables via
  le badge et le centre).

## Divergences documentaires

Aucune correction appliquée à `documentation/`. Les écarts constatés (export streamé,
endpoint de résolution de cible générique, icône de source) sont consignés ci-dessus
pour décision humaine.

## État du dépôt

`documentation/` intacte. Aucun commit, push, stash, checkout ou reset : les 180
entrées non commitées préexistantes sont préservées.
