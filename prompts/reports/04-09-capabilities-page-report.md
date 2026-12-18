# Prompt 04-09 — Page Capacités — Report

## Status
**VALIDATED (2026-12-07)** — implementation complète, tests backend/UI/E2E verts, `make test` vert.

## What was implemented

### Backend (read-only admin projections only)
- `core/src/orbit/core/api/models.py`
  - Added capability catalog/detail projection models: `CapabilityProviderModel`, `CapabilityAvailabilityModel`, `CapabilityAccessModel`, `CapabilityConsumerModel`, `AdminCapabilityCatalogItem`, `AdminCapabilityCatalogResponse`, `CapabilityDetailModel`.
  - No auth/registry mutation models added.
- `core/src/orbit/core/api/service.py`
  - Added read-only projections over existing registries (no registry/auth engine changes):
    - `list_capabilities(kind/provider/query)` → catalog items with provider state/name, availability reason/timestamp, grants active count, pending request count.
    - `get_capability_detail(ref)` → detail including consumers in 3 states (`granted`, `not_authorized`, `request_pending`) with request reason/id/date and grant info, plus contract schemas (`input_schema`/`output_schema`) when present.
  - Availability is derived from provider lifecycle/registry state (CUI-704 / arch. 11 §6): active+available => available; paused/stopping/uninstalled/absent/other => unavailable/withdrawn with reason.
  - Discovery-only surface; no decision/mutation endpoints added.
- `core/src/orbit/core/api/routes.py`
  - Added admin read endpoints (auth-protected, same as existing admin API):
    - `GET /api/core/capabilities` (filters: `kind`, `provider`, `q`)
    - `GET /api/core/capabilities/{capability_ref:path}` (detail)

### UI (`/capabilities`)
- `ui/src/types/core-api.ts`: added typed models for capability catalog/detail projections.
- `ui/src/services/core-api.ts`: added `listCapabilities()` and `getCapability()`.
- `ui/src/services/capabilities.ts`: pure projection/filter helpers (no auth logic). Includes availability/status mapping and pending counters.
- `ui/src/composables/useCapabilities.ts`: page controller; loads catalog + pending requests, opens detail, refreshes after decision, updates sidebar pending badge (`navigation.setPendingPermissionRequests`) for CUI-304 coherence.
- `ui/src/components/capabilities/CapabilitiesPage.vue`
  - Header + description (discovery != authorization), search, type/provider/authorization filters.
  - Tabs: Toutes / Autorisées / En demande with pending counter.
  - Table columns: Référence (mono, copyable `DsRefDisplay`), Type, Fournisseur (link `/plugins/{id}`), Disponibilité (`DsStatusIndicator` + tooltip with reason/timestamp), Accès `grants/demandeurs` (tooltip), action Détails.
  - One row per capability major ref (backend identity) with canonical ref including `@major` (CUI-705).
  - Alphabetical default sort (controller) + pagination (page size control + previous/next).
  - Empty states: no capabilities, no match (reset filters), no pending requests.
  - Pending tab shows requests (consumer, capability, reason, date) and **Accorder** / **Refuser** actions.
  - Decisions reuse the existing 05-04 `GrantModal` + `grantAccessRequest`/`rejectAccessRequest` Core endpoints (no local auth logic). On success refreshes data and shows toast; on failure shows explicit error toast and keeps request pending.
- `ui/src/components/capabilities/CapabilityDetailPanel.vue`
  - Side panel detail: provider + link `/plugins/{id}`, availability/status + reason + timestamp (CUI-704), consumers in 3 states (`granted` / `not_authorized` / `request_pending`) with reason, contract section (input/output JSON) with partial/missing fallback (ERR-003), required-permissions note (Core evaluates per invocation), actions **Voir l'audit** (`/permissions?tab=audit`) and **Voir le fournisseur**.
  - Pending consumer row exposes **Accorder** / **Refuser** actions that reuse the 05-04 decision flow.
- `ui/src/components/pages/RouteView.vue`: mounts `CapabilitiesPage` for `/capabilities` and `/capabilities/:ref` (passes `initialRef` for deep-link open detail).
- `ui/src/i18n/en.ts`: added capabilities strings (including discovery/empty/decision labels).

### Tests
- Backend unit tests: `tests/unit/test_admin_api_capabilities.py` (5 tests)
  - catalog projection includes provider/access counts/availability
  - kind/query filters
  - detail includes consumers in 3 states + contract schemas + pending request reason/id
  - unknown ref => NotFoundError, malformed ref => validation error
- Frontend unit tests: `ui/tests/capabilities-page.spec.ts` (9 tests)
  - catalogue render, tabs/counters, search, type/provider/authorization filters, reset
  - pending tab: grant **and** reject decisions via the existing modal
  - network failure keeps request pending (no double decision)
  - loading, error + retry, deep-link opens detail
  - detail panel: consumers in 3 states, availability (Unavailable + reason), partial contract fallback
  - sidebar pending badge (CUI-304) updated from controller
