# 06 — Gestion des outils

Page `/tools` : catalogue centralisé des outils (ToolRegistry, arch. 14) — outils natifs (fournisseur virtuel `core`, DEC-P12) et outils fournis par les plugins, avec gestion des accès par plugin consommateur.

## 1. Objectif

- Répondre à : « quels outils existent, qui les fournit, qui peut les utiliser ? ».
- Permettre de gérer l'accès par plugin (TOOL-003 : un outil disponible n'est pas actif pour tous).

## 2. Wireframe

```text
┌ Header de vue ───────────────────────────────────────────────────────────────┐
│ Outils        [Search…] [Fournisseur ▾] [Risque ▾] [État ▾]        [↻] [•]   │
├──────────────────────────────────────────────────────────────────────────────┤
│ Tabs : Catalogue (24) │ Accès par plugin                                     │
│ ┌──────────────────────────────────────────────────────────────────────────┐ │
│ │ Nom                │ Fournisseur │ Version │ Risque      │ État        │  │
│ │ http-request       │ core        │ 1.0.0   │ ● effectful │ ● available │  │
│ │ file-read          │ core        │ 1.0.0   │ ● effectful │ ● available │  │
│ │ clock-now          │ core        │ 1.0.0   │ ○ safe      │ ● available │  │
│ │ shell-exec         │ core        │ 1.0.0   │ ● dangerous │ ● available │  │
│ │ github.list-prs    │ github-conn.│ 1.0.0   │ ○ safe      │ ● available │  │
│ │ ml.classify        │ heavy-ml    │ 2.0.0   │ ○ safe      │ ○ withdrawn │  │
│ └──────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────┘
```

- Colonnes primary : nom (mono copiable), fournisseur (badge `core` distinct), état. Secondary : version, risque, description tronquée, dernier usage (horodatage relatif).
- **CUI-601 (MUST)** — Le risque est rendu par Badge (`safe` / `effectful` / `dangerous`, triade feedback correspondante) + tooltip décrivant la signification ; un outil `dangerous` porte en plus l'icône `triangle-alert` (TOOL-002, jamais la couleur seule).
- **CUI-602 (MUST)** — Un outil retiré (fournisseur arrêté/désinstallé, arch. 14 §4) reste listé en état `withdrawn` (STATUS : `offline`) avec tooltip « Provider stopped » tant que sa désactivation pour les consommateurs est en cours ; il disparaît du catalogue actif après traitement. Un outil inconnu n'est jamais rendu actif par erreur.

## 3. Détail d'un outil (side panel ou page `/tools/{provider}/{name}`)

```text
┌ Outil : tool:core.http-request@1 ────────────────────────────────────────────┐
│ ● Available   risk: effectful   audited: yes   timeout: 30s   v1.0.0         │
│ « Requêtes HTTP sortantes »                                                  │
│ ── Schéma d'entrée (Code Block, replié par défaut) ──────────────────────────│
│ ── Accès par consommateur ───────────────────────────────────────────────────│
│ Consommateur        │ Autorisé   │ Dernier usage │ [Action]                  │
│ plugin:ci-monitor   │ ✓ granted  │ 2 m ago       │ [Revoke]                  │
│ plugin:github-conn. │ ✗ denied   │ —             │ [Grant]                   │
│ mcp-client:claude   │ ✓ granted  │ 5 m ago       │ [Revoke]                  │
│                                              → historique d'audit (08 §5)   │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **CUI-603 (MUST)** — La section « Accès par consommateur » applique CUI-104 : le tableau liste les consommateurs **qui ont demandé ou utilisé** l'outil + les consommateurs actifs connus ; l'état granted/denied est explicite (CUI-104). Accorder = confirmation avec conséquences (13 §6) ; révoquer = confirmation simple, effet immédiat (PERM-005).
- **CUI-604 (MUST)** — Un outil `dangerous` ne peut pas être accordé depuis cette vue sans la confirmation renforcée (CONFIRM-002) et un rappel explicite « Tool is marked dangerous — invocations are always audited ».

## 4. Onglet « Accès par plugin »

Vue inversée : par plugin consommateur, la liste de ses outils activés et des outils recommandés non activés (`recommends.tools` du manifeste, arch. 14 §4). Actions : activer un outil recommandé (grant en un écran, CUI-506), retirer un accès. Lien croisé vers le détail du plugin.

## 5. États

| État | Rendu |
|---|---|
| Loading | Skeletons de lignes |
| Empty | « No tools available » + description (outils natifs absents : renvoyer à la configuration du Core) ; ne se produit jamais avec les outils natifs présents (OQ-09) |
| Partial | Tooltip « n of m tools resolved » (EMPTY-007) |
| Error | Error State + Retry (ERR-002) |

## 6. Permissions

- **CUI-605 (PROPOSED)** — Consultation : lecture large. Gestion des accès (grant/revoke) : décision humaine tracée dans l'AuditLog (PERM-002/007) ; en v1 mono-utilisateur, réservée à l'utilisateur local.

## 7. Responsive

- Compact : colonnes secondary masquées ; le détail s'ouvre en side panel overlay ; actions de ligne dans le menu `⋯`.

## 8. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-601 | Risque rendu par Badge + tooltip, jamais la couleur seule | MUST |
| CUI-602 | Outil retiré : état `withdrawn` explicite, jamais un fantôme actif | MUST |
| CUI-603 | Accès par consommateur : discovery/autorisation distinctes, effet immédiat | MUST |
| CUI-604 | Outil `dangerous` : confirmation renforcée obligatoire | MUST |
| CUI-605 | Gestion des accès = décision humaine auditable | PROPOSED |
