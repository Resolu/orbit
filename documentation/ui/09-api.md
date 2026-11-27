# 09 — Gestion de l'API (API Gateway)

Page `/api` : supervision et administration de l'API Gateway (arch. 10). Le Core est l'unique serveur web (DEC-V07, GLOB-001) ; cette page ne fait que **révéler** ce que le Core route : routes enregistrées par les plugins, leur état, leurs erreurs.

## 1. Objectif

- Voir toutes les routes enregistrées : fournisseur, méthode, chemin, version, état, collisions éventuelles, erreurs récentes, statistiques d'usage.
- Naviguer vers le fournisseur et les permissions associées.

## 2. Wireframe

```text
┌ Header de vue ───────────────────────────────────────────────────────────────┐
│ API            [Search…] [Fournisseur ▾] [État ▾]   ● Gateway   [↻] [•]     │
├──────────────────────────────────────────────────────────────────────────────┤
│ Tabs : Routes (9) │ Erreurs récentes (2) │ Découverte                        │
│ Méthode │ Chemin complet                        │ Version │ État    │ Erreurs │
│ GET     │ /api/plugins/github-connector/pulls/v1│ v1      │ ● active│ 0       │
│ POST    │ /api/plugins/github-connector/sync/v1 │ v1      │ ● active│ 2 (24h) │
│ GET     │ /api/core/health                      │ —       │ ● active│ 0       │
│ GET     │ /api/plugins/ci-monitor/report/v1     │ v1      │ ○ down  │ —       │
│                                                              « 9 routes »    │
└──────────────────────────────────────────────────────────────────────────────┘
```

- Colonnes primary : méthode (Badge neutre mono : GET/POST/…), chemin complet (mono copiable, TYPO-007 troncature centrale), état. Secondary : fournisseur, version, erreurs 24 h, latence moyenne (si mesurée, mono `tabular-nums`).
- **CUI-901 (MUST)** — L'état d'une route suit l'état du plugin fournisseur (arch. 10 §4) : `active` (plugin actif), `down` — plugin arrêté/pause (`503`), `error` — plugin en échec. Tooltip : « PLUGIN_INACTIVE — plugin ci-monitor is stopped » (codes canoniques, arch. 10 §9).
- **CUI-902 (MUST)** — Une **collision de route** (rejet à l'Initialize, API-REG-002) ne peut pas exister dans la table (le Core la refuse) ; si le rapprochement manifeste/inscriptions détecte une incohérence (MANIFEST-001), elle apparaît en bandeau d'erreur en tête de table avec le plugin et la route en cause, et un lien vers le détail du plugin (état `InstalledInvalid`/`Failed`).

## 3. Détail d'une route (side panel)

- Chemin complet + chemin relatif déclaré (copie KV-002), schéma de requête/réponse (Code Block replié), fournisseur (lien), permission associée (lien vers la grant consommateur × capacité, 08), statistiques (latence, volumétrie — si disponibles), dernières erreurs (résumé ERR-002 + `request_id` copiable + lien logs).
- **CUI-903 (MUST)** — Les erreurs affichées suivent ERR-003 : message exploitable, jamais d'exception brute ; les détails techniques sont repliés dans un Code Block.

## 4. Onglet « Erreurs récentes »

Table des erreurs API agrégées : horodatage, route, code canonique (`PLUGIN_ERROR`, `TIMEOUT`, `PERMISSION_DENIED`…), `request_id`, plugin. Filtre par code et par plugin. Lien par ligne : plugin + logs. (Même source que Monitoring, 11 — la vue est filtrée sur le domaine API.)

## 5. Onglet « Découverte »

Conforme à l'arch. 10 §7 : liens vers `/api/core/openapi.json` (spécification agrégée), `/api/plugins` (inventaire), et par plugin `/api/plugins/<id>/openapi.json`. Rappel explicite dans la vue : « L'inventaire est public — l'invocation reste autorisée par grant » (ARCH-004).

- **CUI-904 (MUST)** — La page n'expose jamais le contenu des handlers ni de payload d'erreur brut ; les schémas affichés sont les contrats déclarés (CAP-002).

## 6. Authentification et principaux externes

Section du side panel d'en-tête (ou onglet « Découverte ») listant les principaux `http-client:*` connus et leurs grants (OQ-05 : jeton local + clés nommées) : nom, créé le, dernier usage, révocation. Rappel du refus par défaut (API-AUTH-001) affiché en tête.

## 7. États

| État | Rendu |
|---|---|
| Loading | Skeletons |
| Empty (aucun plugin) | « No plugin routes registered » + description (« The Core serves its own endpoints: /api/core/* ») + lien Plugins |
| Error | Error State + Retry ; l'état du gateway lui-même est rendu dans le header (● Gateway, CONN-001) |
| Partial | Tooltip sur les routes dont les stats sont indisponibles (EMPTY-007) |

## 8. Permissions

- **CUI-905 (PROPOSED)** — Lecture large ; aucune action d'écriture (les routes sont gérées par le cycle de vie des plugins, pas par l'UI). La gestion des clés API (si OQ-05 (b) validé) est une écriture confirmée et auditable.

## 9. Responsive

- Compact : colonnes secondary masquées ; chemin tronqué au milieu ; détail en overlay.

## 10. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-901 | État de route aligné sur l'état du fournisseur + codes canoniques | MUST |
| CUI-902 | Collision/incohérence : bandeau d'erreur + lien plugin, jamais une table incohérente | MUST |
| CUI-903 | Erreurs : format ERR-002/003, request_id copiable, lien logs | MUST |
| CUI-904 | Seuls les contrats déclarés sont affichés (CAP-002) | MUST |
| CUI-905 | Page en lecture ; écritures limitées à la gestion des clés (OQ-05) | PROPOSED |
