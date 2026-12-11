"""Errors whose message is safe to show to users as is."""

from __future__ import annotations


class UserFacingError(RuntimeError):
    """Stop the check and show this message (for example: the outfit photo could not be read)."""
