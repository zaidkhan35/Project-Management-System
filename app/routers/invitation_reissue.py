from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Path,
    Response,
)
from sqlalchemy.orm import Session

from app.dependencies import require_manager
from app.schemas.invitation_reissue import InvitationReissueCreate
from app.services.invitation_reissue import (
    reissue_account_invitation,
)
from database import get_db
from model import User
from schemas import InvitationCreateOut


router = APIRouter(
    prefix="/users",
    tags=["Account Invitations"],
)


# ============================================================
# WRITE REQUEST HEADER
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
# MANAGER REISSUES AN INVITATION
#
# Creates a replacement invitation for an existing account.
# Previous unused invitations are revoked.
#
# A 201 response confirms invitation creation.
# Check email_delivery separately for the SMTP outcome.
# ============================================================

@router.post(
    "/{user_id}/invitations/reissue",
    response_model=InvitationCreateOut,
    status_code=201,
    dependencies=[Depends(require_write_header)],
)
def reissue_invitation_endpoint(
    data: InvitationReissueCreate,
    response: Response,
    user_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = reissue_account_invitation(
        db=db,
        user_id=user_id,
        expected_invitation_id=data.expected_invitation_id,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result