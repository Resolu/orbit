# 12 — Logs

Page `/logs` : journal centralisé des logs du Core et des plugins (LoggingSystem, arch. 03 §6). L'origine de chaque entrée est toujours identifiable (producteur injecté par le proxy — le plugin ne peut pas usurper son identité de log).

## 1. Objectif

Rechercher, filtrer, lire, copier et exporter les logs, avec distinction claire des sources : `core` (par composant) et chaque plugin (`orbit.plugins.<id>`).

## 2. Wireframe

```text
┌ Header de vue ───────────────────────────────────────────────────────────────┐
│ Logs           [Recherche locale ⌘F…] [Niveau ▾] [Source ▾] [Période ▾]     │
│                                              [Export ▾] [⏸ Pause] [↻ Follow]│
├──────────────────────────────────────────────────────────────────────────────┤
│ Conteneur inset (LOG-001, mono, 28 px, virtualisé)                           │
│ 14:32:07.512  INFO  core.api-gateway        GET /api/core/health 200 4ms     │
│ 14:32:08.021  INFO  github-connector        Poll completed: 3 PRs (req_01H…) │
│ 14:32:09.880  WARN  ci-monitor              CapabilityUnavailable pr-feed@2  │
│ 14:32:10.101  ERROR heavy-ml                Invocation timeout (inv_01J…)    │
│ … (10 000 lignes max en mémoire — « 4 230 older lines — load full history ») │
│ ┌ Détail (clic sur une ligne, side panel) ─────────────────────────────────┐ │
│ │ Horodatage ISO 8601 · niveau · source · plugin_id · request_id/invocation│ │
│ │ Champs structurés (KV-001, copiables) · payload en Code Block replié     │ │
│ │ [Copy entry] [Open in context]                                           │ │
│ └──────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────┘
```

## 3. Fonctionnalités

| Fonction | Règle |
|---|---|
| Recherche textuelle | Locale à la zone (Cmd/Ctrl+F, KEYB-001), sur message + champs ; résultats surlignés |
| Filtre par niveau | Chips de filtre `trace/debug/info/warn/error`, couleur + **préfixe texte** (LOG-002) — jamais la couleur seule |
| Filtre par plugin | Multi Select (SELECT-004) : `core` + plugins installés ; décoché = absent du flux |
| Filtre par période | Date Picker (DATE-001) ou « last n minutes » ; le passé charge l'historique complet (bouton « load full history » de DATA-006) |
| Affichage chronologique | Anti-chronologique par défaut ; « Follow » (DATA-005) bascule en flux temps réel auto-scrollé, suspendu dès que l'utilisateur remonte, bouton « Resume follow » + compteur de lignes en attente |
| Détail d'une entrée | Side panel (LAYOUT-011) : horodatage ISO 8601 mono (TIME-001), champs structurés en Key Value List (KV-001, copie au hover), corrélation (`request_id`/`invocation_id`) cliquable → filtre sur la corrélation |
| Copie | « Copy entry » (JSON) + copie au survol des champs (KV-002) |
| Export | Menu `Export` : sélection filtrée en `.jsonl`/`.txt` ; volumineux = opération très longue non bloquante (DATA-009) |

- **CUI-1201 (MUST)** — Le Log Viewer applique LOG-001 à LOG-005 et DATA-005 à DATA-007 : conteneur inset, mono, sélectionnable, buffer plafonné (10 000 lignes) avec ligne d'en-tête persistante de troncature, virtualisation.
- **CUI-1202 (MUST)** — La source est rendue par colonne dédiée (badge `core` ou nom du plugin, lien vers le détail du plugin) ; un plugin n'a jamais le moyen visuel ni technique de se faire passer pour un autre (identité injectée par le proxy, arch. 03 §6).
- **CUI-1203 (MUST)** — Les secrets sont masqués dans l'affichage comme dans le stockage (SEC-004) : champs reconnus comme sensibles rendus `••••` avec tooltip « masked — value not logged ».

## 4. Live et pause

Conforme à STREAM-003/004 : bouton pause de la toolbar — le flux continue d'arriver en mémoire (compteur « n pending »), rejeu à la reprise ; rien n'est perdu silencieusement. Indicateur Live (LIVE-001/002) à côté du titre quand le suivi actif.

## 5. États

| État | Rendu |
|---|---|
| Loading | Skeletons de lignes mono |
| Empty | « No log entries match the current filters » + action « Reset filters » ; jamais un conteneur vide muet (EMPTY-001) |
| Partial | Bandeau « Rotation: entries older than 14 days are archived » (rétention configurable) |
| Error | Error State + Retry ; flux interrompu : CONN-002 (données conservées + bandeau) |

## 6. Permissions

- **CUI-1204 (PROPOSED)** — Lecture des logs = lecture large en v1 ; avec OQ-05, filtrable par plugin selon les droits (un plugin dont la lecture est interdite reste dans le filtre mais rend « n entries hidden by permissions » plutôt que de mentir par absence — UX-010).
- **CUI-1205 (MUST)** — Les logs sont diagnostiques et rotatifs ; ils ne remplacent pas l'audit (PERM-007). La page propose un lien « Ouvrir l'audit » vers 08 §5.

## 7. Responsive

- Compact : colonne timestamp figée (DATA-007), détail en overlay plein écran, filtres réduits à un Select.

## 8. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-1201 | Log Viewer conforme LOG-*/DATA-5..7, buffer plafonné | MUST |
| CUI-1202 | Source identifiable et infalsifiable, colonne dédiée | MUST |
| CUI-1203 | Secrets masqués à l'affichage et au stockage | MUST |
| CUI-1204 | Lecture filtrée par permissions ; données masquées annoncées | PROPOSED |
| CUI-1205 | Logs ≠ audit : lien croisé permanent | MUST |
