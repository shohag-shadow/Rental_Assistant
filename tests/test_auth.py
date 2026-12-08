import jwt
import pytest

from api.auth.security import (
    ALGORITHM,
    REFRESH_SECRET_KEY,
    SECRET_KEY,
    create_token_pair,
    password_hash,
)


def test_token_pair_has_distinct_typed_tokens():
    pair = create_token_pair("alice")

    access = jwt.decode(pair.access_token, SECRET_KEY, algorithms=[ALGORITHM])
    refresh = jwt.decode(pair.refresh_token, REFRESH_SECRET_KEY, algorithms=[ALGORITHM])

    assert access["sub"] == refresh["sub"] == "alice"
    assert access["type"] == "access"
    assert refresh["type"] == "refresh"
    assert access["exp"] != refresh["exp"]


def test_access_token_is_not_valid_as_refresh_token():
    pair = create_token_pair("alice")
    with pytest.raises(jwt.InvalidTokenError):
        jwt.decode(pair.access_token, REFRESH_SECRET_KEY, algorithms=[ALGORITHM])


def test_password_hash_round_trip():
    hashed = password_hash.hash("correct horse battery staple")
    assert password_hash.verify("correct horse battery staple", hashed)
    assert not password_hash.verify("wrong password", hashed)
