from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.envelope import success
from app.database.session import get_session

router = APIRouter(tags=["health"])


@router.get("/health")
def health(session: Session = Depends(get_session)) -> dict:
    try:
        session.execute(text("SELECT 1"))
        database = "reachable"
    except Exception:
        # A health check that raises is useless exactly when it is needed.
        database = "unreachable"
    return success(
        {"status": "ok" if database == "reachable" else "degraded", "database": database}
    )
