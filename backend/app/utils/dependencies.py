from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.core.security import TokenData

security = HTTPBearer()


def _escape_ilike_literal(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def get_authenticated_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> TokenData:
    """
    Verify a Supabase Auth JWT server-side via `auth.get_user(token)` and resolve
    the caller's active role from `public.user_roles` (or active `public.raters`
    only when no `user_roles` row exists for the user).

    Never accepts custom HS256 JWTs and never falls back to `user.app_metadata`
    when `user_roles` is inactive, missing, or fails to load.
    """
    token = credentials.credentials

    try:
        from app.core.supabase_client import db

        client = db.get_client()
        response = client.auth.get_user(token)
        if not response or not response.user:
            raise ValueError("Missing Supabase user")

        user = response.user
        service = db.get_service_client()

        role_rows = (
            service.table("user_roles")
            .select("role, is_active")
            .eq("user_id", str(user.id))
            .execute()
        ).data or []

        role = None
        if role_rows:
            active_rows = [r for r in role_rows if r.get("is_active") is True and r.get("role")]
            if active_rows:
                role = active_rows[0].get("role")
        else:
            # Interviewers sign in via Supabase Auth and may be tracked in
            # `public.raters` without a `user_roles` row. Only consult `raters`
            # when `user_roles` succeeded with zero rows (an inactive `user_roles`
            # row always fails closed above).
            normalized_email = (user.email or "").strip().lower()
            if normalized_email:
                rater_rows = (
                    service.table("raters")
                    .select("email, is_active")
                    .ilike("email", _escape_ilike_literal(normalized_email))
                    .execute()
                ).data or []
                is_active_rater = any(
                    r.get("is_active") is True
                    and str(r.get("email") or "").strip().lower() == normalized_email
                    for r in rater_rows
                )
                if is_active_rater:
                    role = "INTERVIEWER"

        if role:
            return TokenData(
                user_id=str(user.id),
                email=user.email or "",
                role=str(role).upper(),
            )
    except HTTPException:
        raise
    except Exception:
        pass

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    current_user: TokenData = Depends(get_authenticated_user),
) -> TokenData:
    """Resolve the verified Supabase Auth caller."""
    return current_user


async def get_current_user_id(current_user: TokenData = Depends(get_current_user)) -> str:
    return current_user.user_id


def require_role(*allowed_roles: str):
    """Dependency factory enforcing one of `allowed_roles` on a verified Supabase session."""
    async def role_checker(current_user: TokenData = Depends(get_authenticated_user)) -> TokenData:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"User does not have required role. Required: {allowed_roles}",
            )
        return current_user

    return role_checker
