"""Tests for local session authentication helpers."""

from __future__ import annotations

from auth import hash_password, normalize_email, verify_password


def test_password_hash_is_salted_and_verifies() -> None:
    first_digest, first_salt = hash_password("correct horse battery staple")
    second_digest, second_salt = hash_password("correct horse battery staple")

    assert first_digest != second_digest
    assert first_salt != second_salt
    assert verify_password("correct horse battery staple", first_digest, first_salt)
    assert not verify_password("wrong password", first_digest, first_salt)


def test_email_normalization() -> None:
    assert normalize_email("  Teacher@University.EDU ") == "teacher@university.edu"


def test_persisted_auth_store_keeps_hashes_not_plaintext(monkeypatch, tmp_path) -> None:
    import auth

    store_path = tmp_path / "auth_users.json"
    monkeypatch.setattr(auth, "AUTH_STORE_PATH", store_path)
    digest, salt = auth.hash_password("correct horse battery staple")
    auth._save_persisted_users(
        {
            "teacher@university.edu": {
                "full_name": "Teacher",
                "email": "teacher@university.edu",
                "role": "Teacher",
                "password_digest": digest,
                "password_salt": salt,
            }
        }
    )

    loaded = auth._load_persisted_users()
    assert loaded["teacher@university.edu"]["password_digest"] == digest
    assert "correct horse battery staple" not in store_path.read_text(encoding="utf-8")
