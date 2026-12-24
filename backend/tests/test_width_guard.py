import pytest

from app.database.session import get_session_factory
from app.models import User


def test_a_string_longer_than_its_column_is_refused():
    session = get_session_factory()()
    session.add(
        User(
            email="a" * 400 + "@example.com",
            password_hash="x",
            role="VIEWER",
            is_active=True,
        )
    )
    with pytest.raises(ValueError, match="users.email"):
        session.commit()
    session.rollback()
    session.close()


def test_a_string_that_fits_is_written():
    session = get_session_factory()()
    user = User(email="fits@example.com", password_hash="x", role="VIEWER", is_active=True)
    session.add(user)
    session.commit()
    assert session.get(User, user.id) is not None
    session.close()
