# PROMPT 04-02 — Bibliothèque de composants du design system

| | |
|---|---|
| **Identifiant** | 04-02 |
| **Phase** | 04 — Core UI |
| **Ordre** | 22 / 51 |
| **Prérequis** | 04-01 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) dont l'UI est un Developer Control Center. Le design system (`documentation/design-system/`) est la source de vérité visuelle : le catalogue de `components/` est le **seul** ensemble de blocs d'interface autorisés (COMP-USE-001, CUI-1601 — un besoin non couvert passe par le processus d'évolution, jamais par une création locale). Les composants consomment exclusivement les tokens sémantiques (TOKEN-001), sont opérationnels au clavier avec un nom accessible (COMP-USE-006) et implémentent les 8 états d'interface (UX-006) selon la matrice états × composants de `components/README.md`. Ce prompt implémente le catalogue nécessaire aux pages du Core UI ; les pages elles-mêmes arrivent en 04-05 à 04-07.

## 2. Objectif

Implémenter dans `ui/` la bibliothèque de composants du design system couvrant les besoins des pages du Core UI : buttons, formulaires, feedback, tables/listes, cards/metric, status, badges, tooltips, skeletons, états, side panel, code block et log viewer — chacun conforme à ses règles `PREFIX-*`, documenté, testé (storybook ou équivalent + tests d'interaction clavier/a11y).

## 3. Prérequis à vérifier

- **04-01 VALIDATED** : UI Host scaffoldé, tokens `--orbit-*` générés depuis `tokens.json`, cadre LAYOUT-010, base a11y.
- `documentation/design-system/tokens/tokens.json` intact (source de vérité lue, jamais modifiée).
- Si la liste de composants ci-dessous révèle un besoin hors catalogue : ne pas créer le composant — déclencher le processus d'évolution (README §8, CUI-1601) et le signaler dans le compte rendu.

## 4. Documents à consulter

1. `documentation/design-system/components/README.md` — règles transverses COMP-USE-001..007 et **matrice états × composants** (§3) : un état « M » manquant est bloquant.
2. `documentation/design-system/components/buttons.md`, `forms.md`, `cards.md`, `tables.md`, `feedback.md`, `data-display.md`, `monitoring.md`, `navigation.md` (navigation livrée en 04-03, mais Sidebar/Tabs/Breadcrumbs/Menu décrits ici pour référence).
3. `documentation/design-system/patterns/empty-states.md`, `error-handling.md`, `asynchronous-operations.md`, `data-density.md` (comportements que les composants encapsulent), `time-and-i18n.md` (TIME-*).
4. Fondations associées : `foundations/colors.md`, `typography.md`, `spacing.md`, `surfaces.md`, `borders.md`, `shadows.md`, `icons.md`, `animations.md`.
5. `documentation/design-system/tokens/README.md` (tokens sémantiques, 9 états canoniques §2.10, contrastes §2.11) et `tokens/tokens.json`.
6. `documentation/design-system/validation/checklist.md` (V-01..V-37) et `documentation/ui/16-design-system.md` (correspondance besoins Core UI → catalogue ; CUI-1601..1604).

## 5. Tâches à réaliser

1. **Boutons et actions** (buttons.md) : Button (Primary/Secondary/Tertiary/Ghost/Danger), Icon Button, Split Button, Dropdown Button, Button Group, Segmented — BTN-001..014 (un seul Primary par vue, Danger réservé + confirmation, loading spinner + libellé conservé, clavier Enter/Space, Icon Button carré avec aria-label + tooltip).
2. **Formulaires** (forms.md) : Form Layout, Text Input, Textarea, Select, Multi Select, Checkbox, Radio, Toggle, Slider, Date Picker, Search Input — FORM-001..006, INPUT-001..004, SELECT-001..005, CHECK-001..003, TOGGLE-001/002, SLIDER-001/002, DATE-001/002, COMP-SEARCH-001/002 (labels au-dessus, erreur bordure + message lié + focus, recherche au-delà de 10 options).
3. **Feedback** (feedback.md) : Toast, Alert, Confirmation Dialog (variante renforcée par saisie), Error State, Loading State, Success State — TOAST-001..005 (bas-droit, quota 3, durée 5 s, erreur critique persistante, aria-live/role=alert), ALERT-001..004, CONFIRM-001..004 (focus initial sur Annulation, Escape = annuler), STATE-001..004.
4. **Tables et listes** (tables.md) : Table (densités 28/36/44 via `layout.row.*`, colonnes primary/secondary, header sticky, tri, sélection, virtualisation > 200 lignes), Data List, Key Value List — TABLE-001..008, DLIST-001..003, KV-001..003 (copie au hover + confirmation).
5. **Cards et métriques** (cards.md) : Card, Panel, Metric Card — CARD-001..008 (pas de carte dans une carte, carte en échec bordure d'état), METRIC-001..004 (mono tabular-nums, delta avec glyphe, « — » si donnée manquante).
6. **Affichage de données** (data-display.md) : Badge, **Status Indicator 9 états** (idle, pending, running, paused, completed, failed, cancelled, offline, unknown — STATUS-001..004, COLOR-STATE-001/002 : glyphe + nom accessible, jamais la couleur seule), Tooltip, Avatar, Progress Bar/Ring, Skeleton Loader, Empty State, Timeline, Activity Feed, Log Viewer (LOG-001..005 : inset, mono, auto-scroll suspendu à la lecture, recherche/filtre/copie, virtualisation + rétention bornées), Code Block (CODE-001..003).
7. **Supervision** (monitoring.md) : Connection Status (CONN-001..003 : données stale à la déconnexion, pas d'effacement), Live Activity Indicator (LIVE-001/002), Event Stream (STREAM-001..005 : throttle 100 ms, pause sans perte) — Agent/Task/Build Status et Execution Timeline livrés avec la page Monitoring (10-02) si le périmètre l'exige : le préciser dans le compte rendu.
8. **Side Panel** (layouts.md) : composant de panneau LAYOUT-011 (un par côté, bascule overlay si trop étroit) et LAYOUT-013 (redimensionnable, min 280 px, poignée 4 px, double-clic reset, largeur persistée).
9. **Exigences transverses pour chaque composant** : tokens sémantiques uniquement (TOKEN-001, COMP-USE-005) ; clavier complet + nom accessible + Escape en cascade (COMP-USE-006, KEYB-004) ; les 8 états selon la matrice (UX-006, COMP-USE-004) ; animations selon patrons nommés ≤ 320 ms (ANIM-001/004/005) ; chaînes externalisées (I18N-001) ; aucune création hors catalogue (CUI-1601) ; pas de composant « page » dans la bibliothèque (CUI-1603).
10. **Documentation et vitrine** : storybook ou équivalent, avec un cas de démonstration par composant couvrant ses variantes et états — la vitrine sert de référence de revue pour la checklist V-*.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** — y compris les fichiers du catalogue : les composants sont implémentés dans `ui/`, la documentation du design system reste la spécification.
- Aucune dépendance de composants tiers (librairie UI) : le catalogue est implémenté sur le framework de 04-01 ; les icônes viennent de Lucide (ICON-001).
- Toute modification imprévue du socle de 04-01 (ex. token manquant) : ajouter le token dans `tokens.json` **uniquement via une proposition validée** (TOKEN-002 — token d'abord) ; sinon expliquer, identifier les conséquences, proposer la correction et demander validation.
- Pas de commit ni de push git automatiques.
- Règles : COMP-USE-001..007, TOKEN-001..006, COLOR-STATE-001..003, UX-006, KEYB-001..004, A11Y-001..019, ANIM-001..005, I18N-001, CUI-1601/1603, et les registres PREFIX-* de chaque fichier de composant implémenté.
- Toute valeur absente du système est signalée en « Tokens candidats » (COMP-USE-005) et soumise, jamais contournée par une valeur brute.

## 7. Fichiers et composants concernés

- Créés : bibliothèque de composants dans `ui/` (répertoire de composants organisé par domaine), stories/démos par composant, tests de composants.
- Modifiés : éventuellement le module de tokens de 04-01 pour l'exposition de tokens sémantiques supplémentaires — uniquement via proposition validée (TOKEN-002).

## 8. Tests attendus

- **Vitrine** : chaque composant a une story démontrant variantes + 8 états ; la matrice COMP-USE-004 est vérifiée composant par composant.
- **Interaction clavier** : Tab/Shift+Tab, flèches dans menus/selects, Home/End, Space (checkbox/toggle), Enter, Escape en cascade (tooltip → menu → dropdown → side panel → modale → palette, un seul niveau à la fois — KEYB-004) ; cas d'échec : focus piégé dans une modale fermée.
- **A11y** : noms accessibles sur tous les contrôles (scan), Icon Buttons avec aria-label + tooltip (BTN-008, ICON-005), aria-live sur toasts et changements asynchrones, contrastes des états (A11Y-001/002), reduced-motion.
- **Comportements** : Toast (quota 3, durée 5 s, erreur critique persistante — cas d'échec), Confirmation Dialog (focus initial Annulation, Escape = annuler, variante renforcée par saisie), Table (tri, sélection, virtualisation activée > 200 lignes — test de performance), Log Viewer (auto-scroll suspendu à la lecture, buffer plafonné, recherche/filtre), KV (copie au hover + confirmation), Tooltip (délai 300 ms, jamais seul porteur du sens — TIP-004).
- **Échecs à couvrir** : donnée manquante en Metric Card (« — », METRIC-004) ; état `unknown` sur le Status Indicator ; données partielles (EMPTY-007 : affiché + badge, jamais masqué).

## 9. Critères d'acceptation

1. Chaque composant listé en §5 existe, est conforme à son fichier de spécification et à la matrice d'états.
2. Aucune valeur brute (couleur, taille, durée) hors tokens sémantiques dans la bibliothèque (V-01..V-04 vérifiables par scan).
3. Tout composant interactif est opérable au clavier avec nom accessible (COMP-USE-006) — tests automatisés verts.
4. La vitrine (storybook ou équivalent) présente chaque composant avec variantes et états.
5. Le Status Indicator couvre les 9 états canoniques avec glyphe + libellé, sans état local (COLOR-STATE-003).
6. Aucun composant hors catalogue n'a été créé (CUI-1601) ; les besoins non couverts sont listés comme propositions d'évolution.
7. Aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, liste des composants livrés et de ceux différés (avec motif), fichiers créés, tests et résultats, critères validés avec preuve (stories + résultats a11y), résultat de la checklist V-* applicable aux composants, risques, propositions d'évolution du catalogue le cas échéant.

- **VALIDATED** : catalogue couvrant les besoins des pages du Core UI, conformité matrice d'états, tests clavier/a11y verts.
- **PARTIAL** : composants différés listés avec motif (ex. monitoring complet réservé à 10-02).
- **BLOCKED** : 04-01 non validé, ou tokens contradictoires non arbitrés.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement — le design system est une spécification, pas du code à porter).
- Les décisions VALIDATED, la liste canonique des raccourcis (KEYB-001), les 9 états canoniques (COLOR-STATE-003).
- Les pages du Core UI (04-05 et suivantes) et le backend Python.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas implémenter « au feeling » : chaque composant a un fichier de spécification à 11 sections ; un écart entre implémentation et spécification est un défaut même si le résultat paraît bon.
- La matrice d'états (COMP-USE-004) est la source la plus fréquente de rejet : vérifier ligne par ligne pour chaque composant livré.
- Le Log Viewer et l'Event Stream sont les composants les plus coûteux (virtualisation, throttle, pause) : ne pas les simplifier au point de violer LOG-005/STREAM-002/STREAM-004, mais ne pas sur-dimensionner au-delà des besoins documentés.
- Les Shared Components (Ref Display, Consumer Access List, Request Card — CUI-1602, UI-EVOL-04 VALIDATED, `components/shared.md`) sont au catalogue : ne pas les implémenter dans cette phase — les pages concernées arrivent en phases 05+.
- Le catalogue de navigation (Sidebar, Tabs, Breadcrumbs, Menu) est spécifié dans `components/navigation.md` : sa réalisation appartient à 04-03 — éviter de doubler le travail.
