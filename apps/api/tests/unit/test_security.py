from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
import pytest
from pydantic import ValidationError

from app import security
from app.common.ids import uuid7
from app.config import DEV_JWT_SECRET, Settings

SETTINGS = Settings(environment="test")


def test_password_hash_is_argon2id_and_verifies() -> None:
    hashed = security.hash_password("correct horse battery")
    assert hashed.startswith("$argon2id$")
    assert security.verify_password("correct horse battery", hashed)
    assert not security.verify_password("wrong password", hashed)
    assert not security.password_needs_rehash(hashed)


def test_the_same_password_hashes_differently_each_time() -> None:
    assert security.hash_password("same password!") != security.hash_password("same password!")


def test_unknown_account_never_verifies_but_still_does_the_work() -> None:
    assert not security.verify_password("anything", None)
    assert not security.verify_password("forge-dummy-password-for-timing", None)


def test_a_corrupt_hash_fails_closed() -> None:
    assert not security.verify_password("anything", "not-a-hash")


def test_access_token_round_trip() -> None:
    user, family = uuid7(), uuid7()
    token, ttl = security.create_access_token(user, family, SETTINGS)
    assert ttl == SETTINGS.access_token_ttl_s
    claims = security.decode_access_token(token, SETTINGS)
    assert (claims.user_id, claims.family_id) == (user, family)


def test_expired_access_token_is_rejected() -> None:
    past = datetime.now(UTC) - timedelta(hours=1)
    token, _ = security.create_access_token(uuid7(), uuid7(), SETTINGS, now=past)
    with pytest.raises(security.InvalidTokenError):
        security.decode_access_token(token, SETTINGS)


def test_token_signed_with_another_secret_is_rejected() -> None:
    other = Settings(environment="test", jwt_secret="x" * 40)
    token, _ = security.create_access_token(uuid7(), uuid7(), other)
    with pytest.raises(security.InvalidTokenError):
        security.decode_access_token(token, SETTINGS)


def test_unsigned_and_wrong_audience_tokens_are_rejected() -> None:
    now = datetime.now(UTC)
    claims = {"sub": str(uuid7()), "fam": str(uuid7()), "iat": now, "exp": now + timedelta(60)}
    unsigned = jwt.encode({**claims, "aud": "forge-api"}, key="", algorithm="none")
    wrong_aud = jwt.encode({**claims, "aud": "someone-else"}, SETTINGS.jwt_secret, "HS256")
    no_family = jwt.encode(
        {k: v for k, v in claims.items() if k != "fam"} | {"aud": "forge-api"},
        SETTINGS.jwt_secret,
        "HS256",
    )
    for token in (unsigned, wrong_aud, no_family, "garbage", ""):
        with pytest.raises(security.InvalidTokenError):
            security.decode_access_token(token, SETTINGS)


def test_refresh_tokens_are_random_and_only_the_hash_is_derivable() -> None:
    raw_a, hash_a = security.new_refresh_token()
    raw_b, hash_b = security.new_refresh_token()
    assert raw_a != raw_b and hash_a != hash_b
    assert len(raw_a) >= 60
    assert security.hash_refresh_token(raw_a) == hash_a
    assert raw_a not in hash_a


def test_uuid7_is_version_7_and_time_ordered() -> None:
    first, second = uuid7(), uuid7()
    assert isinstance(first, UUID) and first.version == 7
    assert (second.int >> 80) >= (first.int >> 80)
    assert len({uuid7() for _ in range(1000)}) == 1000


def test_deployed_environments_refuse_the_development_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret=DEV_JWT_SECRET)
    with pytest.raises(ValidationError):
        Settings(environment="staging")
    with pytest.raises(ValidationError):  # the dev S3 secret too
        Settings(environment="production", jwt_secret="s" * 48)
    good = Settings(environment="production", jwt_secret="s" * 48, s3_secret_key="k" * 40)
    assert good.jwt_secret == "s" * 48


def test_production_hides_the_api_docs(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import main

    prod = Settings(environment="production", jwt_secret="s" * 48, s3_secret_key="k" * 40)
    monkeypatch.setattr(main, "get_settings", lambda: prod)
    hidden = main.create_app()
    assert (hidden.docs_url, hidden.redoc_url, hidden.openapi_url) == (None, None, None)
    assert hidden.openapi()["paths"]  # the committed contract can still be generated
    monkeypatch.setattr(main, "get_settings", lambda: SETTINGS)
    assert main.create_app().openapi_url == "/openapi.json"


def test_short_secrets_are_refused_everywhere() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="local", jwt_secret="short")
