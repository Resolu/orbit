# 05 — Gestion des plugins

Page centrale du Core UI. Deux niveaux : **liste des plugins** (`/plugins`) et **détail d'un plugin** (`/plugins/{id}`). Sources de vérité : PluginRegistry (états, arch. 06), InstallationWatcher (présence, arch. 08), HealthMonitor (santé, arch. 16).

## 1. État visuel d'un plugin

Les états de l'architecture (06 §1) sont mappés sur les 9 états canoniques du design system (`color.state.*`, COLOR-STATE-001/003 — aucun état local) :

| État architecture | État UI (`color.state.*`) | Libellé | Glyphe |
|---|---|---|---|
| `Installed` | `idle` | Installed | Cercle vide |
| `InstalledInvalid` | `failed` | Invalid — cause | Croix |
| `Disabled` | `offline` | Disabled | Cercle barré |
| `Loading` (Initialize) | `pending` | Initializing | Horloge |
| `Starting` | `running` | Starting | Cercle pulsant |
| `Active` | `running` | Active | Cercle pulsant |
| `Paused` | `paused` | Paused | Icône pause |
| `Pausing` / `Resuming` | `pending` | Pausing… / Resuming… | Horloge |
| `Stopping` | `pending` | Stopping… | Horloge |
| `Unloading` | `unknown` | Unloading… | Point d'interrogation |
| `Failed` | `failed` | Failed — cause | Croix |
| `Degraded` | `running` + Alert warning inline | Degraded — cause | Cercle pulsant + triangle |
| `UninstalledData` | `offline` | Uninstalled — data kept | Cercle avec slash |

- **CUI-501 (PROPOSED — UI-DEC-P03)** — Mapping ci-dessus. Point ouvert : `Degraded` n'existe pas dans les 9 états canoniques ; le rendu `running` + alerte warning respecte COLOR-STATE-003 tout en restant lisible. L'état d'un objet dont la santé n'est pas encore connue est `unknown` (AGENT-002).
- **CUI-502 (MUST)** — Une transition en cours est toujours visible : badge d'état + progression persistante dans la zone (ASYNC-005) ; une seule transition à la fois par plugin (LC-001) → les actions concurrentes sont désactivées avec tooltip « Transition in progress ».

## 2. Wireframe — liste des plugins

