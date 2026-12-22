import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import get_engine, get_session_factory  # noqa: E402
from app.models import User  # noqa: E402


def main() -> int:
    email = os.environ.get("SEED_ADMIN_EMAIL")
    password = os.environ.get("SEED_ADMIN_PASSWORD")
    if not email or not password:
        print("set SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD")
        return 2
    if len(password) < 12:
        print("SEED_ADMIN_PASSWORD must be at least 12 characters")
        return 2

    Base.metadata.create_all(get_engine())
    session = get_session_factory()()
    existing = session.scalar(select(User).where(User.email == email.lower()))
    if existing is not None:
        print(f"{email} already exists")
        return 0
    session.add(
        User(
            email=email.lower(),
            password_hash=hash_password(password),
            role="ADMIN",
            is_active=True,
        )
    )
    session.commit()
    print(f"created admin {email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
