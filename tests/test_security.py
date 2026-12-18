import uuid

from cms.security import create_access_token, decode_access_token, hash_password, verify_password

SECRET = "s" * 32


def test_password_round_trip() -> None:
    hashed = hash_password("a long passphrase")
    assert hashed.startswith("$argon2id$")
    assert verify_password("a long passphrase", hashed)
    assert not verify_password("wrong", hashed)


def test_unknown_user_never_verifies() -> None:
    assert not verify_password("anything", None)


def test_token_round_trip() -> None:
    user_id = uuid.uuid4()
    assert decode_access_token(create_access_token(user_id, SECRET, 5), SECRET) == user_id


def test_rejects_expired_tampered_and_foreign_tokens() -> None:
    user_id = uuid.uuid4()
    expired = create_access_token(user_id, SECRET, -1)
    token = create_access_token(user_id, SECRET, 5)
    assert decode_access_token(expired, SECRET) is None
    assert decode_access_token(token[:-2] + "xx", SECRET) is None
    assert decode_access_token(token, "o" * 32) is None
    assert decode_access_token("not-a-jwt", SECRET) is None
