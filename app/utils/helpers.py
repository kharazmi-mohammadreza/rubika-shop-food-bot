"""
helpers.py — Common utility functions for all bots.
"""
import re
import json
import asyncio
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Union
from functools import wraps
import logging

logger = logging.getLogger(__name__)


def format_number(num: Union[int, float], lang: str = "fa") -> str:
    """Format number with locale-specific separators."""
    if lang == "fa":
        # Persian digits
        persian_digits = "۰۱۲۳۴۵۶۷۸۹"
        num_str = f"{num:,}"
        return "".join(persian_digits[int(d)] if d.isdigit() else d for d in num_str)
    return f"{num:,}"


def format_currency(amount: Union[int, float], currency: str = "ریال", lang: str = "fa") -> str:
    """Format currency amount."""
    formatted = format_number(amount, lang)
    if lang == "fa":
        return f"{formatted} {currency}"
    return f"{currency} {formatted}"


def format_date(dt: datetime, lang: str = "fa", fmt: str = "%Y/%m/%d") -> str:
    """Format date with locale."""
    if lang == "fa":
        # Convert to Persian calendar (simplified - use jdatetime in production)
        # This is a placeholder - replace with actual Persian calendar
        persian_months = [
            "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
            "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"
        ]
        # Simple Gregorian to Persian approximation
        return dt.strftime(fmt).replace("2024", "1403").replace("2025", "1404")
    return dt.strftime(fmt)


def format_datetime(dt: datetime, lang: str = "fa") -> str:
    """Format date and time."""
    if lang == "fa":
        return format_date(dt, lang, "%Y/%m/%d %H:%M")
    return dt.strftime("%Y-%m-%d %H:%M")


def truncate(text: str, max_length: int = 100, suffix: str = "...") -> str:
    """Truncate text to max length."""
    if len(text) <= max_length:
        return text
    return text[:max_length - len(suffix)] + suffix


def pluralize(count: int, singular: str, plural: str = None, lang: str = "fa") -> str:
    """Return singular or plural form based on count."""
    if plural is None:
        plural = singular + "ها" if lang == "fa" else singular + "s"
    return singular if count == 1 else plural


def parse_command(text: str) -> tuple[str, List[str]]:
    """Parse command and arguments from text."""
    parts = text.strip().split()
    if not parts:
        return "", []
    command = parts[0].lstrip("/")
    args = parts[1:]
    return command, args


def extract_mentions(text: str) -> List[str]:
    """Extract @mentions from text."""
    return re.findall(r"@(\w+)", text)


def extract_hashtags(text: str) -> List[str]:
    """Extract #hashtags from text."""
    return re.findall(r"#(\w+)", text)


def extract_urls(text: str) -> List[str]:
    """Extract URLs from text."""
    url_pattern = re.compile(
        r"https?://[^\s<>\"']+|www\.[^\s<>\"']+"
    )
    return url_pattern.findall(text)


def chunk_list(lst: List[Any], chunk_size: int) -> List[List[Any]]:
    """Split list into chunks."""
    return [lst[i:i + chunk_size] for i in range(0, len(lst), chunk_size)]


def paginate(items: List[Any], page: int, page_size: int) -> Dict[str, Any]:
    """Paginate list of items."""
    total = len(items)
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0
    start = (page - 1) * page_size
    end = start + page_size

    return {
        "items": items[start:end],
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": total_pages,
        "has_next": page < total_pages,
        "has_prev": page > 1,
    }


def safe_json_loads(text: str, default: Any = None) -> Any:
    """Safely parse JSON."""
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return default


def safe_json_dumps(obj: Any, default: str = "{}") -> str:
    """Safely serialize to JSON."""
    try:
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        return default


def retry_async(
    max_attempts: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: tuple = (Exception,)
):
    """Decorator for async retry with exponential backoff."""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            last_exception = None
            current_delay = delay

            for attempt in range(max_attempts):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_attempts - 1:
                        logger.warning(f"Attempt {attempt + 1} failed: {e}. Retrying in {current_delay}s...")
                        await asyncio.sleep(current_delay)
                        current_delay *= backoff
                    else:
                        logger.error(f"All {max_attempts} attempts failed")

            raise last_exception
        return wrapper
    return decorator


def rate_limit_key(user_id: int, feature: str = "default") -> str:
    """Generate rate limit key."""
    return f"ratelimit:{feature}:{user_id}"


def generate_order_id(prefix: str = "ORD") -> str:
    """Generate unique order ID."""
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    random_part = secrets.token_hex(4).upper()
    return f"{prefix}-{timestamp}-{random_part}"


import secrets


def mask_phone(phone: str) -> str:
    """Mask phone number for display."""
    if len(phone) < 4:
        return "*" * len(phone)
    return phone[:2] + "*" * (len(phone) - 4) + phone[-2:]


def mask_email(email: str) -> str:
    """Mask email for display."""
    if "@" not in email:
        return "*" * len(email)
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        masked_local = "*" * len(local)
    else:
        masked_local = local[0] + "*" * (len(local) - 2) + local[-1]
    return f"{masked_local}@{domain}"


def time_ago(dt: datetime, lang: str = "fa") -> str:
    """Human-readable time difference."""
    now = datetime.now()
    diff = now - dt

    if diff.days > 0:
        if lang == "fa":
            return f"{diff.days} روز پیش"
        return f"{diff.days} day{'s' if diff.days > 1 else ''} ago"

    hours = diff.seconds // 3600
    if hours > 0:
        if lang == "fa":
            return f"{hours} ساعت پیش"
        return f"{hours} hour{'s' if hours > 1 else ''} ago"

    minutes = diff.seconds // 60
    if minutes > 0:
        if lang == "fa":
            return f"{minutes} دقیقه پیش"
        return f"{minutes} minute{'s' if minutes > 1 else ''} ago"

    if lang == "fa":
        return "چند لحظه پیش"
    return "just now"


class StateMachine:
    """Simple state machine for conversation flows."""

    def __init__(self, initial_state: str = "start"):
        self.state = initial_state
        self.data: Dict[str, Any] = {}
        self.history: List[str] = [initial_state]

    def transition(self, new_state: str) -> str:
        """Transition to new state."""
        old_state = self.state
        self.state = new_state
        self.history.append(new_state)
        logger.debug(f"State transition: {old_state} -> {new_state}")
        return old_state

    def set_data(self, key: str, value: Any):
        """Store data in current state."""
        self.data[key] = value

    def get_data(self, key: str, default: Any = None) -> Any:
        """Get data from current state."""
        return self.data.get(key, default)

    def clear_data(self):
        """Clear all state data."""
        self.data.clear()

    def reset(self):
        """Reset to initial state."""
        self.state = self.history[0] if self.history else "start"
        self.data.clear()
        self.history = [self.state]


# Keyboard helpers
def build_keyboard(
    buttons: List[List[Dict[str, str]]],
    resize: bool = True,
    one_time: bool = False
) -> Dict[str, Any]:
    """Build inline keyboard markup."""
    return {
        "inline_keyboard": buttons,
        "resize_keyboard": resize,
        "one_time_keyboard": one_time,
    }


def keyboard_button(text: str, callback_data: str = None, url: str = None) -> Dict[str, str]:
    """Create keyboard button."""
    btn = {"text": text}
    if callback_data:
        btn["callback_data"] = callback_data
    if url:
        btn["url"] = url
    return btn


def row(*buttons: Dict[str, str]) -> List[Dict[str, str]]:
    """Create keyboard row."""
    return list(buttons)