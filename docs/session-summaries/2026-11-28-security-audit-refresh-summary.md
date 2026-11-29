---
title: Security audit refresh and remediation plan update (F22–F37)
date: 2026-11-28
status: Done
summary: Completed a full quick-profile security-audit run against upstream/main (ca43e25), refreshed read-only live Supabase advisor and catalog baselines, and updated 2026-10-16-security-remediation.md with 16 new findings (F22–F37) and progress deltas on F1–F21.
---

# Security audit refresh and remediation plan update (F22–F37)

## What shipped vs. planned

Completed a full `quick`-profile `security-audit` pass against `upstream/main` commit `ca43e25857a9f615f11c0c34041be90d9f9d9d4b` and updated [the security remediation plan](../plans/2026-10-16-security-remediation.md) (which remains `Draft` pending execution approval).

- **Audit bundle (`~/security-audit-skill/CICTrix-Project/run-1/`):** Ran all 6 phases (4 reconnaissance agents, 6 Wave 1 hunters across 11 coverage units, 1 final coverage critic recording 4 deferred surfaces, and 2 independent fresh verifiers). Consolidated 58 raw candidates into 56 unique fingerprints: 53 independently verified source-grounded `needs_validation` leads (target-controlled execution blocked by missing Windows OS sandbox controls) and 3 rigorously rejected non-boundary/hardening items (`CORSMiddleware`, missing framing headers, unwired `SettingsPage.tsx` stubs).
- **Read-only live Supabase baseline (`fyzdfgxaaowjzbjpwrii`, 2026-11-26):** Confirmed `rls_disabled_in_public` rose to 80 advisor lints / 81 catalog tables (79 with full anon CRUD), `anon_security_definer_function_executable` rose from 18 to 24, `function_search_path_mutable` rose from 44 to 45, `document_encryption_keys` (`default`) remains unrotated (MD5 matches `DEFAULT_PUBLIC_KEY_BASE64`), `office_role_assignments.account_password` remains `authenticated`-readable, `evaluations` has live `evaluator_id`/`comments` with RLS off, `employee_portal_accounts` holds 211 rows (0 with default passwords), `competency_assessment_runs.last_error` has 0 failed rows, and `exec_sql` does not exist in `pg_proc`.
- **Remediation plan update (`docs/plans/2026-10-16-security-remediation.md`):** Added F22–F37 (3 Critical, 8 High, 5 Medium), recorded partial progress on F1, F17, and F19 since October 27, updated Phases 1 and 4 with concrete remediation steps (including revoking `PUBLIC`/`anon` execute on all newly flagged RPCs, moving `GEMINI_API_KEY` to `x-goog-api-key`, removing dead HS256/queue default secrets, upgrading `supabase==2.4.2`, and fixing `.gitignore`/`.vercelignore`/CI/TLS script gaps), and regenerated `docs/plans/index.html`.

## Deviations and limits

- Host is Windows NT without OS-enforced sandboxing or POSIX `O_NOFOLLOW | O_NONBLOCK` flags; target-controlled code was not executed during `run-1`, and the official validators (`validate-findings.cjs` and `validate-coverage-ledger.cjs`) were invoked via their unmodified exported `preflightJsonText` and `validateDocument` APIs.
- No production data, rows, policies, or secrets were mutated; no emails, paid AI calls, or live HTTP probes were sent. Deployed Vercel env vars (`JWT_SECRET_KEY`, `QUEUE_DRAIN_SECRET`, `GEMINI_API_KEY`, `SMTP_*`) and GitHub Actions repository settings remain owner-observed deployment checks.
- Only planning documentation and the generated plans dashboard were modified in the repository; no application code or migrations were changed.

## Checks run

- `node validate-findings.cjs` (via unmodified exported `validateDocument`): `PASS: 56 findings valid`.
- `node validate-coverage-ledger.cjs` (via unmodified exported `preflightJsonText` + `validateDocument`): `PASS: 15 coverage units valid`.
- Read-only Supabase MCP `get_advisors(type="security")` and catalog-only `execute_sql` on `fyzdfgxaaowjzbjpwrii`: completed cleanly with 0 mutations.
- `powershell -NoProfile -ExecutionPolicy Bypass -File docs/plans/build-plans-index.ps1`: regenerated `docs/plans/index.html`.
- Secret hygiene check on edited markdown files: verified no raw JWTs, private keys, or credentials were written to the plan or summary.
