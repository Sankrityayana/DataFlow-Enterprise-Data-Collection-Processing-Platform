from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.core.settings import get_settings


def test_password_is_hashed_not_stored():
    hashed = hash_password("correct horse battery")
    assert hashed != "correct horse battery"
    assert verify_password("correct horse battery", hashed)


def test_wrong_password_is_rejected():
    assert not verify_password("wrong", hash_password("right password here"))


def test_corrupted_hash_reads_as_wrong_password():
    # A truncated hash must not raise: login would become a 500 instead of a 401.
    assert not verify_password("anything", "not-a-hash")


def test_access_token_round_trip():
    token = create_access_token("8f0e0b1a-0000-0000-0000-000000000000", "ADMIN")
    payload = decode_access_token(token)
    assert payload["role"] == "ADMIN"
    assert payload["sub"] == "8f0e0b1a-0000-0000-0000-000000000000"


def test_expired_access_token_is_rejected():
    settings = get_settings()
    expired = jwt.encode(
        {"sub": "x", "role": "VIEWER", "exp": datetime.now(UTC) - timedelta(minutes=1)},
        settings.jwt_secret,
        algorithm="HS256",
    )
    assert decode_access_token(expired) is None


def test_token_signed_with_another_secret_is_rejected():
    forged = jwt.encode(
        {"sub": "x", "role": "ADMIN", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        "a-different-secret-that-is-long-enough",
        algorithm="HS256",
    )
    assert decode_access_token(forged) is None


def test_refresh_token_hash_is_stable_and_one_way():
    assert hash_refresh_token("abc") == hash_refresh_token("abc")
    assert hash_refresh_token("abc") != "abc"
    assert len(hash_refresh_token("abc")) == 64


@pytest.mark.parametrize("garbage", ["", "not.a.token", "a.b.c"])
def test_garbage_tokens_are_rejected(garbage):
    assert decode_access_token(garbage) is None
