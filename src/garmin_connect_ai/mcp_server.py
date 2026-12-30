"""MCP server exposing Garmin Connect activities and health metrics to AI assistants.

Requires the optional ``mcp`` extra: ``pip install -e ".[mcp]"``.

Run locally (stdio, default):
    garmin-ai-mcp

Run remotely over Streamable HTTP (e.g. Raspberry Pi behind Tailscale/HTTPS):
    garmin-ai-mcp --transport streamable-http --host 127.0.0.1 --port 8000

Note: Authenticate once beforehand with ``garmin-ai login`` so cached tokens exist
in ``~/.garminconnect`` (or ``GARMINTOKENS``), because MCP mode is non-interactive
and cannot prompt for passwords/MFA codes.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore[no-redef]

from .client import DEFAULT_TOKEN_DIR, get_client
from .formatter import (
    activity_summary_to_dict,
    activity_to_markdown,
    convert_fit_csv_to_ai_summary,
)

mcp = _MCPServer("garmin-connect-ai")
_client = None


def _get_api():
    global _client
    if _client is None:
        _client = get_client(
            token_dir=DEFAULT_TOKEN_DIR,
            prompt_mfa=lambda: (_ for _ in ()).throw(
                RuntimeError("MFA required. Run `garmin-ai login` in a terminal first to cache tokens.")
            ),
            verbose=False,
        )
    return _client


@mcp.tool()
def list_recent_activities(limit: int = 10, output_format: str = "json") -> str:
    """List recent Garmin Connect activities normalized for AI analysis.

    Args:
        limit: Maximum number of activities to return (1-50).
        output_format: Either ``json`` or ``md``.
    """
    safe_limit = max(1, min(limit, 50))
    raw = _get_api().get_activities(0, safe_limit)
    items = [activity_summary_to_dict(a) for a in raw]
    if output_format == "md":
        return "\n\n---\n\n".join(activity_to_markdown(item) for item in items)
    return json.dumps(items, indent=2)


@mcp.tool()
def get_activity_summary(activity_id: int) -> dict[str, Any]:
    """Fetch summary metrics for a specific Garmin Connect activity."""
    return _get_api().get_activity(activity_id)


@mcp.tool()
def get_activity_splits(activity_id: int) -> dict[str, Any]:
    """Fetch lap/split breakdown for a specific Garmin Connect activity."""
    return _get_api().get_activity_splits(activity_id)


@mcp.tool()
def get_activity_hr_zones(activity_id: int) -> list[dict[str, Any]]:
    """Fetch time spent in each heart-rate zone for a specific activity."""
    return _get_api().get_activity_hr_in_timezones(activity_id)


@mcp.tool()
def get_daily_stats(date_iso: str = "") -> dict[str, Any]:
    """Fetch daily wellness stats (steps, calories, body battery, stress).

    Args:
        date_iso: Date in ``YYYY-MM-DD`` format (defaults to today).
    """
    target = date_iso.strip() or date.today().isoformat()
    return _get_api().get_stats(target)


@mcp.tool()
def get_sleep_summary(date_iso: str = "") -> dict[str, Any]:
    """Fetch sleep stages and score for a given date (``YYYY-MM-DD``)."""
    target = date_iso.strip() or date.today().isoformat()
    return _get_api().get_sleep_data(target)


@mcp.tool()
def get_hrv_summary(date_iso: str = "") -> dict[str, Any]:
    """Fetch heart-rate variability (HRV) summary for a given date (``YYYY-MM-DD``)."""
    target = date_iso.strip() or date.today().isoformat()
    return _get_api().get_hrv_data(target)


@mcp.tool()
def summarize_local_csv(csv_path: str, output_format: str = "md") -> str:
    """Convert a raw 1-Hz Garmin FIT CSV file into a compact AI-friendly summary.

    Args:
        csv_path: Path to the local CSV export file.
        output_format: Either ``md`` or ``json``.
    """
    summary = convert_fit_csv_to_ai_summary(csv_path)
    if output_format == "json":
        return json.dumps(summary, indent=2)
    return activity_to_markdown(summary)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="garmin-ai-mcp",
        description="Run the garmin-connect-ai MCP server.",
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http", "sse"),
        default="stdio",
        help="MCP transport protocol (default: stdio).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host for HTTP transports (default: 127.0.0.1). Avoid 0.0.0.0 without auth/VPN.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Bind port for HTTP transports (default: 8000).",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.transport != "stdio":
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        if args.host == "0.0.0.0":
            print(
                "WARNING: Binding to 0.0.0.0 exposes your Garmin MCP server on the network. "
                "Place it behind Tailscale, Cloudflare Tunnel, or authenticated HTTPS.",
                file=sys.stderr,
            )
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
