"""
security.py — Security utilities for input validation, sanitization, and redaction.
"""
import re
import html
import secrets
import hashlib
from typing import Optional, List, Pattern, Callable
from urllib.parse import urlparse

# Pre-compiled patterns for performance
SQL_INJECTION_PATTERNS: List[Pattern] = [
    re.compile(r"(?i)\b(union|select|insert|update|delete|drop|create|alter|exec|execute)\b"),
    re.compile(r"(?i)(--|;|\bOR\b\s+\d+\s*=\s*\d+)"),
    re.compile(r"(?i)(\bAND\b\s+\d+\s*=\s*\d+)"),
]

XSS_PATTERNS: List[Pattern] = [
    re.compile(r"<script[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL),
    re.compile(r"javascript:", re.IGNORECASE),
    re.compile(r"on\w+\s*=", re.IGNORECASE),
    re.compile(r"<iframe[^>]*>", re.IGNORECASE),
    re.compile(r"<object[^>]*>", re.IGNORECASE),
    re.compile(r"<embed[^>]*>", re.IGNORECASE),
]

SENSITIVE_PATTERNS: List[Pattern] = [
    re.compile(r"\b\d{16}\b"),  # Credit card
    re.compile(r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b"),  # Card with separators
    re.compile(r"(?i)(password|passwd|pwd)\s*[:=]\s*\S+"),
    re.compile(r"(?i)(api[_-]?key|token|secret)\s*[:=]\s*\S+"),
    re.compile(r"(?i)(authorization|bearer)\s+[A-Za-z0-9\-\._~+/]+=*"),
]

# Allowed HTML tags for safe content (if needed)
ALLOWED_TAGS = {"b", "i", "u", "strong", "em", "code", "pre", "a"}
ALLOWED_ATTRS = {"href", "title"}


def sanitize_input(
    text: str,
    max_length: int = 4096,
    allow_html: bool = False,
    strict: bool = False
) -> str:
    """
    Sanitize user input.
    
    Args:
        text: Input text
        max_length: Maximum allowed length
        allow_html: If True, allow safe HTML tags
        strict: If True, apply strict sanitization (remove all HTML)
    
    Returns:
        Sanitized text
    """
    if not text:
        return ""

    # Truncate
    text = text[:max_length]

    # Remove null bytes
    text = text.replace("\x00", "")

    if strict or not allow_html:
        # Escape all HTML
        text = html.escape(text)
    else:
        # Allow only safe tags (basic approach)
        # In production, use bleach library
        text = _strip_unsafe_html(text)

    # Check for SQL injection patterns (warn only, don't block)
    if _contains_sql_injection(text):
        # Log but don't block - parameterized queries handle this
        pass

    return text.strip()


def _strip_unsafe_html(text: str) -> str:
    """Remove unsafe HTML tags and attributes."""
    # Remove script tags and content
    for pattern in XSS_PATTERNS:
        text = pattern.sub("", text)

    # Remove event handlers
    text = re.sub(r'\s+on\w+\s*=\s*["\'][^"\']*["\']', "", text, flags=re.IGNORECASE)

    return text


def _contains_sql_injection(text: str) -> bool:
    """Check for potential SQL injection patterns."""
    for pattern in SQL_INJECTION_PATTERNS:
        if pattern.search(text):
            return True
    return False


def redact_sensitive(text: str) -> str:
    """
    Redact sensitive information from text for logging.
    Replaces passwords, tokens, credit cards, etc. with [REDACTED].
    """
    if not text:
        return ""

    redacted = text

    for pattern in SENSITIVE_PATTERNS:
        redacted = pattern.sub(lambda m: _redact_match(m.group(0)), redacted)

    return redacted


def _redact_match(match: str) -> str:
    """Create redacted version of matched sensitive data."""
    # Show first and last char for context
    if len(match) <= 4:
        return "[REDACTED]"
    return match[0] + "*" * (len(match) - 2) + match[-1]


def generate_token(length: int = 32) -> str:
    """Generate secure random token."""
    return secrets.token_urlsafe(length)


def hash_password(password: str, salt: Optional[str] = None) -> tuple[str, str]:
    """
    Hash password with salt using PBKDF2.
    Returns (hash, salt).
    """
    if salt is None:
        salt = secrets.token_hex(16)

    # Use PBKDF2 with SHA-256
    hash_obj = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100000  # iterations
    )

    return hash_obj.hex(), salt


def verify_password(password: str, password_hash: str, salt: str) -> bool:
    """Verify password against hash."""
    computed_hash, _ = hash_password(password, salt)
    return secrets.compare_digest(computed_hash, password_hash)


DANGEROUS_SCHEMES = {"javascript", "data", "vbscript", "file", "blob"}


def validate_url(url: str, allowed_schemes: List[str] = None) -> bool:
    """Validate URL: scheme must be allowed, banned schemes always rejected,
    and the URL must have a real host."""
    if allowed_schemes is None:
        allowed_schemes = ["http", "https"]

    if not url or not isinstance(url, str):
        return False

    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False

    scheme = (parsed.scheme or "").lower()
    if scheme in DANGEROUS_SCHEMES:
        return False
    if scheme not in [s.lower() for s in allowed_schemes]:
        return False
    return bool(parsed.netloc)


def validate_telegram_id(user_id: str) -> bool:
    """Validate Telegram/Rubika user ID format."""
    try:
        uid = int(user_id)
        return 1 <= uid <= 2**63 - 1
    except ValueError:
        return False


def sanitize_filename(filename: str, max_length: int = 255) -> str:
    """Sanitize filename for safe storage."""
    # Remove path traversal
    filename = filename.replace("..", "").replace("/", "").replace("\\", "")

    # Remove control characters
    filename = "".join(c for c in filename if ord(c) >= 32)

    # Truncate
    return filename[:max_length].strip()


class InputValidator:
    """Reusable input validator with custom rules."""

    def __init__(self):
        self.rules: dict[str, Callable] = {}

    def add_rule(self, name: str, validator: Callable[[str], bool], message: str = "Invalid input"):
        """Add validation rule."""
        self.rules[name] = (validator, message)

    def validate(self, text: str, rules: List[str] = None) -> tuple[bool, Optional[str]]:
        """Validate text against rules."""
        rules = rules or list(self.rules.keys())

        for rule_name in rules:
            if rule_name not in self.rules:
                continue
            validator, message = self.rules[rule_name]
            if not validator(text):
                return False, message

        return True, None


# Common validators
def is_not_empty(text: str) -> bool:
    return bool(text and text.strip())


def is_valid_length(text: str, min_len: int = 1, max_len: int = 4096) -> bool:
    return min_len <= len(text) <= max_len


def is_numeric(text: str) -> bool:
    return text.isdigit()


def is_alphanumeric(text: str) -> bool:
    return text.isalnum()


def no_sql_keywords(text: str) -> bool:
    return not _contains_sql_injection(text)


def no_xss_patterns(text: str) -> bool:
    for pattern in XSS_PATTERNS:
        if pattern.search(text):
            return False
    return True


# Default validator instance
default_validator = InputValidator()
default_validator.add_rule("not_empty", is_not_empty, "فیلد نمی‌تواند خالی باشد")
default_validator.add_rule("length", lambda t: is_valid_length(t, 1, 4096), "طول متن نامعتبر است")
default_validator.add_rule("no_sql", no_sql_keywords, "الگوهای نامعتبر SQL تشخیص داده شد")
default_validator.add_rule("no_xss", no_xss_patterns, "الگوهای نامعتبر HTML تشخیص داده شد")