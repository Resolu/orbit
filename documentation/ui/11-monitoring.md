# 11 — Monitoring

Page `/monitoring` : supervision de l'écosystème (HealthMonitor + incidents, arch. 16). Elle répond à : « est-ce que tout va bien, et si non, où et depuis quand ? ».

## 1. Objectif

- État général d'Orbit + état par plugin, incidents, problèmes de santé, redémarrages automatiques, temps de réponse et ressources quand mesurés.
- Filtres et liens vers les pages de détail concernées (CUI-106).

## 2. Wireframe

```text
┌ Header de vue ───────────────────────────────────────────────────────────────┐
│ Monitoring     [Search…] [Gravité ▾] [Période ▾]  ● system  [↻] [•] [Alerts]│
├──────────────────────────────────────────────────────────────────────────────┤
│ Metric cards (≤ 6, DASH-002)                                                 │
│ [ Santé globale ● ] [ Plugins en erreur 1 ] [ Incidents 24h : 4 ]            │
│ [ Redémarrages auto 24h : 2 ] [ Latence API p95 : 42 ms ] [ MCP erreurs: 1 ] │
├───────────────────────────────────────────────┬──────────────────────────────┤
│ Contenu principal : Incidents & santé         │ Side panel : Plugins         │
│ Table (tri : récents d'abord)                 │ (480 px, wide)               │
│ Horodatage│ Source     │ Type        │ Action │ chaque plugin :              │
│ 2 m ago   │ heavy-ml   │ process_kil.│ rest.  │ ● github-conn.  ok          │
│ 9 m ago   │ heavy-ml   │ loop lag    │ alert  │ ● ci-monitor    degraded    │
│ 31 m ago  │ heavy-ml   │ heartbeat   │ disab. │ ● heavy-ml      failed      │
│ 1 h ago   │ ci-monitor │ exceptions  │ —      │   « 5 failures » [Re-activate]│
│ Chaque ligne : [plugin] [logs] [incident détail]      ● draft-import invalid │
└───────────────────────────────────────────────┴──────────────────────────────┘
```

## 3. Contenu détaillé

### 3.1 Metric cards

Conformes à DASH-002/003 (affichage pur + lien). Valeur manquante (ressource non mesurée, arch. 16 §6 : CPU/mémoire seulement en subprocess) : « — » + tooltip « Not measurable in in-process mode » (METRIC-004, CUI-104 — la limite est documentée, pas cachée : MON-005).

### 3.2 Table d'incidents

- Colonnes primary : horodatage relatif (TIME-002), source (plugin / core, lien), type d'incident (badge). Secondary : cause résumée (ERR-002), action prise (alert / restart / auto-disable), résultat, `invocation_id`.
- Tri par récence ; filtres : gravité (`degraded` / `failed` / `restart` / `auto-disable`), plugin, période (DATA-003).
- **CUI-1101 (MUST)** — Chaque ligne expose les actions : « View plugin », « View logs », dépliage du détail d'incident (cause structurée, jamais stack brute — ERR-003).
- **CUI-1102 (MUST)** — La désactivation automatique (MON-003) est rendue comme un incident de type `auto-disabled` avec les actions de rattrapage : « Re-activate », « Adjust health policy » (lien Paramètres > Monitoring ou détail du plugin).

### 3.3 Side panel « Plugins »

État de santé de chaque plugin (Status Indicator + libellé), compteur d'échecs consécutifs, politique de santé effective (heartbeat, tolérance, on_failure), dernière transition. Clic → détail du plugin (onglet overview, CUI-106).

## 4. Temps réel

- **CUI-1103 (MUST)** — Les nouveaux incidents arrivent par le flux d'événements (CUI-207) : nouvelle ligne animée seule (FEED-002), compteur de fraîcheur (DASH-006). Un changement de santé d'un plugin met à jour la ligne correspondante sans re-render global (DASH-008).
- **CUI-1104 (MUST)** — Perte du flux : Connection Status + données figées marquées stale (CONN-002), jamais vidées.

## 5. États

| État | Rendu |
|---|---|
| Loading | Skeletons cartes + table |
| Empty (aucun incident) | Empty State positif : « No incidents in the selected period » — pas un écran mort ; les metric cards restent actives |
| Partial | Tooltip précis par plugin non répondant (EMPTY-007) |
| Error | Bandeau offline (ERR-004) + Retry par zone |

## 6. Permissions

- **CUI-1105 (PROPOSED)** — Lecture large ; le détail des incidents inclut les données d'audit si l'utilisateur a le droit de les consulter (17 §2).

## 7. Responsive

- Compact : cartes sur 2–3 rangées, side panel en overlay, table à colonnes primary, filtres réduits (DASH-001).

## 8. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-1101 | Incidents : actions + dépliage, jamais de stack brute | MUST |
| CUI-1102 | Auto-désactivation : incident visible avec rattrapage réversible | MUST |
| CUI-1103 | Temps réel ciblé, animation du seul nouvel élément | MUST |
| CUI-1104 | Perte de flux : stale explicite, jamais de vidage | MUST |
| CUI-1105 | Lecture large ; audit selon permissions | PROPOSED |
