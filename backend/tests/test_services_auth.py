import pytest

from app.core.exceptions import ServiceError
from app.database.session import get_session_factory
from app.services import auth as auth_service


def test_revoke_tolerates_an_unknown_token():
    session = get_session_factory()()
    auth_service.revoke(session, "never-issued")
    session.close()


def test_rotate_rejects_an_unknown_token():
    session = get_session_factory()()
    with pytest.raises(ServiceError) as caught:
        auth_service.rotate(session, "never-issued")
    assert caught.value.code == "INVALID_REFRESH"
    session.close()
