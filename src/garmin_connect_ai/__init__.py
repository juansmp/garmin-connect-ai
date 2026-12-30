"""Garmin Connect AI connector package."""

from __future__ import annotations

from .formatter import (
    activity_summary_to_dict,
    activity_to_markdown,
    convert_fit_csv_to_ai_summary,
    format_pace_min_per_km,
)


def __getattr__(name: str):
    if name in ("DEFAULT_TOKEN_DIR", "get_client"):
        from . import client

        return getattr(client, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "DEFAULT_TOKEN_DIR",
    "get_client",
    "activity_summary_to_dict",
    "activity_to_markdown",
    "convert_fit_csv_to_ai_summary",
    "format_pace_min_per_km",
]
