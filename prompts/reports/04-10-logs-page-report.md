# Rapport — 04-10 Page Logs

## Statut

**VALIDATED (2026-12-07)** — revue orchestrateur : implémentation agent complétée
(TypeScript, pause/pending, robustesse E2E), E2E réel exécuté, `make test` vert.

## Résumé

- **API admin lecture seule** : `GET /api/core/logs` et `GET /api/core/logs/sources`
  projettent les logs JSONL structurés (`<orbit-home>/logs/orbit.log*`) avec
  filtres `level` (répétable), `source` (répétable), `q`, `since`, `until`,
  `limit` (défaut 500, max 10 000), `order` (`desc` par défaut, `asc` pour le
  follow). Normalisation des niveaux, source dérivée du logger (non
  falsifiable), troncature (`total`/`truncated`), rétention exposée, lignes
  invalides ignorées, `id` stable pour la déduplication.
- **Page `/logs`** : toolbar (recherche locale, niveaux multi, sources multi,
  période « last n minutes » + dates), indicateur Live/Pause/Follow, polling
  2 s, détail en side panel, export JSONL/TXT navigateur, masquage secrets en
  défense en profondeur, états loading/empty initial/empty filtré+reset/error+
  retry/troncature, lien permanent vers l'audit (`/permissions?tab=audit`).
- **Réutilisation de `DsLogViewer`** (04-02) via extensions rétro-compatibles
  uniquement (props optionnelles + événement `select`), sans régression.
- Câblage route, client API typé, i18n, tests backend/UI/E2E.
- **Aucune modification** de `documentation/`, du LoggingSystem 01-05, ni de
  composant DS autre que l'extension documentée de `DsLogViewer`.

## Fichiers créés / modifiés / supprimés

### Créés
- `tests/unit/test_admin_api_logs.py` — tests unitaires de l'API logs.
- `tests/e2e/test_logs_page.py` — E2E réel (Core + Vite + Chromium).
- `ui/src/components/logs/LogsPage.vue` — page Logs.
- `ui/src/utils/secrets-masking.ts` — masquage secrets UI (défense en profondeur).
- `ui/tests/logs-page.spec.ts` — tests unitaires UI (11 tests).
- `prompts/reports/04-10-logs-page-report.md` — ce rapport.

### Modifiés
- `core/src/orbit/core/api/models.py` — `LogEntryModel`, `LogListResponse`, `LogSourcesResponse`.
- `core/src/orbit/core/api/service.py` — lecture/filtrage/normalisation JSONL, helpers, sources, rétention.
- `core/src/orbit/core/api/routes.py` — routes `GET /api/core/logs` et `/logs/sources`.
- `core/src/orbit/core/app.py` — injection de `log_retention_days` (`config.logs.retention_days`).
- `ui/src/types/core-api.ts` — types logs.
- `ui/src/services/core-api.ts` — `listLogs()` / `listLogSources()`.
- `ui/src/components/pages/RouteView.vue` — branche `logs` → `LogsPage`.
- `ui/src/components/ds/data/DsLogViewer.vue` — extensions rétro-compatibles (`hideToolbar`, `searchTerm`, `selectedId`, watch `autoScroll`, emit `select`).
- `ui/src/i18n/en.ts` — clés `logs.*`.

### Supprimés
- Aucun.

### Non modifiés (conforme aux contraintes)
- `documentation/**` (intouché).
- Statuts et `prompts/README.md` (modifiés par l'orchestrateur uniquement, pas par l'implémentation).
- LoggingSystem 01-05 (`core/src/orbit/core/logging/*`).
- `ui/src/components/ds/tables/DsTable.vue` et le reste du DS 04-02 (seule exception documentée : `DsLogViewer.vue`).

## Mapping critères d'acceptation (AC1–AC10)

