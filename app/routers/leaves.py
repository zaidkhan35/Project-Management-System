from datetime import date

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Path,
    Query,
    Response,
)
from sqlalchemy.orm import Session

from app.dependencies import get_current_user, require_manager
from app.schemas.leaves import (
    LeaveCreate,
    LeaveDecision,
    LeaveEmailCreate,
    LeaveExtensionRequest,
    LeavePrivateOut,
    LeavePublicOut,
)
from app.services import leaves as leave_service
from database import get_db
from model import LeaveStatus, User


router = APIRouter(
    prefix="/leaves",
    tags=["Leave Requests"],
)


# ============================================================
# WRITE REQUEST HEADER
# Required for all write operations in this router.
# ============================================================

def require_write_header(
    x_requested_with: str = Header(default=""),
) -> None:
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
            headers={"Cache-Control": "no-store"},
        )


# ============================================================
# EMPLOYEE REQUESTS LEAVE
# Employee identity comes from the session.
# ============================================================

@router.post(
    "",
    response_model=LeavePrivateOut,
    status_code=201,
    dependencies=[Depends(require_write_header)],
)
def create_leave_request(
    data: LeaveCreate,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = leave_service.create_leave_request(
        db=db,
        data=data,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# MANAGER RECORDS AN EMAILED REQUEST
# Creates a pending request, not an approved one.
# ============================================================

@router.post(
    "/email",
    response_model=LeavePrivateOut,
    status_code=201,
    dependencies=[Depends(require_write_header)],
)
def create_email_leave_request(
    data: LeaveEmailCreate,
    response: Response,
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = leave_service.create_email_leave_request(
        db=db,
        data=data,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# PRIVATE LEAVE LIST
# Employees see their own requests.
# Managers can see all requests or filter by employee.
# ============================================================

@router.get(
    "",
    response_model=list[LeavePrivateOut],
)
def list_leave_requests(
    response: Response,
    user_id: int | None = Query(default=None, gt=0),
    leave_status: LeaveStatus | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = leave_service.list_leave_requests(
        db=db,
        current_user=current_user,
        user_id=user_id,
        leave_status=leave_status,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# COLLEAGUE-VISIBLE APPROVED LEAVE
# Requires a date and excludes private reasons.
# ============================================================

@router.get(
    "/on-date",
    response_model=list[LeavePublicOut],
)
def list_approved_leaves_on_date(
    response: Response,
    on_date: date = Query(...),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = leave_service.list_approved_leaves_on_date(
        db=db,
        current_user=current_user,
        on_date=on_date,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# MANAGER APPROVES OR REJECTS A REQUEST
# ============================================================

@router.patch(
    "/{leave_id}/decision",
    response_model=LeavePrivateOut,
    dependencies=[Depends(require_write_header)],
)
def decide_leave_request(
    data: LeaveDecision,
    response: Response,
    leave_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = leave_service.decide_leave_request(
        db=db,
        leave_id=leave_id,
        data=data,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# CANCEL PENDING LEAVE
# Requires authentication and the write request header.
# ============================================================

@router.post(
    "/{leave_id}/cancel",
    response_model=LeavePrivateOut,
    dependencies=[Depends(require_write_header)],
)
def cancel_pending_leave_request(
    response: Response,
    leave_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = leave_service.cancel_pending_leave_request(
        db=db,
        leave_id=leave_id,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# MANAGER EXTENDS APPROVED LEAVE
#
# Updates the leave end date and eligible coverage return dates.
# The service performs validation and saves changes together.
# ============================================================

@router.patch(
    "/{leave_id}/extend",
    response_model=LeavePrivateOut,
    dependencies=[Depends(require_write_header)],
)
def extend_leave_request(
    data: LeaveExtensionRequest,
    response: Response,
    leave_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = leave_service.extend_leave_request(
        db=db,
        leave_id=leave_id,
        data=data,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result