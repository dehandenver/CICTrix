"""
IPCR competency matching — server-side Gemini call.

An HR admin sends an employee's job position plus a list of IPCR targets
(success indicators); Gemini maps each target to the LGU's 12 canonical
competencies with a confidence score and justification, and we persist the
matches to `ipcr_competency_matches` for the review queue.

The Gemini call lives here (not in the browser) so GEMINI_API_KEY never
reaches the client. Access follows the app's anon-open posture — the L&D Portal
that surfaces this is already access-gated; enforcement is app-layer.
"""

import json
import re

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional

from app.core.config import settings
from app.core.security import TokenData
from app.core.supabase_client import db
from app.utils.dependencies import require_role
from app.utils.gemini import GeminiAPIError, generate_content as gemini_generate_content
from app.prompts.competency_matching import (
    COMPETENCY_SET,
    OUTPUT_SCHEMA,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    build_user_message,
)

router = APIRouter(prefix="/api/competency-matching", tags=["competency-matching"])

MAX_TARGETS = 100
MAX_TARGET_CHARS = 1000


class CompetencyMatchRequest(BaseModel):
    job_position: str = Field(..., min_length=1, max_length=200)
    rating_period: Optional[str] = Field(default=None, max_length=100)
    targets: List[str] = Field(..., min_length=1, max_length=MAX_TARGETS)
    employee_id: Optional[str] = Field(default=None, max_length=100)
    # When true (default), the returned matches are written to
    # ipcr_competency_matches. Set false for a dry-run / preview.
    persist: bool = True
    created_by: Optional[str] = Field(default=None, max_length=200)

    @field_validator("targets")
    @classmethod
    def _validate_target_lengths(cls, value: List[str]) -> List[str]:
        for item in value:
            if len(item or "") > MAX_TARGET_CHARS:
                raise ValueError(f"Each target must be at most {MAX_TARGET_CHARS} characters.")
        return value


class MatchedCompetency(BaseModel):
    competency: str
    confidence: float
    justification: str


class TargetResult(BaseModel):
    target_text: str
    matched_competencies: List[MatchedCompetency]
    flag_for_review: bool


class CompetencyMatchResponse(BaseModel):
    employee_position: str
    rating_period: Optional[str]
    results: List[TargetResult]
    unmatched_targets: List[str]
    prompt_version: str
    model: str
    persisted: int


# Boilerplate lines that show up when IPCR text is copied out of a form: page
# markers, signature lines, bare separators. Stripped before the text reaches
# the model — noise in, noise out.
_BOILERPLATE = re.compile(
    r"^(page\s+\d+(\s+of\s+\d+)?|-{3,}|_{3,}|signature.*|rated by.*|reviewed by.*|approved by.*)$",
    re.IGNORECASE,
)


def _clean_targets(raw: List[str]) -> List[str]:
    cleaned: List[str] = []
    for t in raw:
        line = re.sub(r"\s+", " ", (t or "").strip())
        if not line or _BOILERPLATE.match(line):
            continue
        cleaned.append(line)
    return cleaned


def _extract_json(response) -> dict:
    """Extract JSON from a Gemini GenerateContentResponse."""
    return json.loads(response.text)


def _rows_from_result(req: CompetencyMatchRequest, model: str, parsed: dict) -> list[dict]:
    rows: list[dict] = []
    for result in parsed.get("results", []):
        target_text = result.get("target_text", "")
        flag = bool(result.get("flag_for_review", False))
        matches = result.get("matched_competencies", []) or []

        base = {
            "employee_id": req.employee_id,
            "employee_position": parsed.get("employee_position") or req.job_position,
            "rating_period": parsed.get("rating_period") or req.rating_period,
            "target_text": target_text,
            "flag_for_review": flag,
            "prompt_version": PROMPT_VERSION,
            "model": model,
            "created_by": req.created_by,
        }

        if not matches:
            # Unmatched target -> a single row with no competency.
            rows.append({**base, "competency": None, "confidence": None})
            continue

        for m in matches:
            competency = m.get("competency")
            # Defensive: the enum in the schema should already guarantee this,
            # but never persist a competency the app doesn't recognize.
            if competency not in COMPETENCY_SET:
                continue
            rows.append({
                **base,
                "competency": competency,
                "confidence": m.get("confidence"),
                "justification": m.get("justification"),
            })
    return rows


@router.post("/analyze", response_model=CompetencyMatchResponse)
async def analyze_targets(
    req: CompetencyMatchRequest,
    current_user: TokenData = Depends(require_role("PM", "LND", "ADMIN")),
):
    if not settings.GEMINI_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Competency matching is not configured.",
        )

    targets = _clean_targets(req.targets)
    if not targets:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No usable IPCR targets after cleanup.",
        )

    model = settings.GEMINI_MODEL

    try:
        response = gemini_generate_content(
            api_key=settings.GEMINI_API_KEY,
            model=model,
            system_instruction=SYSTEM_PROMPT,
            user_message=build_user_message(req.job_position, req.rating_period, targets),
            response_schema=OUTPUT_SCHEMA,
            temperature=0.2,
        )
    except GeminiAPIError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(e),
        ) from None
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Competency matching upstream error.",
        ) from None

    try:
        parsed = _extract_json(response)
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not parse the model response.",
        ) from None

    rows = _rows_from_result(req, model, parsed)
    persisted = 0
    if req.persist and rows:
        try:
            client_db = db.get_client()
            resp = client_db.table("ipcr_competency_matches").insert(rows).execute()
            persisted = len(resp.data or [])
        except Exception:  # noqa: BLE001
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Analysis succeeded but persisting matches failed.",
            ) from None

    return {
        "employee_position": parsed.get("employee_position") or req.job_position,
        "rating_period": parsed.get("rating_period") or req.rating_period,
        "results": parsed.get("results", []),
        "unmatched_targets": parsed.get("unmatched_targets", []),
        "prompt_version": PROMPT_VERSION,
        "model": model,
        "persisted": persisted,
    }
