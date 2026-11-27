# 07 — Gestion des capacités

Page `/capabilities` : inventaire des capacités exposées par les plugins (CapabilityRegistry, arch. 11). Règle directrice : **découverte ≠ autorisation** (ARCH-004, CUI-104) — cette page rend la distinction visible en permanence.

## 1. Objectif

- Comprendre : quelle capacité existe, quel plugin la fournit, de quel type elle est, si elle est disponible, qui peut y accéder et avec quelle permission.
- Distinguer **capacités découvertes** (exposées, visibles) des **capacités autorisées** (grants actives).

## 2. Wireframe

```text
┌ Header de vue ───────────────────────────────────────────────────────────────┐
│ Capacités      [Search…] [Type ▾] [Fournisseur ▾] [Autorisation ▾]  [↻] [•] │
├──────────────────────────────────────────────────────────────────────────────┤
│ Tabs : Toutes (18) │ Autorisées (7) │ En demande (1)                         │
│ Référence                          │ Type    │ Fournisseur │ Dispo │ Accès  │
│ generic:github-connector:pr-feed@2 │ generic │ github-conn.│ ● ok  │ 2 / 3 │
│ api:github-connector:pulls@1       │ api     │ github-conn.│ ● ok  │ 1 / 2 │
│ tool:github-connector:github.list… │ tool    │ github-conn.│ ● ok  │ 1 / 1 │
│ mcp:github-connector:github-mcp    │ mcp     │ github-conn.│ ● ok  │ 0 / 1 │
│ generic:workflow-registry:…@2      │ generic │ ci-monitor  │ ○ unav│ 0 / 0 │
│                                                            « 18 capacités »  │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **CUI-701 (MUST)** — Colonne « Accès » = `grants actives / consommateurs demandeurs` ; elle distingue explicitement découverte (la ligne existe) et autorisation (le compte). Le filtre « Autorisation » propose : autorisées (≥ 1 grant), non autorisées, demandes en attente.
- **CUI-702 (MUST)** — La référence canonique est affichée en mono copiable et inclut la version majeure (`@2`), partie de l'identité (arch. 11 §2, COMPAT-003).

## 3. Détail d'une capacité (side panel 320/480 px)

```text
┌ generic:github-connector:pr-feed@2 ──────────────────────────────────────────┐
│ Fournisseur : github-connector (● Active) — « Suivi des PR »                 │
│ Disponibilité : ● Available (fournisseur actif)                              │
│ Contrat : schéma d'entrée/sortie (Code Block replié, ERR-003)                │
│ ── Consommateurs ─────────────────────────────────────────────────────────── │
│ plugin:ci-monitor    ✓ granted (9 m ago, granted_by: user)                   │
│ plugin:reporting     ✗ not_authorized   [Grant]                              │
│ plugin:summarizer    ⏳ request pending (reason: « Résumé hebdo ») [Décider] │
│ ── Permissions nécessaires ───────────────────────────────────────────────── │
│ kind: generic — invocation vérifiée à chaque appel, sans cache (PERM-003)    │
│ [Voir l'audit] [Voir le fournisseur]                                         │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **CUI-703 (MUST)** — Le détail liste les consommateurs dans les trois états de CUI-104 : autorisé, non autorisé, demande en attente. Une demande en attente expose le `reason` fourni par le consommateur (arch. 07 §3.7) et l'action « Décider » qui ouvre le flux de décision de [08-permissions.md](08-permissions.md) §4.
- **CUI-704 (MUST)** — « Disponibilité » reflète le cycle de vie du fournisseur (CAP-*, arch. 11 §6) : `Available`, `Unavailable — provider paused`, `Unavailable — provider stopping`, `Withdrawn — provider uninstalled`. Tooltip avec l'horodatage de dernière transition.
- **CUI-705 (MUST)** — Capacités de versions majeures distinctes (`@1` / `@2`) : lignes séparées, jamais fusionnées (COMPAT-001/003) ; les grants de `@1` ne se propagent jamais à `@2`.

## 4. Onglet « En demande »

Liste des demandes d'accès (`request_access`, CAP-003) en attente : consommateur, capacité, reason, date. Action par ligne : Décider (accorder/refuser, 08 §4). Badge de compteur dans la sidebar (CUI-304).

## 5. États

| État | Rendu |
|---|---|
| Loading | Skeletons |
| Empty (aucun plugin) | « No capabilities exposed — install and activate a plugin » + bouton « Plugins » (CUI-001) |
| Partial | Tooltip précis sur les capacités dont le contrat n'a pas pu être résolu (EMPTY-007) |
| Error | Error State + Retry |

## 6. Permissions

- **CUI-706 (PROPOSED)** — La liste est un droit de lecture volontairement large côté plugins (« wall-of-glass », arch. 11 §7) ; côté UI, même principe en v1 mono-utilisateur. La modification des grants suit CUI-605.

## 7. Responsive

- Compact : colonnes secondary masquées, référence tronquée en milieu (TYPO-007) avec copie au hover (KV-002), détail en overlay.

## 8. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-701 | Colonne « Accès » : grants/demandeurs, filtre d'autorisation | MUST |
| CUI-702 | Référence mono copiable incluant la version majeure | MUST |
| CUI-703 | Consommateurs : autorisé / non autorisé / en attente, décision accessible | MUST |
| CUI-704 | Disponibilité alignée sur le cycle de vie du fournisseur | MUST |
| CUI-705 | Versions majeures = lignes distinctes, grants non propagées | MUST |
| CUI-706 | Lecture large des capacités ; écriture auditable | PROPOSED |
