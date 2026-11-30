---
title: Security Phase 1A — backend containment and key-rotation unblock
date: 2026-11-30
status: Done
plan: docs/plans/2026-11-30-security-phase1a-backend-containment.md
summary: Upgraded supabase-py to 2.28.3 (unblocking sb_secret_ rotation), removed hardcoded JWT/queue secrets and dead HS256 auth bypass, moved GEMINI_API_KEY to x-goog-api-key with sanitized errors, gated unauthenticated AI/email/applicant routes with frontend Bearer tokens, and added .vercelignore/.gitignore protections. Verified in Docker (python:3.11-slim, 54/54 backend tests) plus frontend sanity and smoke suites (206 files, 1,891 tests).
---

# Security Phase 1A — backend containment and key-rotation unblock

## What shipped vs. planned

Implemented all items from [2026-11-30-security-phase1a-backend-containment.md](../plans/2026-11-30-security-phase1a-backend-containment.md) on branch `fix/security-phase1a-backend-containment` (branched from `upstream/main` `72031f0`):

- **SDK & dependencies (`requirements.txt`, `backend/requirements.txt`):** Upgraded `supabase==2.4.2` to `supabase==2.28.3`, bumped `httpx>=0.26.0,<0.29`, and removed unused `python-jose[cryptography]==3.3.0` and `passlib[bcrypt]==1.7.4`.
- **Auth & secrets (`backend/app/core/config.py`, `security.py`, `supabase_client.py`, `backend/app/routes/auth.py`, `backend/app/utils/dependencies.py`, `SYSTEM_DUPLICATION_GUIDE.md`):**
  - Removed the hardcoded `"cictrix-default-jwt-secret-key"` default, dead `verify_token()` / `create_access_token()` HS256 helpers, and the static demo secret at `SYSTEM_DUPLICATION_GUIDE.md:120`.
  - Pointed `get_current_user` directly at `get_authenticated_user` (Supabase Auth only), removed the `user.app_metadata` fallback on inactive/failed `user_roles` lookups (F16), and made `db.get_service_client()` raise `RuntimeError` when unconfigured.
  - Preserved authenticated Interviewer access by checking active `public.raters` only when `user_roles` lookup succeeds with zero rows for that user (inactive `user_roles` rows always fail closed).
- **Gemini header & error redaction (`backend/app/utils/gemini.py`, `competency_matching.py`, `competency_assessment.py`, `run_competency_queue.py`):** Moved `GEMINI_API_KEY` from query `params` to `headers={"x-goog-api-key": api_key}`, introduced sanitized `GeminiAPIError` (HTTP status + correlation ID only), and added a defensive `?key=` redactor in `run_competency_queue.py`.
- **Queue drain hardening (`backend/app/routes/competency_assessment.py`, `backend/test_competency_queue.py`):** Removed `"cictrix-queue-drain-secret"` fallback (fails closed with HTTP 503 when unset), switched to `hmac.compare_digest`, and capped `limit <= 10`.
- **Route guards, bounds & PII logs (`competency_assessment.py`, `competency_matching.py`, `email.py`, `applicants.py`, `src/lib/email.ts`, `src/components/QualifiedApplicantsRSPPage.tsx`, `src/lib/api/competencyMatching.ts`):**
  - Extracted `run_employee_competency_assessment()` so `run_competency_queue.py` runs outside HTTP DI; gated `/api/competency-assessment/assess` and `/api/competency-matching/analyze` to `PM`/`LND`/`ADMIN` with bounded inputs and `.is_("deleted_at", "null")` on `employees`.
  - Gated `POST /api/email/send` to authenticated staff/interviewers (`<= 50` recipients, `<= 50,000` body chars, CR/LF rejected in subject, sanitized SMTP errors) and `GET`/`POST /api/applicants/` to `RSP`/`ADMIN`, removing `[DEBUG]` PII prints and raw exception echoes.
  - Attached `Authorization: Bearer <token>` from `supabase.auth.getSession()` in `src/lib/email.ts`, `src/components/QualifiedApplicantsRSPPage.tsx`, and `src/lib/api/competencyMatching.ts`.
- **Hygiene (`.vercelignore`, `.gitignore`):** Added `.vercelignore` excluding `backend/.env*`, admin/migration/test scripts, `scratch`, `backups`, and `*.local.sql`; added `.env.*` (preserving `.env.example` / `backend/.env.example`), `*.local.sql`, and `backups/` to `.gitignore`.
- **Tests:** Added `backend/test_phase1a_security.py` (10 security regression tests), updated `backend/test_competency_queue.py`, and added `src/lib/email.test.ts` (2 tests).

## Checks run

- **Docker (`python:3.11-slim`):** `diff -u requirements.txt backend/requirements.txt` (0 diff); `pip install -r backend/requirements.txt`; verified `supabase==2.28.3`, `jose` absent, `passlib` absent, `create_client("https://example.supabase.co", "sb_secret_...")` succeeded, `api.index.app` loaded (16 routes); `python -m unittest -v test_phase1a_security test_competency_queue test_competency_assessment_math test_external_hiring test_promotional_hiring` → **54 tests passed (0 failed)**.
- **Sanity:** `npx tsc --noEmit` (0 errors), `npm run lint` (0 warnings), `npm run build:verify` (3,161 modules transformed).
- **Smoke & unit (`npx vitest run src --exclude "**/.worktrees/**" --exclude "**/.claude/worktrees/**"`):** **206 test files, 1,891 tests passed** (including all `src/test/*.smoke.test.tsx` suites and `src/lib/email.test.ts`).
- **Ignore rules:** `git check-ignore -v scripts/rotate-admin-credentials.local.sql backups/x backend/.env.staging` matched all three.

## Deviations and limits

- No live Supabase keys, Vercel env vars, or database policies were modified; key rotation (`sb_publishable_` / `sb_secret_`) and disabling legacy JWT keys remain owner dashboard actions immediately after PR 1A merges and deploys.
- `docs/plans/2026-11-30-security-phase1a-backend-containment.md` stays `In Progress` until the PR merges to `dehandenver/CICTrix:main`.
