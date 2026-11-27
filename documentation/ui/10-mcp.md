# 10 — Gestion MCP (MCP Gateway)

Page `/mcp` : supervision et administration de la passerelle MCP (arch. 13). La page rend compréhensible les échanges sans exposer de détail technique inutile : **qui expose quoi, qui consomme quoi, dans quel état**.

## 1. Objectif

Distinguer clairement les deux rôles de la passerelle (DEC-V14/V15) :

1. **Exposition** — Orbit est un serveur MCP (`orbit-mcp`) : les plugins actifs y exposent tools / resources / prompts.
2. **Consommation** — Orbit et ses plugins consomment des **serveurs MCP externes** (code tiers non fiable, MCP-CONS-004).

## 2. Wireframe

```text
┌ Header de vue ───────────────────────────────────────────────────────────────┐
│ MCP            [Search…] [Type ▾] [État ▾]   ● orbit-mcp: connected  [↻] [•]│
├──────────────────────────────────────────────────────────────────────────────┤
│ Tabs : Exposition (1 srv) │ Serveurs externes (2) │ Clients (3) │ Erreurs (1)│
│ ── Exposition (plugins actifs déclarant kind: mcp) ───────────────────────── │
│ Interface               │ Fournisseur │ Tools │ Resources │ Prompts │ État   │
│ mcp:github-connector:…  │ github-conn.│ 3     │ 2         │ 1        │ ● ok   │
│ ── Serveurs externes consommés (par session de plugin, MCP-CONS-002) ─────── │
│ Serveur      │ Consommateur  │ Transport │ État        │ Outils │ Err.     │
│ github-mcp   │ github-conn.  │ stdio     │ ● connected │ 12     │ 0        │
│ drive-mcp    │ ci-monitor    │ http      │ ● reconnect │ 4      │ 3 (24h)  │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **CUI-1001 (MUST)** — Les deux tables sont séparées et étiquetées (« Exposed by plugins » / « External servers consumed ») : un lecteur doit pouvoir dire en un coup d'œil si Orbit parle de sa surface MCP ou d'un serveur tiers.
- **CUI-1002 (MUST)** — L'état des connexions externes est rendu par Connection Status (CONN-001..003) : `connected` / `disconnected` / `reconnecting` + compteur de tentatives ; à la déconnexion, les données restent visibles et marquées stale (CONN-002), jamais effacées.

## 3. Détail d'une interface exposée (side panel)

- Fournisseur (lien), liste des tools/resources/prompts déclarés (nom + description, CODE-001 pour les schémas), clients autorisés (grants `mcp-client:*` / `plugin:*`, lien vers 08), derniers appels (audit). Rappel affiché : « La surface visible dépend du client : deux clients voient des listes différentes (refus par défaut, MCP-AUTH-001) ».

## 4. Détail d'un serveur externe consommé (side panel)

```text
┌ Serveur externe : github-mcp ────────────────────────────────────────────────┐
│ Consommateur : plugin:github-connector   (session dédiée, arrêtée au Stop)   │
│ Transport    : stdio — commande déclarée par le plugin                       │
│ État         : ● connected (up 2 h 14)   Dernier appel : 40 s ago            │
│ Permission   : mcp:consume:external  (grant, lien → 08)                       │
│ ⓘ Serveur MCP externe = code tiers : processus séparé, contenu traité comme  │
│   une donnée, jamais comme une instruction (MCP-CONS-004, SEC-006).          │
│ Outils (12) / Ressources (2) / Prompts (1) — dépliables, schémas en replié   │
│ Dernières erreurs (3) — format ERR-002/003 + lien logs                       │
│ [Reconnect] [Stop session]                                                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **CUI-1003 (MUST)** — Les secrets d'environnement d'un serveur externe ne sont jamais affichés ; seules leur présence et leur date de mise à jour sont visibles (SEC-004, OQ-07).
- **CUI-1004 (MUST)** — « Stop session » confirme (CONFIRM-001) que l'arrêt coupe la session du plugin consommateur (MCP-CONS-002) ; la reconnexion se fait depuis le plugin ou via « Reconnect » (action Core, auditable).
- **CUI-1005 (SHOULD)** — Un résumé du flux d'échanges par interface (appels/minute, erreurs) est affiché en `type.mono.sm` quand disponible ; pas de trace détaillée des payloads dans la page (aller aux logs).

## 5. Onglet « Clients »

Principaux `mcp-client:<nom>` (arch. 13 §6) : transport (stdio local / HTTP distant), jeton (masqué, révocable — OQ-05), grants (lien 08), dernier usage. Rappel du refus par défaut par outil.

## 6. Onglet « Erreurs »

Erreurs MCP agrégées avec le mapping arch. 13 §7 : `MethodNotFound` → NOT_FOUND, `InvalidParams` → VALIDATION_FAILED, plugin arrêté → CAPABILITY_UNAVAILABLE, permission refusée → PERMISSION_DENIED (jamais silencieuse). Chaque ligne : lien vers le plugin, la connexion, les logs.

## 7. États

| État | Rendu |
|---|---|
| Loading | Skeletons |
| Empty | « No MCP interface exposed and no external server consumed » + description des deux rôles + lien Plugins |
| Partial | Tooltip « n of m sessions responded » (EMPTY-007) |
| Error | Error State + Retry ; une passerelle indisponible passe le header en `failed` (CONN-001) |

## 8. Permissions

- **CUI-1006 (PROPOSED)** — Lecture large ; écritures (reconnexion, arrêt de session, révocation de client) confirmées et auditées, réservées à l'administration locale en v1.

## 9. Responsive

- Compact : tabs au lieu de nav secondaire (NAV-001), tables à colonnes primary, détail en overlay.

## 10. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-1001 | Exposition et consommation clairement séparées | MUST |
| CUI-1002 | Connexions externes : Connection Status, données stale jamais effacées | MUST |
| CUI-1003 | Secrets jamais affichés | MUST |
| CUI-1004 | Arrêt de session confirmé (lié au cycle de vie du consommateur) | MUST |
| CUI-1005 | Résumé de flux affiché quand disponible, pas de payload | SHOULD |
| CUI-1006 | Écritures confirmées et auditées | PROPOSED |
