from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.dependencies import require_manager
from app.services.invitation_history import list_account_invitations
from database import get_db
from model import User
from schemas import InvitationOut


router = APIRouter(
    prefix="/users",
    tags=["Account Invitations"],
)


# ============================================================
# MANAGER VIEWS INVITATION HISTORY
#
# No write-request header is required for this read operation.
# ============================================================

@router.get(
    "/{user_id}/invitations",
    response_model=list[InvitationOut],
)
def list_account_invitations_endpoint(
    response: Response,
    user_id: int = Path(gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = list_account_invitations(
        db=db,
        user_id=user_id,
        current_manager=current_manager,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result