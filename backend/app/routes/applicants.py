from fastapi import APIRouter, HTTPException, status, Depends, Query, Body
from typing import List, Optional
from app.models.applicant import ApplicantResponse, ApplicantCreate, ApplicantUpdate, StatusUpdateRequest
from app.models.user import UserRole
from app.core.security import TokenData
from app.core.supabase_client import db
from app.utils.dependencies import get_current_user, require_role, get_authenticated_user

router = APIRouter(prefix="/api/applicants", tags=["applicants"])



@router.post("/", response_model=ApplicantResponse, status_code=201)
async def create_applicant(
    applicant: ApplicantCreate = Body(...),
    current_user: TokenData = Depends(require_role("RSP", "ADMIN")),
):
    """
    Create a new applicant (RSP/ADMIN only).
    
    CRITICAL: Handles Supabase NOT NULL constraints by providing safe defaults.
    If this breaks, check Supabase table schema for new NOT NULL columns.
    """
    try:
        client = db.get_service_client()
        insert_data = applicant.model_dump()
        
        # Handle NOT NULL columns in Supabase by providing defaults for empty/null values
        # CRITICAL: These fields have NOT NULL constraints in the database schema.
        # If applicant submission fails with "null value in column" errors, add the missing field here.
        # Column name -> default value to use when field is empty/null
        not_null_fields = {
            'address': 'Not provided',
            'contact_number': 'N/A',
            'middle_name': '',
            'item_number': 'UNASSIGNED',
            'office': 'Unassigned',
            'employee_id': '',
            'current_position': '',
            'current_department': '',
            'current_division': '',
            'employee_username': '',
        }
        
        # Apply defaults for missing NOT NULL fields
        for field, default_value in not_null_fields.items():
            if not insert_data.get(field):
                insert_data[field] = default_value
        
        # SPECIAL: Gender has a CHECK constraint - omit if not provided
        # Gender CHECK constraint only allows specific values. If missing, omit the field.
        if not insert_data.get('gender'):
            insert_data.pop('gender', None)
        
        response = client.table("applicants").insert(insert_data).execute()
        
        # Better error handling
        if hasattr(response, 'error') and response.error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create applicant record.",
            )
        
        if not response.data or len(response.data) == 0:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create applicant record.",
            )
        
        created_applicant = response.data[0]
        return created_applicant
        
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create applicant record.",
        )



@router.get("/", response_model=List[ApplicantResponse])
async def list_applicants(
    skip: Optional[int] = Query(0, ge=0),
    limit: Optional[int] = Query(1000, ge=1, le=10000),
    current_user: TokenData = Depends(require_role("RSP", "ADMIN")),
):
    """
    List applicants (RSP/ADMIN only).
    """
    try:
        try:
            client = db.get_client()
        except Exception:
            return []

        # Defensive: handle skip/limit as int, fallback to defaults if invalid
        try:
            skip_val = int(skip) if skip is not None else 0
        except Exception:
            skip_val = 0
        try:
            limit_val = int(limit) if limit is not None else 1000
        except Exception:
            limit_val = 1000

        query = client.table("applicants").select("*")

        # Apply pagination
        response = query.range(skip_val, skip_val + limit_val - 1).execute()
        return response.data or []

    except Exception:
        return []


@router.get("/{applicant_id}", response_model=ApplicantResponse)
async def get_applicant(
    applicant_id: str,
    current_user: TokenData = Depends(get_current_user),
):
    """
    Get a specific applicant with access control.
    Access granted if:
    - User is ADMIN/PM/RSP/LND
    - User is INTERVIEWER assigned to this applicant
    - User is the APPLICANT themselves
    """
    try:
        client = db.get_client()
        response = client.table("applicants").select("*").eq("id", applicant_id).execute()

        if not response.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Applicant not found",
            )

        applicant = response.data[0]

        # Check access permissions
        if current_user.role == "APPLICANT" and applicant["email"] != current_user.email:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only view your own profile",
            )

        return applicant

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch applicant.",
        )


@router.put("/{applicant_id}", response_model=ApplicantResponse)
async def update_applicant(
    applicant_id: str,
    update_data: ApplicantUpdate,
    current_user: TokenData = Depends(require_role("ADMIN", "PM", "RSP", "LND")),
):
    """
    Update an applicant (Admin only).
    Note: Applicants cannot update their own status or critical fields.
    """
    try:
        client = db.get_client()

        # Verify applicant exists
        existing = client.table("applicants").select("*").eq("id", applicant_id).execute()
        if not existing.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Applicant not found",
            )

        # Prepare update data (only non-null fields)
        update_dict = update_data.model_dump(exclude_unset=True)

        response = (
            client.table("applicants")
            .update(update_dict)
            .eq("id", applicant_id)
            .execute()
        )

        return response.data[0]

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update applicant.",
        )


@router.patch("/{applicant_id}/status", response_model=ApplicantResponse)
async def update_applicant_status(
    applicant_id: str,
    body: StatusUpdateRequest,
    current_user: TokenData = Depends(get_authenticated_user),
):
    """
    Update an applicant's evaluation status.
    Accepts both custom backend JWTs and Supabase JWTs so RSP portal users
    (who authenticate via Supabase Auth) can call this without a separate backend login.
    Uses the service-role client so the update bypasses RLS policies.

    Payload:
      - status: "shortlisted" | "qualified" | "disqualified" | "hired"
      - disqualification_reason: required when status == "disqualified"
    """
    if body.status == "disqualified" and not (body.disqualification_reason or "").strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="disqualification_reason is required when status is 'disqualified'.",
        )

    status_label_map = {
        "shortlisted": "Shortlisted",
        "qualified": "Recommended for Hiring",
        "disqualified": "Not Qualified",
        "hired": "Hired",
    }

    if body.status not in status_label_map:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid status '{body.status}'. Must be one of: {list(status_label_map.keys())}",
        )

    try:
        # Use service-role client so this update bypasses any RLS policies
        # that would block the anon/authenticated-user key from writing.
        client = db.get_service_client()

        existing = client.table("applicants").select("id").eq("id", applicant_id).execute()
        if not existing.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Applicant not found",
            )

        from datetime import datetime, timezone
        update_dict: dict = {
            "status": status_label_map[body.status],
            # Always bump updated_at so the tracker's real-time subscription fires.
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if body.status == "disqualified":
            update_dict["disqualification_reason"] = (body.disqualification_reason or "").strip()
        else:
            update_dict["disqualification_reason"] = None

        response = (
            client.table("applicants")
            .update(update_dict)
            .eq("id", applicant_id)
            .execute()
        )

        if not response.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Update returned no data — check service role key configuration.",
            )

        return response.data[0]

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update applicant status.",
        )
