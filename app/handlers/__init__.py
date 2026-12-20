"""
__init__.py — Handlers package init.
"""
# Common handlers
from app.handlers.common import register_common_handlers

# User handlers
from app.handlers.user import register_user_handlers

# Admin handlers
from app.handlers.admin import register_admin_handlers

__all__ = [
    "register_common_handlers",
    "register_user_handlers",
    "register_admin_handlers",
]