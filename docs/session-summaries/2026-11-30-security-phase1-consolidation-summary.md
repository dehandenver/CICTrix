---
title: Consolidate Phase 1 security remediation plan and close leaked-key removal plan
date: 2026-11-30
status: Done
plan: docs/plans/2026-10-16-security-remediation.md
summary: Merged the unmerged Nov 2/Nov 5 step-by-step Phase 1 containment plan into upstream/main's Nov 28 security remediation plan (preserving F1–F37), corrected caller assumptions against HEAD (72031f0), closed 2026-11-05-remove-leaked-key-files.md (PR #98), and regenerated docs/plans/index.html.
---

# Consolidate Phase 1 security remediation plan

## What shipped vs. planned

Consolidated the split security planning branches onto a fresh branch `docs/consolidate-security-phase1` from `upstream/main` (`72031f0`):

- **Unified Phase 1 checklist (`docs/plans/2026-10-16-security-remediation.md`):** Folded the detailed Phase 1.1–1.10 steps from unmerged `docs/security-remediation-phase1` and `docs/leaked-key-removal-done` into `upstream/main`'s Nov 28 F22–F37 refresh without colliding finding numbers (canonical **F1–F37** retained; Nov 2 F22–F25 cross-referenced). Organized Phase 1 into four non-breaking PR slices (`1A` backend secrets/auth/Gemini/SDK upgrade, `1B` safe RPC revocations + `/pm-demo` removal + queue cap, `1C` `keys.ts`/`raters` containment + `verify_employee_login` password-column stopgap, `1D` frontend containment + cherry-pick of `58bcbf2` Admin Settings fix) plus owner dashboard actions.
- **Caller and dependency verification against `72031f0`:**
  - Confirmed `Phase2RatingPanel` is mounted inside `OfficeAccountConsole.tsx:1190` (`/office/*`, currently `anon`), so `finalize_ipcr_surfaces(uuid)` stays `anon`-callable until Phase 3 rather than being revoked in Phase 1.
  - Confirmed `DEMO_ACCOUNT` connected-mode fallback (Nov 2 F24) was already closed by PR #110 (`src/lib/employeePortalData.ts:185`).
  - Confirmed remaining `select('*')` sites before Phase 1.5 password-column revokes: `src/lib/employeePortalData.ts:401`, `src/lib/api/officeDirectory.ts:166`, and `src/lib/api/supervisors.ts:62`.
  - Confirmed both root `requirements.txt` and `backend/requirements.txt` pin `supabase==2.4.2` and `python-jose[cryptography]==3.3.0`.
  - Re-checked `npm audit --omit=dev`: 0 critical, 3 high (`react-router`, `react-router-dom`, `ws`), 1 moderate (`dompurify`), all fixable.
- **Closed leaked-key removal plan:** Marked `docs/plans/2026-11-05-remove-leaked-key-files.md` `Done` and updated `docs/session-summaries/2026-11-05-remove-leaked-key-files-summary.md` with merged PR #98 (`cd71e17`) and production deployment details.
- **Regenerated dashboard:** Rebuilt `docs/plans/index.html` via `docs/plans/build-plans-index.ps1`.

The security remediation plan itself remains `Draft`; no application code, migrations, or live permissions were modified.

## Checks run

- Source grep verification on `72031f0` for RPC callers, `select('*')` sites, `/pm-demo`, `DEMO_ACCOUNT`, `/api/*` callers, and `requirements.txt` pins.
- `npm audit --omit=dev --json`: confirmed 4 fixable advisories (3 high, 1 moderate, 0 critical).
- `powershell -NoProfile -ExecutionPolicy Bypass -File docs/plans/build-plans-index.ps1`: regenerated `docs/plans/index.html`.
- Secret hygiene scan on all edited markdown files: verified 0 raw JWTs, private keys, or credentials.

## Deviations and limits

- Docs-only consolidation on branch `docs/consolidate-security-phase1`. Preserved unrelated pre-existing uncommitted local edits in the working tree without staging them.
- Pushed nothing; push and PR creation await owner confirmation.
