# 03 — Navigation

Ce document définit la navigation primaire (sidebar), la recherche globale (command palette), le routage interne et les règles d'apparition/disparition des entrées. Composants imposés : Sidebar, Navigation secondaire, Tabs, Breadcrumbs (`design-system/components/navigation.md`).

## 1. Structure de la navigation primaire

```text
ORBIT (header de sidebar : logo + version du Core)
├── Vue générale
│   └── Dashboard
├── Écosystème
│   ├── Plugins
│   ├── Outils
│   └── Capacités
├── Accès & Interopérabilité
│   ├── Permissions
│   ├── API
│   └── MCP
├── Système
│   ├── Monitoring
│   └── Logs
├── PLUGINS                     ← section dynamique (15), absente si aucun plugin à vues
│   ├── GitHub                  ← une sous-section par plugin à ≥ 3 vues (PLUGIN-NAV-002)
│   │   ├── Repositories
│   │   └── Pull Requests
│   └── AI Agents
│       └── Agents
└── Paramètres                  ← bas de sidebar
```

- **CUI-301 (VALIDATED — UI-DEC-P01)** — La structure ci-dessus est la navigation de référence : 5 sections Core fixes, toujours présentes même sans plugin (CUI-001), puis les sections de plugins, puis Paramètres.
- **CUI-302 (MUST)** — L'ordre des sections Core est fixe et ne dépend jamais des plugins installés. Les sections de plugins sont triées alphabétiquement par nom affiché du plugin.
- **CUI-303 (MUST)** — Chaque section Core est un groupe collapsible (SIDEBAR-003) ; l'état replié est mémorisé par utilisateur (LAYOUT-014).
- **CUI-304 (MUST)** — Les badges de compteur de la sidebar : « Permissions » affiche le nombre de demandes d'accès en attente ; les entrées de plugin affichent le nombre de demandes d'action en attente émises par ce plugin (SIDEBAR-004). Aucun autre compteur (pas de bruit visuel).
- **CUI-305 (MUST)** — Les entrées de plugins sont regroupées sous l'en-tête de section « PLUGINS » (`type.label`, `color.text.muted`) : c'est la distinction visuelle Core / plugin. Aucun autre traitement ne les sépare : même composant Sidebar, même style d'item (VIS-ID-004 — un plugin ne doit pas ressembler à un corps étranger).

### 1.1 Cas « un plugin à 1–2 vues »

PLUGIN-NAV-002 : moins de 3 vues → les vues du plugin apparaissent comme items directs sous « PLUGINS » (libellé de la vue, icône déclarée), sans sous-section. Le détail du mécanisme est dans [15-plugin-ui-integration.md](15-plugin-ui-integration.md) §3.

## 2. Navigation secondaire et onglets

- Pages à sous-vues : Plugins (détail), Permissions, API, MCP, Monitoring, Paramètres. Conforme LAYOUT-012 (nav secondaire 200 px, MAY) et NAV-001 (conversion en tabs en compact).
- **CUI-306 (MUST)** — Une vue native à sous-vues utilise la Navigation secondaire si ≥ 3 sous-vues, sinon des Tabs sous le header de vue (TAB-001..004). L'onglet actif est restauré au retour (UX-004).

## 3. Recherche globale (command palette)

Point d'entrée unique : `Cmd/Ctrl+K`, bouton du header, item « Search » des menus (SEARCH-001). Rendu et interactions intégralement définis par SEARCH-001 à SEARCH-004 (niveau 4, 640 px, fuzzy, clavier complet, navigation directe avec mise en évidence de la cible).

### 3.1 Index de recherche du Core UI

- **CUI-307 (VALIDATED — UI-DEC-P08, révisée par UI-DEC-V11)** — Les éléments recherchables se répartissent dans les **cinq groupes de SEARCH-002** (extension « Écosystème » validée en v1) :

| Groupe SEARCH-002 | Éléments Core UI indexés |
|---|---|
| Vues (navigation) | Pages natives (Dashboard, Plugins, Outils, …) + **pages des plugins enregistrées** (via `orbit.ui.navigation`) |
| Actions | Commandes globales : « Install plugin », « Activate/deactivate plugin », « Grant permission », « Mark all notifications read », « Export logs » |
| Objets | Plugins installés (état en sous-ligne) et autres objets techniques natifs |
| Écosystème | Outils du catalogue, Capacités, **notifications non lues** + objets métier des plugins (CUI-310) |
| Paramètres | Catégories et réglages de Paramètres (14) |