- E2E (real Core + Vite + Chromium harness): `tests/e2e/test_capabilities_page.py`
  - fixture plugin `tests/fixtures/cap_provider/` copied into the plugins dir before boot; it exposes a real `tool:cap-provider:echo@1` capability via `ctx.capabilities.expose(...)`.
  - nominal journey: real capability listed, search, Type filter (tool → mcp empty state → reset), discovery != authorization visible, detail panel (provider/availability/contract/actions), cross-link to `/plugins/cap-provider`.

## Acceptance criteria mapping

- AC1 `/capabilities` accessible via navigation and direct URL: route mounted in `RouteView.vue`; E2E navigates directly to `/capabilities`. **PASS (E2E).**
- AC2 Table lists all capabilities with discovery/authorization states: catalogue + access `grants/pending` column. **PASS (backend unit + UI unit + E2E).**
- AC3 Filters (search, type, provider, authorization) work: implemented and covered by UI unit tests (comboboxes) + E2E (search/type/reset). **PASS.**
- AC4 Detail panel shows all required info (CUI-701..705): provider, availability, consumers 3 states, contract, permissions, actions. **PASS (UI unit + backend detail test + E2E).**
- AC5 Pending tab lists access requests with working decision action: Accorder and Refuser both wired to 05-04 endpoints. **PASS (UI unit tests for grant and reject).**
- AC6 Discovery != authorization always visible (CUI-104/CUI-701): page description + access column + permissions note. **PASS (UI unit + E2E assertion).**
- AC7 Cross-links to plugins work: provider link and consumer links; E2E clicks **View provider** and reaches `/plugins/cap-provider`. **PASS (E2E).**
- AC8 Loading/empty/error states conform to DS: skeletons, 3 empty variants, `DsErrorState` + retry. **PASS (UI unit tests).**
- AC9 WCAG 2.2 AA: semantic headings, labelled controls (`DsSearchInput`, `DsSelect`, table label), `DsSidePanel` focus handling. **PASS (design-system controls + a11y-oriented component tests).**
- AC10 No documentation modified, no business logic in UI: decisions stay in Core endpoints; `documentation/` untouched; `DsTable.vue` (04-02) untouched. **PASS (git status inspection).**

## Commands run / results

- `uv run pytest tests/unit/test_admin_api_capabilities.py -q` → **5 passed**.
- `uv run pytest tests/e2e/test_capabilities_page.py -q` → **1 passed** (real stack, fixture plugin active).
- `cd ui && npx vitest run tests/capabilities-page.spec.ts` → **9 passed**.
- `cd ui && npm run test` → **265 passed (29 files)**.
- `cd ui && npm run typecheck` → **PASS**.
- `cd ui && npm run lint` → **PASS**.
- `make test` (ruff check + ruff format --check + mypy + pytest) → **1101 passed in 324.50s**.

## Files changed (04-09 scope)

- `core/src/orbit/core/api/models.py`
- `core/src/orbit/core/api/routes.py`
- `core/src/orbit/core/api/service.py`
- `core/src/orbit/core/app.py` (route registration, shared with 05-04)
- `ui/src/components/capabilities/CapabilitiesPage.vue` (new)
- `ui/src/components/capabilities/CapabilityDetailPanel.vue` (new)
- `ui/src/components/pages/RouteView.vue`
- `ui/src/composables/useCapabilities.ts` (new)
- `ui/src/i18n/en.ts`
- `ui/src/services/capabilities.ts` (new)
- `ui/src/services/core-api.ts`
- `ui/src/types/core-api.ts`
- `tests/unit/test_admin_api_capabilities.py` (new)
- `ui/tests/capabilities-page.spec.ts` (new)
- `tests/e2e/test_capabilities_page.py` (new)
- `tests/fixtures/cap_provider/{orbit.plugin.yaml,plugin.py}` (new)
- `prompts/reports/04-09-capabilities-page-report.md` (this report)

## Notes / risks

- `GET /api/core/permissions/capabilities` (existing modal inventory) was left intact; the new catalogue uses `GET /api/core/capabilities` to avoid breaking 05-04.
- Pagination is a simple pager (page size + prev/next); `DsTable` remains the single table renderer and data is bounded by the Core inventory. Full virtualization for >200 rows can be revisited in phase 10 if monitoring introduces high-volume tables.
- Provider filter is single-select (upstream `DsSelect`), whereas the prompt mentions multi-select. Functionally the filter satisfies AC3; multi-select would require a new DS control (out of 04-09 scope, and 04-02 components must not be modified).
- The E2E harness now boots a capability-bearing fixture plugin, so the nominal path is verified against real registry data rather than a mocked projection.
- `tests/integration/test_plugin_manager_integration.py::TestFacadeGuarding::test_facade_timeout_is_reported_and_never_cancels_the_transition` was flaky in an earlier run; it passed in the final `make test`.
- No auth engine/registry internals modified; no 04-02 DS component modified; no docs/prompts source docs modified.
