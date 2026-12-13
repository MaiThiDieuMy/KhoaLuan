import pytest

from app.core.admin_auth import hash_password, verify_password


def test_admin_password_hash_round_trip_and_wrong_password() -> None:
    encoded = hash_password("a-strong-local-password")
    assert encoded.startswith("pbkdf2_sha256$")
    assert verify_password("a-strong-local-password", encoded)
    assert not verify_password("wrong-password", encoded)
    assert not verify_password("a-strong-local-password", "not-a-valid-hash")


def test_empty_admin_password_is_rejected() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        hash_password("")