```text
┌ Header de vue ───────────────────────────────────────────────────────────────┐
│ Plugins        [Search… ▾] [État ▾] [Fournisseur ▾]     [Install plugin ⤓]  │
├──────────────────────────────────────────────────────────────────────────────┤
│ Table (36 px, virtualisée > 200)                                             │
│ ☐ │ Plugin              │ État        │ Version │ Fournisseur │ Santé │ ⋯ │
│   │ github-connector    │ ● Active    │ 1.4.2   │ Orbit Team  │ ● ok  │ ⋯ │
│   │ heavy-ml            │ ● Paused    │ 2.0.0   │ third-party │ ● ok  │ ⋯ │
│   │ ci-monitor          │ ● Failed    │ 0.9.1   │ internal    │ ● err │ ⋯ │
│   │ legacy-report       │ ○ Disabled  │ 1.1.0   │ Orbit Team  │ —     │ ⋯ │
│   │ draft-import        │ ● Invalid   │ 0.3.0   │ —           │ —     │ ⋯ │
│                                                    « 5 plugins »  [50 ▾]     │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 2.1 Colonnes (TABLE-002 : primary/secondary)

- **Primary** : nom (+ id en mono en sous-ligne), État (Status Indicator + libellé), Version.
- **Secondary** : fournisseur/auteur, santé (Status Indicator + horodatage de dernière transition en tooltip), description tronquée, mode d'exécution (`in-process` / `subprocess`, badge).
- Tri par défaut : nom. Filtres : état, mode d'exécution, fournisseur (DATA-003 au-delà de 50 lignes). Recherche : nom, id, description (COMP-SEARCH-001, debounce 300 ms).

### 2.2 Actions

| Action | Où | Confirmation | Comportement |
|---|---|---|---|
| Installer un plugin | Bouton primaire du header (BTN-001) | Dialogue d'installation (§2.3) | Opération longue (dépendances) → ASYNC-005 |
| Activer / Désactiver / Arrêter / Reprendre | Menu de ligne + détail | Non (réversible), feedback toast + badge | Transition visible, ASYNC-002 : navigation libre |
| Désinstaller | Menu de ligne (fin de liste, après divider, MENU-003) | Confirmation simple : « Uninstall github-connector? Data is kept. » | Données conservées, message explicite (LC-008) |
| Purger les données | Détail du plugin, zone « Données » | **Confirmation renforcée** : saisie de l'id (CONFIRM-002) | Irréversible (UX-005) |
| Voir les logs / diagnostics | Menu de ligne + détail | — | Navigation vers onglet logs du détail |

- **CUI-503 (MUST)** — Les actions indisponibles pour l'état courant (ex. « Désactiver » sur un plugin `Installed`) sont désactivées avec tooltip explicatif, jamais masquées : l'utilisateur comprend le modèle d'états.
- **CUI-504 (MUST)** — La désinstallation/re-désactivation retire immédiatement les pages du plugin de la navigation (UI-DEC-V05, 15 §5) ; le changement est reflété dans la sidebar sans rechargement.

### 2.3 Dialogue d'installation

Modale de niveau 4 (CONFIRM-003), parcours en un écran quand le manifeste est déjà validé, en deux écrans pendant la préparation :

```text
┌ Install plugin ────────────────────────────────────────────┐
│ github-connector 1.4.2 — Synchronise les pull requests…    │
│ ── Permissions recommandées (suggestions, non contraignantes : DEC-V11) ──
│  ☑ tool:core.http-request        Requêtes HTTP sortantes   │
│  ☑ tool:core.file-read           Lecture de fichiers       │
│  ☐ mcp:consume:external          Serveurs MCP externes     │
│ ── Outils recommandés ─────────────────────────────────────  │
│  ☐ tool:core.http-request        (activation à l'usage)    │
│ ── Dépendances (env partagé) ─────────────────────────────── │
│  pydantic >=2.5 · rich (optionnel)   [rapport de conflit ici si RT-005] │
│                            [Annuler]  [Install]              │
└─────────────────────────────────────────────────────────────┘
```

- **CUI-505 (MUST)** — Le rapport de sécurité d'installation (SEC-005) est affiché **avant** acceptation : paquets pip, permissions recommandées, outils `dangerous`. Un conflit de dépendance bloque avec rapport explicite (RT-005), jamais une installation partielle.
- **CUI-506 (MUST)** — Cocher les permissions recommandées ne pré-autorise rien par magie : chaque case cochée crée une grant explicite au moment de l'installation, nommée et révocable (PERM-002). Le bloc est présenté comme « suggestions », jamais comme un contrat (DEC-V11).

### 2.4 Installation par drag-and-drop

Une archive `.orbitpkg` ou un dossier déposé dans la zone de contenu déclenche la même pipeline (arch. 08, OQ-03). **UX-011** : le drag-and-drop est un raccourci ; le bouton « Install plugin » est le chemin principal. Détection anti-rebond (INSTALL-002) : pendant l'analyse, état « Scanning… » explicite.

## 3. Wireframe — détail d'un plugin

```text
┌ Breadcrumb : Plugins / github-connector ─────────────────────────────────────┐
│ github-connector   ● Active   v1.4.2   [Activate ▾ actions]                  │
│ « Synchronise les pull requests et issues GitHub dans Orbit. »               │
│ [Overview] [Outils] [Capacités] [API] [Permissions] [Configuration] [Logs]   │
├──────────────────────────────────────────────────────────────────────────────┤
│ ONGLET OVERVIEW                                                              │
│ ┌ Colonne principale ─────────────────────┐ ┌ Side : À propos ────────────┐  │
│ │ Santé    ● ok  (heartbeat 2s ago)       │ │ Auteur, licence, homepage   │ │
│ │ Incidents récents (feed, 5 derniers)    │ │ Mode : in-process           │ │
│ │ [Voir monitoring]                       │ │ Orbit >= 1.0.0 < 2.0.0      │ │
│ │ ── Expositions ──────────────────────   │ │ SDK >= 1.2.0                │ │
│ │ Routes API (4)   → onglet API           │ │ Installé le 12 Jan, 14:02   │ │
│ │ Outils (2)       → onglet Outils        │ │ ── Données ─────────────    │ │
│ │ Capacités (3)    → onglet Capacités     │ │ storage.db 12 MB [Backup]   │ │
│ │ MCP (1 serveur)  → page MCP             │ │ config.toml      [Edit]     │ │
│ │ Vues UI (2)      → liens directs        │ │ secrets (4)      [Manage]   │ │
│ │                                         │ │ [Purge data…]  (danger)     │ │
│ └─────────────────────────────────────────┘ └─────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **CUI-507 (MUST)** — Le détail répond à « que expose ce plugin à Orbit ? » en un écran d'overview : outils, capacités, interfaces API/MCP, vues UI, permissions possédées (grants actives en résumé) — avec liens vers les onglets/pages correspondants (CUI-106).
- **CUI-508 (MUST)** — Aucun onglet ne suppose une fonctionnalité présente chez tous les plugins : les onglets sans contenu affichent leur empty state (« This plugin exposes no tools »), et les onglets sans objet pour ce plugin sont masqués (ex. API si aucune capacité `kind: api`).
- **CUI-509 (MUST)** — Zone « Données » (DEC-V17) : tailles affichées avant purge (UX-005), sauvegarde déclenchable, purge = double confirmation. Les données survivent à la désinstallation : le message de désinstallation le rappelle.
- **CUI-510 (MUST)** — État `InstalledInvalid` : la cause lisible est affichée en tête (Alert error, ERR-002) avec le détail technique en Code Block replié (ERR-003) : « requires Orbit >= 1.4 (currently 1.2) » (arch. 18 §4). Actions : « Corriger et réessayer » (re-validation) / « Désinstaller ».
- **CUI-511 (MUST)** — État `Failed` : cause du dernier échec + historique des incidents (HealthMonitor, arch. 16 §8) + actions « Retry activation », « Stop », « Disable ». La désactivation automatique (MON-003) est présentée comme décision visible et réversible : bandeau « Auto-disabled after 5 consecutive failures — [Re-activate] [Adjust policy] ».

### 3.1 Onglet Permissions (détail plugin)

Liste des grants du plugin (consommateur) : capacité, état (active/suspended/revoked), accordée le, par qui + accès à l'historique d'audit. Actions : demander/accorder (→ 08), révoquer (confirmation simple). Les demandes en attente de ce plugin apparaissent en tête.

### 3.2 Onglet Configuration (détail plugin)

Formulaire **généré du schéma déclaré** (`config.schema`, arch. 15 §2) : labels au-dessus (FORM-001), validation inline (FORM-003), secrets rendus en champs masqués avec révocation/réécriture (jamais affichés en clair — SEC-004, OQ-07). Protection du travail non sauvegardé (FORM-005, UX-012). Changement à chaud : sauvegarde → revalidation → si invalide, ancienne config conservée + notification d'erreur (CFG-002).

## 4. États de la liste et du détail

| État | Liste | Détail |
|---|---|---|
| Loading | Skeletons de lignes (EMPTY-002) | Skeletons par onglet |
| Empty (aucun plugin) | Empty State : « No plugins installed » + description + bouton « Install plugin » + lien vers la doc | N/A |
| Error | Error State avec Retry (ERR-002) | Error State par onglet ; overview partiellement chargée → badge + tooltip (EMPTY-007) |
| Transition d'un plugin | Ligne : badge d'état + progression | Header : progression + actions désactivées (CUI-502) |
| Plugin supprimé sous les yeux | Ligne retirée + toast « github-connector was uninstalled » | Bandeau « This plugin is no longer installed » + actions retour liste / voir données restantes (CUI-208) |

## 5. Permissions de la page

- **CUI-512 (PROPOSED)** — Administration des plugins (installer/désactiver/désinstaller/purger) = actions réservées à l'utilisateur local en v1 (OQ-10) ; avec l'auth OQ-05, elles deviennent des permissions vérifiées par le Core (`/api/core/*`). La consultation reste lecture large.

## 6. Responsive

- Compact : colonnes secondary masquées (LAYOUT-BP-002), actions de ligne dans le menu `⋯`, détail en onglets (nav secondaire → tabs, NAV-001), dialogue d'installation 360 px.
- Wide : le détail ouvre le side panel « À propos » par défaut.

## 7. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-501 | Mapping états plugin → 9 états canoniques | PROPOSED |
| CUI-502 | Transition unique visible, actions concurrentes désactivées | MUST |
| CUI-503 | Actions indisponibles désactivées + tooltip, jamais masquées | MUST |
| CUI-504 | Désactivation retire les pages de la navigation en direct | MUST |
| CUI-505 | Rapport d'installation avant acceptation ; conflit = blocage explicite | MUST |
| CUI-506 | Permissions recommandées = suggestions ; grants créées explicitement | MUST |
| CUI-507 | Overview = ce que le plugin expose, en un écran | MUST |
| CUI-508 | Onglets adaptatifs au profil réel du plugin | MUST |
| CUI-509 | Données : tailles, sauvegarde, purge double-confirmée | MUST |
| CUI-510 | Invalide : cause lisible + détail technique replié | MUST |
| CUI-511 | Failed : cause + historique + actions de récupération ; auto-disable visible et réversible | MUST |
| CUI-512 | Administration plugins = permission Core côté serveur | PROPOSED |
