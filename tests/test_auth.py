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
