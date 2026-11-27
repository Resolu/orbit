# 04 — Dashboard (Vue générale)

Page d'accueil d'Orbit Core. Elle répond à une seule question : **« dans quel état est mon écosystème ? »** — et reste pertinente avec zéro plugin installé (CUI-001). Elle n'est jamais un tableau de bord métier (VIS-ID-001, ARCH-001).

## 1. Objectif et périmètre

- Donner une vue synthétique : plugins, outils, capacités, interfaces API/MCP, état du système, derniers événements, notifications récentes.
- Servir de point de départ : chaque carte métrique est cliquable et navigue vers la page de gestion correspondante (UX-001).

## 2. Wireframe

```text
┌ Header de vue ────────────────────────────────────────────────────────────────┐
│ Dashboard                      (filtres : période des événements)   [↻] [•]  │
├──────────────────────────────────────────────────────────────────────────────┤
│ ┌ Metric ─────┐ ┌ Metric ─────┐ ┌ Metric ─────┐ ┌ Metric ─────┐ ┌ Metric ──┐ │
│ │ Plugins     │ │ Outils      │ │ Capacités   │ │ API Gateway │ │ MCP      │ │
│ │ 3/5 active  │ │ 12          │ │ 18          │ │ ● ok        │ │ ● ok     │ │
│ │ 1 error     │ │             │ │             │ │ 4 routes    │ │ 2 srv    │ │
│ └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘ └──────────┘ │
│  (DASH-002 : ≤ 6 metric cards, cliquables → pages de gestion)                │
├───────────────────────────────────────────────┬──────────────────────────────┤
│ Contenu principal : Activity Feed             │ Side panel : État du système │
│ « Derniers événements »                       │ (320 px)                     │
│ ● plugin.github-connector active   (2 m ago)  │ Core      ● running          │
│ ● permission granted                          │ Plugins   ● 3 active         │
│   ci-monitor → pr-feed@2           (9 m ago)  │           ● 1 error          │
│ ○ health incident heavy-ml         (31 m ago) │ API       ● ok  (4 routes)   │
│   [Voir le plugin] [Voir les logs]            │ MCP       ● ok  (2 servers)  │
│                                               │ ─────────────────────────    │
│                                               │ Notifications récentes (3)   │
│                                               │ ● Demande d'accès en attente │
│                                               │   [Ouvrir]                   │
└───────────────────────────────────────────────┴──────────────────────────────┘
```

## 3. Contenu détaillé

### 3.1 Metric cards (DASH-002, DASH-003)

| Carte | Valeur | Sous-texte | Destination |
|---|---|---|---|
| Plugins | actifs / installés | N en erreur (dot `failed` + glyphe si > 0) | `/plugins` |
| Outils | total disponibles | N outils natifs · N de plugins | `/tools` |
| Capacités | total exposées | N par type (api / tool / mcp / generic) | `/capabilities` |
| API Gateway | état (ok / dégradé / erreur) | nombre de routes actives | `/api` |
| MCP Gateway | état | serveurs exposés · connexions externes | `/mcp` |
| (6e slot, conditionnel) | Permissions : demandes en attente | — | `/permissions` |

- **CUI-401 (MUST)** — Toute carte est un affichage pur avec lien de navigation (DASH-003) ; la donnée manquante est rendue « — » (METRIC-004), jamais masquée.

### 3.2 Activity Feed (contenu principal, FEED-*)

Flux des derniers événements du système (EventBus, arch. 03 §5) : transitions d'état de plugins, incidents de santé, changements de grants, installations. Item : source (icône + plugin/Core) + événement + horodatage relatif (TIME-002). Clic sur un item → page concernée (CUI-106). Filtre par type d'événement dans le header de vue.

### 3.3 Side panel « État du système »

Résumé des états + notifications récentes non lues (titre + horodatage + lien « Tout voir » → `/notifications`). Le panneau est secondaire : la page reste pleinement utilisable sans lui (LAYOUT-011).

## 4. Interactions

| Interaction | Effet |
|---|---|
| Clic sur une metric card | Navigation vers la page de gestion (UX-001) |
| Clic sur un événement du feed | Navigation vers la source (plugin, permission, incident) |
| Clic sur une notification du panneau | Navigation selon les règles de 13 §8 (validation de destination) |
| `↻` Refresh | Rafraîchissement manuel non bloquant (DASH-007) |
| Indicateur « Updated Xs ago » | Obligatoire (DASH-006) |

- **CUI-402 (MUST)** — Polling 30 s par défaut, configurable 5–300 s dans la vue (DASH-005) ; mise à jour ciblée sans re-render global (DASH-008).

## 5. États

| État | Rendu |
|---|---|
| Loading | Skeletons aux dimensions des cartes et du feed (EMPTY-002) |
| Empty (aucun plugin) | Les cartes affichent « 0 » ou « — » et restent cliquables ; le feed affiche un Empty State : « No plugins installed » + description + bouton primaire « Installer un plugin » → `/plugins` (EMPTY-003, CUI-001) |
| Error | Error State par zone : bandeau offline global (ERR-004) ou Error State du feed avec Retry ; les cartes déjà chargées restent affichées (UX-010) |
| Partial | Badge + tooltip sur les cartes dont la source n'a pas répondu (EMPTY-007) |
| Success | N/A (page de consultation) — succès signalé par les états des objets eux-mêmes |

## 6. Permissions

- **CUI-403 (PROPOSED)** — En v1 mono-utilisateur local (OQ-10), la page est accessible à l'utilisateur local. Si l'auth externe (OQ-05) introduit des profils restreints : lecture du dashboard = permission de lecture large ; chaque carte reste visible mais ses données respectent les permissions de l'utilisateur (une route ou capacité non visible dans sa liste n'apparaît pas dans les totaux).

## 7. Responsive

- Compact : les cartes passent sur 2–3 rangées (min 160 px, DASH-002), le side panel passe en overlay (LAYOUT-011), le feed reste la zone principale.
- Wide : les 6 cartes tiennent sur une rangée ; le contenu est borné par `layout.content.max` ou étendu (vue data-dense).

## 8. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-401 | Metric cards = affichages cliquables, « — » si manquant | MUST |
| CUI-402 | Polling 30 s, refresh manuel, update ciblé | MUST |
| CUI-403 | Accès dashboard : lecture large, données filtrées par permissions | PROPOSED |
