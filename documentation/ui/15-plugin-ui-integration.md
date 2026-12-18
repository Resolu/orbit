# 15 — Intégration des pages des plugins

Le mécanisme qui permet à un plugin d'ajouter ses pages à l'interface **sans aucune modification du Core UI** (ARCH-005). Contrats sources : manifeste `ui` (arch. 05 §2), `ctx.ui` / UiBridge (arch. 07 §3.10), design system `plugins/*` (PLUGIN-NAV-*, PLUGIN-API-*, PLUGIN-ISO-*). Le rendu des vues suit le mécanisme **DEC-T10** (descriptif déclaratif JSON rendu par le Host) ; sa spécification détaillée est un livrable dédié (`view-descriptor-spec.md`, prompt 03-06) — ce document couvre l'enregistrement et le retrait des vues, pas le format de rendu.

## 1. Vue d'ensemble

```mermaid
sequenceDiagram
    participant P as Plugin (Initialize)
    participant S as SDK / UiBridge
    participant UB as UiBridge (Core)
    participant N as UI Host (navigation + registre de vues)

    P->>S: ui.register_view({ id, label, icon, route, section?, permission? })
    S->>UB: register_view (identité vérifiée, plugin_id attaché)
    UB->>UB: valide : plugin actif, route dans son namespace, icône déclarée (V-37)
    UB->>N: page ajoutée au registre (sidebar/search) si permission OK
    N-->>P: view_id confirmé (utilisé pour notifications, navigation)
    Note over N: retrait automatique au Stop/Désactivation (LC-006)
```

- **CUI-1501 (MUST)** — L'enregistrement n'est valide que pendant l'Initialize du plugin (rapprochement manifeste/inscriptions, MANIFEST-001) ; toute inscription tardive est rejetée avec une erreur SDK explicite.
- **CUI-1502 (MUST)** — Le Core UI ne connaît des pages des plugins que les **données de navigation** : id, libellé, icône, route, section, permission. Aucune interprétation du contenu (CUI-002).

## 2. Contrat d'enregistrement (fonctionnel, sans code)

Une vue de plugin est décrite par :

| Champ | Rôle | Contrainte |
|---|---|---|
| `id` | Identifiant de vue, unique dans le plugin | kebab-case, préfixé par le plugin id côté registre (`<plugin-id>.<view-id>`) |
| `label` | Libellé de navigation | Texte, I18N-001 (chaînes externalisées) |
| `icon` | Icône Lucide (ICON-001) | Déclarée au manifeste, sans collision de sens (V-37, ICON-008) |
| `route` | Chemin interne | **Toujours sous `/plugins/<plugin-id>/…`** (CUI-313) |
| `section` | Regroupement : `default` (section PLUGINS) ou nom de section secondaire (≥ 3 vues, PLUGIN-NAV-002) | Décidé par le Core UI selon le seuil |
| `permission` (UI-EVOL-03, VALIDATED) | Permission requise pour l'affichage | Vérifiée par le Core à chaque navigation (CUI-317) |
| `title`, `description` | Titre de vue et description (breadcrumb, recherche) | TEXT, jamais de HTML |
| `shortcuts` | Raccourcis proposés (V-36) | Validés contre la liste canonique KEYB-001 — un plugin ne peut pas réattribuer un raccourci |

- **CUI-1503 (MUST)** — Le Core valide la cohérence manifeste ↔ inscriptions : une vue non déclarée au manifeste est rejetée (MANIFEST-001) ; une icône non déclarée ou en collision est signalée (V-37).
- **CUI-1504 (MUST)** — Les sous-menus d'un plugin (nav secondaire ≥ 3 vues) suivent COMP-NAV-002 : composants natifs Orbit exclusivement (Sidebar, Navigation secondaire, Tabs).

## 3. Organisation dans la navigation (mandat §8.2)

```text
ORBIT
├── (sections Core, fixes — 03 §1)
├── PLUGINS                         (CUI-305)
│   ├── GitHub                      ← ≥ 3 vues : sous-section (PLUGIN-NAV-002)
│   │   ├── Repositories
│   │   └── Pull Requests
│   └── AI Agents                   ← 1–2 vues : items directs
│       └── Agents
└── Paramètres
```

- L'exemple du mandat (sections « GitHub », « AI Agents » au niveau racine) est réalisé ici avec **l'en-tête de section « PLUGINS »** qui les regroupe : la distinction Core/plugin est portée par le groupement, pas par un style différent (CUI-305, VIS-ID-004).

## 4. Validation à l'installation / au rechargement