- **CUI-308 (MUST)** — L'index de recherche est reconstruit à chaque changement de l'écosystème : activation/désactivation d'un plugin → ses pages entrent/sortent de l'index « Vues » (UI-DEC-V05) ; révocation d'une permission → l'objet reste trouvé mais l'action associée est désactivée.
- **CUI-309 (MUST)** — La recherche **ne contourne jamais les permissions** : un item est indexé seulement si l'utilisateur peut afficher sa cible ; une action est proposée seulement si l'utilisateur a le droit de l'exécuter. Les vérifications sont refaites par le Core au moment de la navigation/de l'exécution (17 §2) — l'index est un filtre d'affichage, pas une frontière.
- **CUI-310 (VALIDATED — UI-EVOL-02)** — Extensibilité : un plugin peut enregistrer ses propres éléments recherchables (pages déjà couvertes par la navigation ; objets métier optionnels) via une extension du contrat `orbit.ui` (`ui.search.register({ id, label, icon, target, keywords })`) — validée (19), documentée dans `design-system/plugins/component-api.md` §2.
- **CUI-311 (MUST)** — Aucun résultat : état empty standard sans bouton d'action (SEARCH-002). Résultat de plugin désactivé : affiché en état disabled avec tooltip « Plugin disabled — activate it to open this page » et action « Activer le plugin » si autorisé.

## 4. Routage interne

- **CUI-312 (VALIDATED — UI-DEC-P02)** — Convention de routes (l'espace de noms des plugins est celui du manifeste, arch. 05 §2) :

| Route native | Page |
|---|---|
| `/dashboard` | Vue générale (04) |
| `/plugins` , `/plugins/{id}` | Gestion des plugins (05) |
| `/tools`, `/tools/{provider}/{name}` | Outils (06) |
| `/capabilities`, `/capabilities/{ref}` | Capacités (07) |
| `/permissions`, `/permissions/{grant_id}` | Permissions (08) |
| `/api`, `/api/{plugin_id}/{api_name}/v{major}` | API Gateway (09) |
| `/mcp` | MCP Gateway (10) |
| `/monitoring` | Supervision (11) |
| `/logs` | Logs (12) |
| `/notifications` | Historique des notifications (13) |
| `/settings`, `/settings/{category}` | Paramètres (14) |
| `/plugins/{plugin_id}/{...view}` | **Pages des plugins** (namespace réservé, 15) |

- **CUI-313 (MUST)** — Les racines natives ci-dessus sont **réservées** : un plugin ne peut pas déclarer une vue sur une racine native ; le validation d'installation rejette la vue (15 §4). Inversement, une collision entre deux plugins est impossible par construction (préfixe plugin-id, arch. 10 §5).
- **CUI-314 (MUST)** — Le deep-linking est supporté : toute page est atteignable par URL directe (restore au lancement, LAYOUT-014), et le contexte (filtres, onglet) suit la persistance de LAYOUT-014.
- **CUI-315 (MUST)** — Route inconnue → page « Not found » native (état empty standard, lien vers Dashboard) ; jamais un écran vide.

## 5. Fil d'Ariane

Breadcrumbs conformes à CRUMB-001..003 sur les vues imbriquées :

```text
Plugins / github-connector / Permissions
```

- **CUI-316 (MUST)** — Pour les pages de plugins, le fil d'Ariane inclut le nom du plugin comme niveau intermédiaire (lien vers le détail du plugin, navigation native). Le niveau courant est non cliquable (CRUMB-001).

## 6. Entrées de navigation et permissions

- **CUI-317 (MUST)** — Une entrée de navigation dont l'accès nécessite une permission non satisfaite est **masquée** de la sidebar et de la recherche (UI-DEC-P04) ; la page directe par URL renvoie l'écran « Not authorized » (17 §2). Le Core revalide à chaque navigation, l'affichage n'est qu'un reflet.
- **CUI-318 (VALIDATED)** — Le champ de permission d'une vue plugin est déclaré dans le manifeste (`ui.navigation[].permission`, extension optionnelle rétrocompatible du format v1 — UI-EVOL-03, VALIDATED) ; en l'absence du champ, la vue est visible dès que le plugin est actif.

## 7. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-301 | Structure de navigation de référence | VALIDATED |
| CUI-302 | Ordre des sections Core fixe, plugins triés alphabétiquement | MUST |
| CUI-303 | Sections Core collapsibles, état mémorisé | MUST |
| CUI-304 | Badges : demandes en attente seulement | MUST |
| CUI-305 | Distinction Core/plugins par l'en-tête de section « PLUGINS » | MUST |
| CUI-306 | Nav secondaire si ≥ 3 sous-vues, sinon Tabs | MUST |
| CUI-307 | Index de recherche dans les cinq groupes SEARCH-002 | VALIDATED |
| CUI-308 | Index reconstruit à chaque changement d'écosystème | MUST |
| CUI-309 | La recherche respecte les permissions, revérifiées côté Core | MUST |
| CUI-310 | Enregistrement d'éléments de recherche par plugin | VALIDATED |
| CUI-311 | Résultat indisponible : disabled + action de remplacement | MUST |
| CUI-312 | Convention de routes natives + namespace plugins | VALIDATED |
| CUI-313 | Racines natives réservées ; collision plugin rejetée | MUST |
| CUI-314 | Deep-linking et restauration de contexte | MUST |
| CUI-315 | Route inconnue : page « Not found » native | MUST |
| CUI-316 | Fil d'Ariane incluant le plugin pour les pages de plugins | MUST |
| CUI-317 | Entrée non autorisée masquée ; URL directe → « Not authorized » | MUST |
| CUI-318 | Permission d'affichage déclarée au manifeste | VALIDATED |
