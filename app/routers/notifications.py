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

from app.dependencies import get_current_user
from app.schemas.notifications import (
    NotificationOut,
    NotificationUnreadCountOut,
)
from app.services.notifications import (
    count_my_unread_notifications,
    list_my_notifications,
    mark_my_notification_read,
)
from database import get_db
from model import User


router = APIRouter(
    prefix="/notifications",
    tags=["Notifications"],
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
# LIST MY NOTIFICATIONS
#
# Returns only the logged-in user's notifications.
# Reading the list does not mark notifications as read.
#
# Read-only: no write-request header is required.
# ============================================================

@router.get(
    "",
    response_model=list[NotificationOut],
)
def get_my_notifications(
    response: Response,
    unread_only: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = list_my_notifications(
        db=db,
        current_user=current_user,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result



# ============================================================
# MY UNREAD NOTIFICATION COUNT
# Read-only: no write-request header is required.
# ============================================================

@router.get(
    "/unread-count",
    response_model=NotificationUnreadCountOut,
)
def get_my_unread_notification_count(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = count_my_unread_notifications(
        db=db,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result



# ============================================================
# MARK ONE OF MY NOTIFICATIONS AS READ
# No request body is required.
# ============================================================

@router.patch(
    "/{notification_id}/read",
    response_model=NotificationOut,
    dependencies=[Depends(require_write_header)],
)
def mark_notification_read(
    response: Response,
    notification_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = mark_my_notification_read(
        db=db,
        notification_id=notification_id,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result

@router.patch("/read-all", response_model=NotificationUnreadCountOut, dependencies=[Depends(require_write_header)])
def mark_all_notifications_read(response: Response, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from datetime import datetime, timezone
    from sqlalchemy import update
    from sqlalchemy.exc import SQLAlchemyError
    from model import Notification
    try:
        db.execute(update(Notification).where(Notification.recipient_id == current_user.id, Notification.read_at.is_(None)).values(read_at=datetime.now(timezone.utc)))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Could not mark notifications as read. Please retry.")
    response.headers["Cache-Control"] = "no-store"
    return NotificationUnreadCountOut(unread_count=0)
