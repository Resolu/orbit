# 05-04 — Permissions UI report

## Status
- Proposed by the executing agent: **PARTIAL** — implementation + verification completed. Browser E2E added for the revoke path (UI -> Core next-eval denied + audit). Request-decision E2E not added (see limits) but proven by backend unit tests + component tests.
- **Orchestrator review (2026-12-05): VALIDATED.** The review closed the remaining §8 gap: 11 Vitest component tests + a real Playwright E2E (revoke from the UI → Core denies the next evaluation → audit contains `grant.revoked`). During review the earlier `DsTable` modification was **reverted** to respect §11 ("ne pas modifier les composants du design system de 04-02"); the grant detail is now opened from an explicit, keyboard-reachable **Details** button in the grants table. Full verification re-run green: `make test` 1095 passed, frontend 256 tests, typecheck/lint green.
- Residual (documented, non-blocking): the full browser E2E "pending request granted from the UI → plugin notified" was not automated; decision/journal/notification are proven by backend tests (`test_admin_api_access_requests.py`) and the UI wiring by component tests.

## Summary
- Audited existing 05-04 WIP (backend admin permission endpoints + UI permissions page/components/services/store wiring) and completed remaining gaps.
- Backend (Core admin API only, no authz engine/registry changes): permissions endpoints already present in WIP were reviewed; service/routes expose grants list/create/revoke, capabilities inventory, permission check (no-cache), and read-only audit (`core/src/orbit/core/api/routes.py`, `core/src/orbit/core/api/service.py`, `core/src/orbit/core/api/models.py`, wired in `core/src/orbit/core/app.py`).
- UI permissions surface: `/permissions` page with Grants/Pending requests/Audit tabs, filters/search/pagination, CUI-801 state renderings (suspended=offline+explanation, revoked=cancelled+timestamp, never removed), grant detail side panel with revoke confirmation naming consumer+capability and explicit immediate-effect notice (CUI-802), grant modal with consumer/capability/scope/consequences/DEC-V11 notice and dangerous-tool reinforced confirmation (CUI-803/CUI-604), request decision modal grant/reject (CUI-804), read-only audit tab (CUI-805) (`ui/src/components/permissions/*`, `ui/src/composables/usePermissions.ts`, `ui/src/services/permissions.ts`).
- Plugin detail: added Permissions tab (grants as consumer, pending requests first, revoke confirmation, decided requests, cross-links to `/permissions` and audit) per UI 05 §3.1 (`ui/src/components/plugins/PluginPermissionsTab.vue`, `PluginDetailPage.vue`).
- Sidebar/badge/realtime: pending access-requests badge sourced from GET reconciliation + live `core.access.request.*` WS events (DEC-T13, no replay) (`ui/src/components/AppShell.vue`, `ui/src/services/permission-events.ts`, `ui/src/stores/navigation.ts`).
- UI-EVOL-03 (VALIDATED) applied: view-permission masking via Core no-cache check endpoint (`GET /api/core/permissions/check`) cached in `view-permissions` store, invalidated on grant changes/reconnect; sidebar + command palette/search filter hide unsatisfied declared view permissions; direct plugin-view URL shows "Not authorized" screen (CUI-1702) while Core remains authority (CUI-1701). No feature-flag fallback.
- UI-EVOL-04 used: `DsRefDisplay` added to DS exports/gallery and used for capability/consumer/provider refs (mono, truncation/tooltip/copy/link). Fixed tooltip to show full value.
- Fixed 05-04 regressions found during verification: AppShell pending-request fetch typing, DsRefDisplay tooltip full value, missing i18n key `permissions.detail.grantedBy`, modal overlay hard-coded color (tokenized), plugin permissions tab unused vars, permissions page/modal exactOptionalPropertyTypes issues, plugin-detail tab test updated for new Permissions tab.

## Files created / modified

### Created (WIP present, audited/completed)
- `ui/src/components/permissions/PermissionsPage.vue`
- `ui/src/components/permissions/GrantDetailPanel.vue`
- `ui/src/components/permissions/GrantModal.vue`
- `ui/src/components/plugins/PluginPermissionsTab.vue`
- `ui/src/composables/usePermissions.ts`
- `ui/src/services/permission-events.ts`
- `ui/src/services/permissions.ts`
- `ui/src/stores/view-permissions.ts`
- `ui/src/components/ds/data/DsRefDisplay.vue`
- `tests/unit/test_admin_api_permissions_ui.py`

