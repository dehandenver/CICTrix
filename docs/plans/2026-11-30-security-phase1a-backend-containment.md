---
title: Security Phase 1A — backend containment and key-rotation unblock
date: 2026-11-30
status: In Progress
summary: Upgrade supabase-py off 2.4.2 to unblock sb_secret_ rotation, remove hardcoded JWT/queue secrets and dead HS256 auth bypass, move GEMINI_API_KEY to x-goog-api-key with sanitized errors, gate unauthenticated AI/email/applicant routes with frontend Bearer tokens, and add .vercelignore/.gitignore protections.
spec: docs/plans/2026-10-16-security-remediation.md
---

## Goal

Close the backend secret-leak, auth-bypass, and unauthenticated-endpoint findings (F1 prereq, F9, F16 backend, F20–F24, F28, F37) without breaking any active portal, so the project owner can immediately rotate Supabase API keys to `sb_publishable_` / `sb_secret_` and disable the leaked legacy `service_role` JWT.

## Approach

- Upgrade `supabase` in `requirements.txt` and `backend/requirements.txt` off `2.4.2` (which rejects `sb_secret_` keys) and drop unused `python-jose` and `passlib`.
- Remove the hardcoded `JWT_SECRET_KEY` fallback, dead `verify_token()` HS256 fast-path, `app_metadata` role fallback on failed/inactive `user_roles` lookups, and `db.get_service_client()` anon fallback. Preserve authenticated Interviewer access via active `public.raters` only when zero `user_roles` rows exist.
- Move `GEMINI_API_KEY` from query `params` to `headers={"x-goog-api-key": api_key}` in `backend/app/utils/gemini.py` and raise a sanitized `GeminiAPIError` (status code + correlation ID only).
- Remove `"cictrix-queue-drain-secret"` fallback on `POST /api/competency-assessment/queue/drain` (fail closed 503 when unset, `hmac.compare_digest`, `limit <= 10`).
- Extract `run_employee_competency_assessment()` for CLI/queue callers and require authenticated staff roles on `/api/competency-assessment/assess`, `/api/competency-matching/analyze`, `/api/email/send`, `GET /api/applicants/`, and `POST /api/applicants/`, removing PII debug prints and raw DB/SMTP exceptions.
- Pass Supabase Bearer tokens from `src/lib/email.ts`, `src/components/QualifiedApplicantsRSPPage.tsx`, and `src/lib/api/competencyMatching.ts`.
- Scrub the published static demo secret in `SYSTEM_DUPLICATION_GUIDE.md:120` and add `.vercelignore` + `.gitignore` coverage (`*.local.sql`, `backups/`, `.env.*`).

## Steps

1. Save this plan on `fix/security-phase1a-backend-containment`.
2. Upgrade `supabase` SDK and remove unused `python-jose` / `passlib` in root and backend `requirements.txt`.
3. Implement backend auth, secret-fallback removal, Gemini header + error sanitization, queue drain hardening, and route guards + payload bounds + PII log removal.
4. Update frontend callers (`email.ts`, `QualifiedApplicantsRSPPage.tsx`, `competencyMatching.ts`), `SYSTEM_DUPLICATION_GUIDE.md`, `.vercelignore`, and `.gitignore`.
5. Add backend security unit tests (`backend/test_phase1a_security.py`, updated `backend/test_competency_queue.py`) and frontend Bearer token tests (`src/lib/email.test.ts`).
6. Run Dockerized backend checks (verifying `pip install -r backend/requirements.txt`, `sb_secret_` `create_client`, and all hermetic backend suites inside Docker), plus frontend sanity (`npx tsc --noEmit`, `npm run lint`, `npm run build:verify`) and smoke/unit tests (`npx vitest run src`).

## Risks

- Upgrading `supabase` may change transitive `httpx` version constraints; verify clean install and test execution inside a fresh Python Docker container matching Vercel's runtime.
- Interviewers authenticated via Supabase Auth who are tracked in `public.raters` without a `user_roles` row need the zero-`user_roles`-row `raters` lookup in `get_authenticated_user` so `/api/email/send` continues working.

## Checks to run

- Docker container check (`python:3.11-slim`): install `backend/requirements.txt`, verify `create_client(..., "sb_secret_...")`, and run `test_phase1a_security.py`, `test_competency_queue.py`, `test_competency_assessment_math.py`, `test_external_hiring.py`, `test_promotional_hiring.py`.
- `npx tsc --noEmit`
- `npm run lint`
- `npm run build:verify`
- `npx vitest run src` (including smoke tests and `src/lib/email.test.ts`)
- `git check-ignore -v scripts/rotate-admin-credentials.local.sql backups/x backend/.env.staging`
