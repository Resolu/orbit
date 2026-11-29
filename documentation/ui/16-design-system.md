# 16 — Design System : mise en œuvre pour le Core UI

Ce document ne **redéfinit** aucun composant : le catalogue du design system (`design-system/components/`) est la source de vérité (CUI-003). Il fixe : (1) la table de correspondance entre les besoins du Core UI et les composants existants ; (2) les composants partagés additionnels nécessaires ; (3) le contrat d'usage par les plugins.

## 1. Correspondance besoins Core UI → catalogue existant

| Besoin du Core UI | Composant(s) du catalogue | Règles principales |
|---|---|---|
| Actions, actions de ligne, actions dangereuses | Button, Icon Button, Dropdown/Split Button, Button Group, Segmented | BTN-001..014, UX-009 |
| Listes de plugins/outils/capacités/grants/erreurs | Table (densités 28/36/44) | TABLE-001..008, DATA-001..004 |
| Détails (outil, capacité, grant, notification, route) | Side Panel, Key Value List, Code Block (schémas repliés) | LAYOUT-011/013, KV-001..003, CODE-001..003 |
| Filtres, recherche, formulaires générés | Search Input, Select, Multi Select, Checkbox, Toggle, Slider, Date Picker, Form Layout | FORM-*, INPUT-*, SELECT-*, COMP-SEARCH-* |
| États de plugins, outils, connexions, incidents | Status Indicator (9 états), Agent/Task/Build Status, Connection Status | STATUS-*, COLOR-STATE-*, CONN-*, monitoring.md |
| Dashboard, métriques, fraîcheur | Metric Card, Activity Feed, Live Activity Indicator | METRIC-*, DASH-*, FEED-*, LIVE-* |
| Logs | Log Viewer (inset, mono, buffer plafonné) | LOG-001..005, DATA-005..007 |
| Flux temps réel (événements, incidents) | Event Stream / Activity Feed | STREAM-001..005 |
| Toasts, alertes, confirmations, succès | Toast, Alert, Confirmation Dialog (dont variante renforcée par saisie), Success State | TOAST-*, ALERT-*, CONFIRM-*, STATE-* |
| Navigation | Sidebar, Navigation secondaire, Breadcrumbs, Tabs, Menu/Context Menu | SIDEBAR-*, NAV-*, CRUMB-*, TAB-*, MENU-* |
| Recherche globale, raccourcis | Command Palette (niveau 4) | SEARCH-001..004, KEYB-001..004 |
| Chargements / vides / erreurs / offline | Skeleton Loader, Empty State, Error State | SKEL-*, COMP-EMPTY-*, EMPTY-*, ERR-* |
| Progression, badges, tooltips | Progress Bar/Ring, Badge, Tooltip, Timestamps | PROG-*, BADGE-*, TIP-*, TIME-*, TYPO-* |

- **CUI-1601 (MUST)** — Tout écran du Core UI est composé exclusivement de ces composants ; un besoin non couvert passe par le processus d'évolution du design system (README §8, PLUGIN-CONTRIB-001), jamais par une création locale.

## 2. Composants partagés additionnels (à documenter au format COMP-USE-003)

Trois compositions récurrentes du Core UI ne sont pas encore des composants du catalogue ; elles sont promues comme **Shared Components** (niveau 3 de l'architecture du design system, `plugins/integration.md` §2) — validées (UI-EVOL-04, commanditaire 2026-11-28), à documenter au format COMP-USE-003 avant implémentation :

| Composant proposé | Objectif | Base |
|---|---|---|
| **Ref Display** | Affichage standard d'une référence technique (`tool:core.http-request@1`, `gr_01H…`, route) : mono, troncature centrale, copie au hover, tooltip complet | TYPO-001/007, KV-002 |
| **Consumer Access List** | Tableau « consommateur × état d'autorisation × action » réutilisé par Outils (06 §3), Capacités (07 §3) et Permissions (08) | TABLE-*, CUI-104 |
| **Request Card** | Carte de demande d'action interactive (13 §4) : source, corps texte, Code Block, compte à rebours, actions | NOTIF-*, CONFIRM-*, STREAM-* |

- **CUI-1602 (VALIDATED — UI-EVOL-04)** — Ces trois compositions sont documentées (11 sections) et promues en catalogue avant l'implémentation des pages concernées, pour éviter trois implémentations divergentes.
- **CUI-1603 (MUST)** — Aucun composant « page » (Plugin Detail, Grant Editor…) n'est ajouté au catalogue : ce sont des vues, composées de composants.

## 3. Contrat d'usage par les plugins (résumé opérationnel)

Détaillé dans `design-system/plugins/` ; rappel des points que le Core UI fait appliquer :

| Règle | Effet concret dans l'UI |
|---|---|
| PLUGIN-API-001/002 | Un plugin rend ses vues via `orbit.ui` (tokens, components, notify, dialogs, navigation, status, theme) — lecture seule |
| PLUGIN-API-003 | Incompatibilité de version → plugin refusé au chargement, cause lisible (05 §4) |
| PLUGIN-NAV-001/002 | Navigation 100 % enregistrée ; seuil section secondaire = 3 vues |
| PLUGIN-ISO-001..006 | CSS scopé, pas de mutation hors racine, superpositions via l'API (z-index des couches LAYOUT-Z-001) |
| PLUGIN-API-006 + UX-005 | Toute confirmation de plugin passe par `dialogs.confirm` du Core — jamais de modale maison |
| ERR-006/007 | Erreur Boundary par plugin ; erreurs émises via les canaux du Core |

- **CUI-1604 (MUST)** — Le Core UI vérifie l'application de ces règles à la réception : enregistrements validés (15 §4), rendu confiné (CUI-1508). Les points vérifiables en revue de PR des plugins sont la checklist V-32 à V-37.

## 4. Thème, densité, i18n

- Thème : Dark Hybrid par défaut (TOKEN-004) ; thème clair non livré en v1 — aucun contrôle de thème en v1, contrôle reporté à Paramètres > Interface post-v1 (UI-DEC-V09).
- Densité : trois valeurs tokenisées (SPACE-006), préférence persistée par vue (LAYOUT-014), contrôle dans Paramètres > Interface (CUI-203).
- Langue de référence de l'interface : **anglais**, chaînes externalisées (I18N-001) ; la documentation reste en français. Les dates/heures suivent TIME-001..004.

## 5. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-1601 | Composants du catalogue exclusivement ; évolution via le processus du design system | MUST |
| CUI-1602 | Ref Display, Consumer Access List, Request Card : Shared Components à promouvoir | VALIDATED |
| CUI-1603 | Pas de composant « page » dans le catalogue | MUST |
| CUI-1604 | Le Core UI fait appliquer le contrat plugin à la réception | MUST |