### Modified
- `core/src/orbit/core/api/models.py`
- `core/src/orbit/core/api/routes.py`
- `core/src/orbit/core/api/service.py`
- `core/src/orbit/core/app.py`
- `ui/src/components/AppShell.vue`
- `ui/src/components/ds/index.ts`
- `ui/src/components/pages/RouteView.vue`
- `ui/src/components/plugins/PluginDetailPage.vue`
- `ui/src/components/navigation/AppSidebar.vue`
- `ui/src/components/navigation/CommandPalette.vue` (uses navigation.isVisible already; no logic change required beyond store filter)
- `ui/src/i18n/en.ts`
- `ui/src/services/core-api.ts`
- `ui/src/services/search.ts`
- `ui/src/types/core-api.ts`
- `ui/src/types/navigation.ts`
- `ui/src/stores/navigation.ts`
- `ui/src/dev/ComponentGallery.vue` (DsRefDisplay showcase for gallery test/V-01 inventory)
- `ui/tests/plugin-detail.spec.ts` (updated expectation: Permissions tab now present per 05-04)

### Not modified (constraint)
- The 04-02 design-system table `ui/src/components/ds/tables/DsTable.vue`: the temporary modification made to open the detail by row click was reverted during orchestrator review; the detail now opens via the grants table **Details** button (accessible, no cross-phase component change).
- No files under `documentation/`
- No `prompts/README.md`, no prompt files
- No authorization engine/registry changes (`core/src/orbit/core/permissions/authorization.py`, manager/registries logic untouched)
- No git commit/push

## Components / surfaces concerned
- Backend admin endpoints: `/api/core/permissions/grants` (GET/POST), `/api/core/permissions/grants/{id}/revoke`, `/api/core/permissions/capabilities`, `/api/core/permissions/check`, `/api/core/permissions/audit` (+ existing requests endpoints used).
- UI page: `/permissions` (Grants / Pending requests / Audit tabs).
- UI plugin detail: Permissions tab.
- UI shell/nav: sidebar Permissions badge (pending requests), view-permission masking, not-authorized route for denied plugin view direct URL.
- DS/shared: `DsRefDisplay`.

## Tests executed and results
- `uv run pytest tests/unit/test_admin_api_permissions_ui.py -q` — **PASS** (13 passed).
- `uv run pytest tests/unit/test_admin_api_access_requests.py tests/unit/test_admin_api_plugins.py tests/unit/test_admin_api_auth.py -q` — **PASS** (50 passed).
- `uv run ruff check ...` on touched backend files — **PASS**.
- `cd ui && npm run lint` — **PASS**.
- `cd ui && npm run typecheck` — **PASS** (`vue-tsc --noEmit`).
- `cd ui && npm run test` — **PASS** (**28 files, 256 tests passed**). Added `ui/tests/permissions.spec.ts` (11 tests) covering 05-04 §8 component scenarios.
- `uv run pytest tests/e2e/test_permissions_ui.py -vv` — **PASS** (1 passed). Real Playwright/Chromium + real Core + Vite.
- `uv run pytest tests/e2e -q` — **PASS** (28 passed, 149.36s).
- `make test` (full lint+typecheck+pytest) — **PASS** (`1095 passed in 278.37s`, coverage total 88%). Re-run after orchestrator review (DsTable reverted, accessible Details action, spec typing fixed).
- Orchestrator re-run: `cd ui && npm run test` — **PASS** (28 files, 256 tests) ; `npm run typecheck` / `npm run lint` — **PASS** ; `uv run pytest tests/e2e/test_permissions_ui.py -q` — **PASS**.

## Acceptance criteria evidence
1. **AC1 (grants list/states/filters)** — `PermissionsPage.vue` renders grants table with state/kind/consumer/provider filters + search + pagination; uses `grantStateView` (`permissions.ts`) mapping active/suspended/revoked to running/offline/cancelled labels and explanations; suspended/revoked never removed. Backend list supports filters. Covered by `test_admin_api_permissions_ui.py` (list all states, filters) and `ui/tests/permissions.spec.ts` ("renders active/suspended/revoked..." and filter/pagination case).
2. **AC2 (revoke immediate, named confirmation)** — `GrantDetailPanel.vue` + `PluginPermissionsTab.vue` require confirmation naming consumer+capability and explicit "Takes effect immediately — next invocation will be denied"; action calls Core revoke endpoint. Backend immediate effect covered by `test_revoke_grant_is_immediate_and_visible_in_list` (next permission evaluation denies after revoke). UI confirm/name/immediate-effect covered by `ui/tests/permissions.spec.ts` and by real E2E `tests/e2e/test_permissions_ui.py` (Chromium): grant via admin API, revoke from `/permissions` UI, then Core `GET /permissions/check` returns `allowed=false` and audit contains `grant.revoked` for the grant id.
3. **AC3 (request grant/reject journalized + plugin notified)** — `GrantModal.vue`/`usePermissions.decideRequest` call grant/reject endpoints, update inline, toast; network failure keeps pending and no double grant (component test). Backend decision/journal/notification/idempotence covered by existing `tests/unit/test_admin_api_access_requests.py` (pass). A browser E2E for the full "grant request -> plugin notified" path was **not added** because it would require a running plugin fixture wiring request creation + in-plugin notification observation beyond the slice harness; the proof is therefore backend integration/unit + component tests (documented limitation).
4. **AC4 (audit read-only)** — Audit tab renders table from `GET /api/core/permissions/audit`; no mutation controls. Backend read-only/no mutation routes covered by `test_audit_is_read_only_and_filtered_to_authorization_domain`. UI read-only rendering covered by `ui/tests/permissions.spec.ts` audit case.
5. **AC5 (plugin detail permissions tab)** — `PluginPermissionsTab.vue` shows consumer grants, pending requests first, revoke confirmation, audit/permissions cross-links; mounted in `PluginDetailPage.vue`. Existing `ui/tests/plugin-detail.spec.ts` updated to expect Permissions tab.
6. **AC6 (sidebar pending badge + UI-EVOL-03 masking)** — `AppShell.vue` reconciles pending requests by GET then WS `core.access.request.*`; `AppSidebar.vue` displays badge. Component tests: `ui/tests/permissions.spec.ts` proves badge increments/decrements on request.created/decided events without reload (CUI-304) and RouteView shows "Not authorized" for denied direct plugin view URL (CUI-1702). View permissions store uses Core no-cache check endpoint (display-only, Core remains authority).
7. **AC7 (UI cannot produce Core-forbidden effect)** — UI has no local authz decisions; all mutations go through Core endpoints; Core enforces validation/state/refusal and checks. RouteView denial is display-only.