| AC | Statut | Preuve |
|---|---|---|
| AC1. `/logs` accessible navigation + URL directe | PASS | Route `logs` réservée (`ui/src/types/navigation.ts`), rendue via `RouteView.vue` ; E2E ouvre directement `/logs` et attend `[data-page="logs"]`. |
| AC2. Log Viewer intégré, conforme LOG-001..005 | PASS | `LogsPage.vue` réutilise `DsLogViewer` (mono, virtualisation, buffer). Extensions rétro-compatibles uniquement ; `ui/tests/ds-log-viewer.spec.ts` 4/4. |
| AC3. Filtres recherche/niveau/source/période | PASS | API filtres testés (`tests/unit/test_admin_api_logs.py`) ; UI recherche + multi-select niveau/source + période/dates ; tests UI (recherche, niveau, source, reset) et E2E (recherche, niveau, source). |
| AC4. Follow + pause sans perte | PASS | Polling 2 s (`POLL_MS`), `since` dernier horodatage en `order=asc`, dédup `id` stable. En pause, le buffer affiché reste figé, les nouvelles entrées sont mises en attente et comptées (« n pending »), puis rejouées à la reprise (`pollNew`/`flushPending`). Test UI dédié pause→pending→resume ; indicateur Live/Pause. |
| AC5. Détail complet (CUI-1201..1203) | PASS | Side panel : timestamp ISO mono, niveau, source badge core/plugin + lien `/plugins/{id}`, logger, `request_id`/`invocation_id` cliquables (filtre), champs `DsKeyValueList`, payload/exception `DsCodeBlock`, Copy entry (JSON), Open in context. Tests UI (détail, corrélation, copie) + E2E (détail, invocation). |
| AC6. Export JSONL/TXT | PASS | Export navigateur via `Blob` + `URL.createObjectURL` sur la sélection filtrée (masquée), JSONL (`application/x-ndjson`) et TXT ; test UI dédié. |
| AC7. Secrets masqués (CUI-1203, SEC-004) | PASS | Core : masquage à l'écriture (01-05, inchangé). UI : `secrets-masking.ts` (clés sensibles + patterns Bearer/sk-/ghp-/AIza/key=value) appliqué message/champs/exception/export/copie ; notice « masked — value not logged ». Tests UI + E2E vérifient l'absence du secret. |
| AC8. Logs ≠ Audit visible (CUI-1205) | PASS | Bandeau d'information + bouton « Open audit log » → `/permissions?tab=audit`. Tests UI et E2E vérifient la navigation. |
| AC9. États loading/empty/partial/error | PASS | Loading skeletons, empty initial, empty filtré + Reset, alerte rétention/troncature, Error State + Retry (données conservées). Tests UI (loading, empty initial, empty filtré+reset, error+retry). |
| AC10. WCAG 2.2 AA | PASS (ciblé) | Titre hiérarchique, contrôles étiquetés (`DsSearchInput`, `DsMultiSelect`, `DsDatePicker`, select période), rôles DS (`combobox`, `option`, `log`), focus/contraste via composants et tokens DS. Pas d'audit axe automatisé dans cette étape (même approche que 04-09). |

## Commandes exécutées + résultats

### Backend
- `uv run pytest -q tests/unit/test_admin_api_logs.py` → **6 passed**.
- `uv run ruff check` (fichiers touchés + tests) → **All checks passed**.
- `uv run ruff format --check` (fichiers touchés + tests) → **propre**.
- `uv run mypy core/src/orbit/core/api/{models,service,routes}.py core/src/orbit/core/app.py` → **Success: no issues found**.
- `make test` → **1108 passed** en 298,30 s (ruff + format check + mypy + pytest, E2E inclus).

### Frontend
- `npm run typecheck` → **OK**.
- `npm run lint` → **OK** (`--max-warnings 0`).
- `npx vitest run tests/ds-log-viewer.spec.ts tests/logs-page.spec.ts` → **11 tests** (4 + 7 corrigés/renforcés).
- `npm run test` → **276 passed** (30 fichiers).

### E2E (réel)
- `uv run pytest tests/e2e/test_logs_page.py --no-cov` → **1 passed**.
- Seed JSONL déterministe avec horodatages relatifs (`now - n min`) pour rester dans la fenêtre par défaut, fermeture explicite du menu multi-select avant le clic détail.

## Détails d'implémentation / décisions

- **API logs (lecture seule)** : lecture de `orbit.log*` (actif + rotations) depuis `<orbit-home>/logs/` ; réponses triées (anti-chronologique par défaut) ; bornes et rétention exposées.
- **Source non falsifiable (CUI-1202)** : `source`/`plugin_id` calculés depuis le namespace du logger (`orbit.plugins.<id>.*` → plugin, sinon `core`). Un champ `source` fourni est conservé seulement en donnée `reported_source`, jamais utilisé comme identité (testé).
- **Normalisation niveaux** : `WARNING→warn`, `CRITICAL/FATAL→error`, `INFO/DEBUG/TRACE` conservés en minuscules.
- **IDs stables / dédup** : hash déterministe `file:line:ts:logger:level:message` pour ne pas dupliquer pendant le follow.
- **Follow = polling 2 s** (le Core n'expose pas de streaming de logs) ; pause + compteur pending + rejeu à la reprise.
- **Masquage** : défense en profondeur UI en plus du masquage Core à l'écriture.
- **Export** : généré côté navigateur, non bloquant, sur la vue filtrée bornée.
- **DsLogViewer** : extensions optionnelles documentées, comportement par défaut et tests existants préservés.

## Risques / limites

- **Polling vs streaming** : latence 0–2 s et charge proportionnelle au polling (comportement voulu par le prompt si pas de streaming).
- **Filtrage UI sur buffer local** : fenêtre `limit=10000` bornée par la période ; troncature affichée, export limité au buffer filtré.
- **Recherche** : locale sur le buffer chargé ; l'API supporte `q` pour des usages futurs. La navigation « précédent/suivant » entre résultats est celle du DS (masquée quand la toolbar du viewer est masquée) ; la page filtre déjà la liste en direct.
- **Masquage UI** : heuristique (patterns courants) ; la garantie principale reste le masquage Core.
- **A11y** : structure/labels/tokens DS conformes ; pas d'audit axe automatisé.
- **Screenshots** : non jointes (environnement texte) ; les états sont couverts par Vitest + E2E.

## Confirmation contraintes
- Aucune modification dans `documentation/`.
- Aucun commit effectué.
- LoggingSystem 01-05 non modifié.
- `DsLogViewer` uniquement étendu de façon rétro-compatible (tests existants verts).
- `make test` complet vert.
