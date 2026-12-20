"""
test_security.py — Unit tests for security utilities.
"""
import pytest
from app.utils.security import (
    sanitize_input,
    redact_sensitive,
    hash_password,
    verify_password,
    validate_url,
    sanitize_filename,
    default_validator,
)


class TestSanitizeInput:
    def test_truncates_long_input(self):
        text = "a" * 5000
        result = sanitize_input(text, max_length=4096)
        assert len(result) == 4096

    def test_removes_null_bytes(self):
        text = "hello\x00world"
        result = sanitize_input(text)
        assert "\x00" not in result

    def test_escapes_html_by_default(self):
        result = sanitize_input("<script>alert('xss')</script>")
        assert "&lt;script&gt;" in result
        assert "<script>" not in result

    def test_strips_whitespace(self):
        result = sanitize_input("  hello  ")
        assert result == "hello"

    def test_empty_input(self):
        assert sanitize_input("") == ""
        assert sanitize_input(None) == ""


class TestRedactSensitive:
    def test_redacts_credit_card(self):
        text = "Card: 4242424242424242"
        result = redact_sensitive(text)
        assert "4242424242424242" not in result
        assert "[REDACTED]" in result or "*" in result

    def test_redacts_passwords(self):
        text = "password=supersecret"
        result = redact_sensitive(text)
        assert "supersecret" not in result

    def test_safe_text_unchanged(self):
        text = "hello world"
        result = redact_sensitive(text)
        assert result == "hello world"


class TestPasswordHashing:
    def test_hash_and_verify(self):
        password = "testpassword123"
        pw_hash, salt = hash_password(password)

        assert verify_password(password, pw_hash, salt)
        assert not verify_password("wrongpassword", pw_hash, salt)

    def test_different_salts(self):
        h1, s1 = hash_password("same")
        h2, s2 = hash_password("same")
        assert h1 != h2  # Different salts produce different hashes
        assert s1 != s2

    def test_verify_with_correct_salt(self):
        password = "mysecretpw"
        pw_hash, salt = hash_password(password, "fixedsalt")
        assert verify_password(password, pw_hash, salt)


class TestValidateUrl:
    def test_valid_https(self):
        assert validate_url("https://example.com")
        assert validate_url("http://example.com")

    def test_invalid_scheme(self):
        assert not validate_url("ftp://example.com")
        assert not validate_url("file:///etc/passwd")

    def test_no_netloc(self):
        assert not validate_url("https://")

    def test_custom_allowed_schemes(self):
        # «data:» و مشابه‌ها هیچ netloc ندارند و هرگز نباید معتبر شمرده شوند
        assert not validate_url("data:text/html;base64,hi", ["data"])
        # اسکیم دلخواه فقط وقتی مجاز است که میزبان واقعی داشته باشد
        assert validate_url("tg://resolve?domain=shop", ["tg"])


class TestSanitizeFilename:
    def test_removes_path_traversal(self):
        result = sanitize_filename("../../etc/passwd")
        assert ".." not in result

    def test_removes_control_chars(self):
        result = sanitize_filename("test\x00\x01file.txt")
        assert "\x00" not in result

    def test_truncates(self):
        result = sanitize_filename("a" * 500)
        assert len(result) <= 255


class TestInputValidator:
    def test_not_empty(self):
        valid, msg = default_validator.validate("hello", ["not_empty"])
        assert valid
        valid, msg = default_validator.validate("   ", ["not_empty"])
        assert not valid

    def test_no_sql_keywords(self):
        valid, msg = default_validator.validate("SELECT * FROM users", ["no_sql"])
        assert not valid

    def test_no_xss(self):
        valid, msg = default_validator.validate("<script>alert(1)</script>", ["no_xss"])
        assert not valid

    def test_safe_input_passes(self):
        valid, msg = default_validator.validate("hello world", ["no_sql", "no_xss"])
        assert valid