## V-01..V-37 checklist (targeted review)
- V-01 tokens/no hard-coded values: fixed modal backdrop hard-coded `rgb(...)` to tokenized `color-mix` overlay; token test passes.
- V-02/V-03/V-04 typography/spacing/radius: uses DS components/tokens/classes (`orbit-*` vars in scoped CSS).
- V-05..V-13 states/contrast/focus: uses DS components (DsButton/DsAlert/DsStatusIndicator/DsTable/DsEmptyState/DsErrorState/DsSkeleton/DsConfirmationDialog) which carry DS focus/semantics; no custom focus removal.
- V-14/V-15/V-16 semantic HTML/labels: tables have labels, filters/search inputs labeled, dialog uses DsConfirmationDialog role semantics, buttons labeled.
- V-17..V-20 keyboard/focus: modal has focusable controls and Escape/cancel path via buttons/backdrop; side panel uses DS component; tabs/buttons are native controls; the grant detail is opened from an explicit keyboard-reachable **Details** button (the shared `DsTable` from 04-02 was left untouched).
- V-21..V-24 loading/empty/error/success: all present (skeletons, empty states with CTA, error+retry, success toasts + inline update).
- V-25..V-28 data table patterns: DsTable with columns/priorities/mono where appropriate; pagination controls; empty/error states.
- V-29..V-31 confirmations/destructive: revoke uses DsConfirmationDialog (danger) with named consumer+capability and immediate effect text; dangerous tool requires typed capability ref (CUI-604/CONFIRM-002).
- V-32..V-34 i18n/plain text: user-facing strings routed through `en.ts` keys; plugin-provided refs/descriptions rendered as plain text (`DsRefDisplay`/text interpolation, no v-html).
- V-35..V-37 responsive/layout sanity: uses existing DS layout primitives (`DsSidePanel`, table scroll/pagination, compact filters). No dedicated visual snapshot captured in this run (risk).

## Risks / limitations
- **AC3 browser E2E not added**: granting a pending request from the UI end-to-end through "plugin notified" was not automated in Playwright because it requires a running plugin/fixture that both creates a request and exposes/observes in-plugin notification delivery (beyond the current slice harness). Proof is backend integration/unit (`tests/unit/test_admin_api_access_requests.py`, decision journalized + notification path) plus component tests (`ui/tests/permissions.spec.ts`, decision modal + inline update + failure keeps pending/no double grant).
- **AC2 browser E2E added and passing** (`tests/e2e/test_permissions_ui.py`): revoke from `/permissions` UI -> Core next `permissions/check` denies -> audit contains `grant.revoked`.
- UI-EVOL-03 evaluation uses Core check endpoint with `user` principal (v1 local model) and fail-open for display only on check errors; Core still enforces on real navigation/action (CUI-1701/1702).
- Capability `risk` is `null` in admin capability projection (v1, noted in code) so dangerous-tool reinforcement is UI-wired but only fully exercisable when risk metadata is surfaced; component test covers the dangerous-confirmation contract with a dangerous fixture.
- `npm run test` prints Vue warnings about DsProgress/props in gallery tests (pre-existing style warnings), but suite passes.

## Human decisions / follow-ups
- `make test` confirmed PASS by the orchestrator review (2026-12-05).
- Revoke-immediate browser E2E added and passing; a browser E2E for the request-decision branch remains an optional follow-up (backend + component proofs in place).
- Consider exposing tool risk metadata in admin capability projection when phase 06 provides it, to fully activate CUI-604 dangerous confirmation in real data.
- Confirm UX copy/i18n for any missing locales (only `en.ts` updated).
- UI-EVOL-03/04 are applied (VALIDATED in decisions journal); no deferred fallback remains.