| Cas | Traitement UI |
|---|---|
| Vue hors namespace `/plugins/<id>/` | Rejetée à l'installation ; le plugin est `InstalledInvalid` avec cause « UI route outside plugin namespace » (CUI-313) |
| Vue valide, plugin activé | Pages visibles + indexées dans la recherche (CUI-308) |
| Icône en collision de sens / non déclarée | Warning à l'installation + fallback icône `puzzle` (V-37, SHOULD) |
| Version d'`orbit.ui` incompatible (PLUGIN-API-003) | Plugin refusé au chargement avec cause lisible — pas de rendu dégradé |
| Vues déclarées mais non enregistrées en Initialize | Écart bloquant, MANIFEST-001 : `Failed` avec cause |

## 5. Activation et désactivation (mandat §8.3)

Effet de la désactivation d'un plugin, appliqué **en direct** par l'UI Host à la réception de `plugin.<id>.state.changed` (LC-004) :

| Élément | Désactivé/désinstallé | Réactivé |
|---|---|---|
| Pages dans la sidebar | Retirées immédiatement (CUI-504) | Réapparaissent |
| Routes UI | Non résolues → écran de remplacement (13 §8.1) si on les demande | Résolues |
| Éléments de recherche | Retirés de l'index (CUI-308) | Réindexés |
| Notifications historiques | **Restent consultables** (UI-DEC-V05, CUI-208) | idem |
| Données persistantes | **Non supprimées** (LC-008) ; `UninstalledData` visible dans Plugins (CUI-509) | idem |
| Vue du plugin affichée au moment de la désactivation | Error Boundary limitée : bandeau « This view belongs to a plugin that has been disabled » + actions [Aller au détail du plugin] [Retour Dashboard] — le shell reste interactif (ERR-006, CUI-208) | — |

- **CUI-1505 (MUST)** — Si l'utilisateur se trouve **dans** une page du plugin qui est désactivée : jamais de disparition brutale ni de freeze ; bandeau + redirection proposée, contexte de navigation préservé pour le retour (UX-004).
- **CUI-1506 (MUST)** — Les liens internes d'une page Core vers une page de plugin (liens croisés CUI-106) sont rendus disabled + tooltip quand le plugin n'est pas actif (CUI-311).

## 6. Cohérence graphique (mandat §8.4)

Le système de design partagé est le catalogue du design system, fourni aux plugins via `orbit.ui` :

- Fondations et tokens : lecture seule, résolus au rendu, thémables (PLUGIN-API-004, PLUGIN-ISO-002).
- Core Components : obligation d'usage (COMP-USE-001, PLUGIN-002) ; Plugin Components autorisés pour le domaine (PLUGIN-003) sur les fondations.
- Isolation bidirectionnelle : scoping CSS, pas de mutation du DOM hors racine, superpositions via l'API (PLUGIN-ISO-001..008).
- Rendu des vues : mécanisme **DEC-T10** — descriptif déclaratif JSON rendu par le Host avec les composants du design system, isolation CSS (PLUGIN-ISO-*) ; spécification détaillée du descriptif : `view-descriptor-spec.md` (prompt 03-06).
- Confirmations, toasts, notifications, navigation : **toujours les services du Core** (`dialogs.confirm`, `notify`, `navigation`) — un plugin n'implémente jamais ses propres modales, toasts ou historique (PLUGIN-API-006, PLUGIN-NAV-001, CUI-1302).
- Détail de mise en œuvre : [16-design-system.md](16-design-system.md) §3.

## 7. Ce que le Core n'impose pas

- **CUI-1507 (MUST)** — Le Core n'impose ni la conception métier des pages de plugin (structure interne, densité de ses listes métier) tant que les règles du design system sont respectées, ni une apparence « extraite » de la navigation Orbit.
- **CUI-1508 (MUST)** — Le Core n'héberge, ne versionne et ne modifie jamais le rendu des pages de plugin : il fournit le conteneur (zone de contenu sous LAYOUT-010), l'Error Boundary (ERR-006) et les services ; l'échec d'une page est confiné à sa zone.

## 8. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-1501 | Enregistrement des vues uniquement en Initialize, rapproché du manifeste | MUST |
| CUI-1502 | Le Core ne connaît que les données de navigation des vues | MUST |
| CUI-1503 | Validation manifeste ↔ inscriptions (vues, icônes) | MUST |
| CUI-1504 | Sous-menus via les composants natifs de navigation | MUST |
| CUI-1505 | Désactivation pendant la consultation : bandeau + redirection, jamais de disparition brute | MUST |
| CUI-1506 | Liens croisés vers plugins inactifs : disabled + tooltip | MUST |
| CUI-1507 | Le Core n'impose pas la conception métier des vues de plugin | MUST |
| CUI-1508 | Échec d'une vue de plugin confiné à sa zone | MUST |
