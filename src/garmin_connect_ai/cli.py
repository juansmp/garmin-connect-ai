"""Standalone local CLI for garmin-connect-ai."""

from __future__ import annotations

import argparse
import json
import os
from datetime import date
from pathlib import Path

from .formatter import (
    activity_summary_to_dict,
    activity_to_markdown,
    convert_fit_csv_to_ai_summary,
)

DEFAULT_TOKEN_DIR = os.getenv("GARMINTOKENS", "~/.garminconnect")


def _write_output(text: str, out_path: str | None) -> None:
    if out_path:
        path = Path(out_path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"Wrote output to {path}")
    else:
        print(text)


def cmd_login(args: argparse.Namespace) -> None:
    from .client import get_client

    client = get_client(token_dir=args.token_dir)
    print(f"Authenticated as: {client.get_full_name()}")


def cmd_check_auth(args: argparse.Namespace) -> None:
    """Non-interactive check verifying cached Garmin tokens are still valid.

    Exit codes:
        0: Cached tokens are valid.
        2: Tokens missing or expired (run ``garmin-ai login``).
        3: Rate limit or unexpected connection error.
    """
    import sys

    from garminconnect import Garmin, GarminConnectTooManyRequestsError

    token_path = Path(args.token_dir).expanduser()
    if not token_path.exists() or not any(token_path.iterdir()):
        print(f"AUTH_REQUIRED: No cached tokens found in {token_path}. Run `garmin-ai login`.", file=sys.stderr)
        sys.exit(2)

    try:
        client = Garmin()
        client.login(str(token_path))
        name = client.get_full_name()
        print(f"OK: Authenticated as {name} (tokens: {token_path})")
    except GarminConnectTooManyRequestsError as exc:
        print(f"RATE_LIMITED: {exc}", file=sys.stderr)
        sys.exit(3)
    except Exception as exc:
        print(f"AUTH_REQUIRED: Cached tokens failed ({exc}). Run `garmin-ai login`.", file=sys.stderr)
        sys.exit(2)


def cmd_activities(args: argparse.Namespace) -> None:
    from .client import get_client

    client = get_client(token_dir=args.token_dir, verbose=False)
    raw = client.get_activities(0, args.limit)
    items = [activity_summary_to_dict(a) for a in raw]

    if args.format == "md":
        blocks = [activity_to_markdown(item) for item in items]
        _write_output("\n\n---\n\n".join(blocks), args.out)
    else:
        _write_output(json.dumps(items, indent=2), args.out)


def cmd_activity(args: argparse.Namespace) -> None:
    from .client import get_client

    client = get_client(token_dir=args.token_dir, verbose=False)
    detail = client.get_activity(args.activity_id)
    summary_dto = detail.get("summaryDTO", {})
    payload = {
        "activity_id": detail.get("activityId"),
        "name": detail.get("activityName"),
        "activity_type": (detail.get("activityTypeDTO") or {}).get("typeKey", "unknown"),
        "start_time": summary_dto.get("startTimeLocal"),
        "distance_km": round((summary_dto.get("distance") or 0) / 1000.0, 2),
        "duration_s": round(summary_dto.get("duration") or 0, 1),
        "summary": {
            "avg_speed_kmh": round((summary_dto.get("averageSpeed") or 0) * 3.6, 2)
            if summary_dto.get("averageSpeed")
            else None,
            "avg_hr_bpm": summary_dto.get("averageHR"),
            "max_hr_bpm": summary_dto.get("maxHR"),
            "avg_power_w": summary_dto.get("averagePower"),
            "avg_cadence_spm": summary_dto.get("averageRunCadence"),
            "avg_step_length_m": round(summary_dto["strideLength"] / 100.0, 2)
            if summary_dto.get("strideLength")
            else None,
            "avg_vertical_osc_cm": round(summary_dto["verticalOscillation"], 2)
            if summary_dto.get("verticalOscillation")
            else None,
            "avg_vertical_ratio_pct": summary_dto.get("verticalRatio"),
            "avg_ground_contact_ms": summary_dto.get("groundContactTime"),
        },
        "elevation_gain_m": summary_dto.get("elevationGain"),
        "elevation_loss_m": summary_dto.get("elevationLoss"),
    }

    if args.format == "md":
        _write_output(activity_to_markdown(payload), args.out)
    else:
        _write_output(json.dumps(payload, indent=2), args.out)


def cmd_stats(args: argparse.Namespace) -> None:
    from .client import get_client

    client = get_client(token_dir=args.token_dir, verbose=False)
    target_date = args.date or date.today().isoformat()
    stats = client.get_stats(target_date)
    _write_output(json.dumps(stats, indent=2), args.out)


def cmd_summarize_csv(args: argparse.Namespace) -> None:
    summary = convert_fit_csv_to_ai_summary(args.csv_path, split_distance_m=args.split_meters)
    if args.format == "md":
        _write_output(activity_to_markdown(summary), args.out)
    else:
        _write_output(json.dumps(summary, indent=2), args.out)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="garmin-ai",
        description="Extract and format Garmin Connect activity data for AI tools.",
    )
    parser.add_argument(
        "--token-dir",
        default=DEFAULT_TOKEN_DIR,
        help="Directory for cached Garmin session tokens (default: %(default)s)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_login = sub.add_parser("login", help="Authenticate and cache Garmin session tokens.")
    p_login.set_defaults(func=cmd_login)

    p_check = sub.add_parser("check-auth", help="Check cached tokens non-interactively (for cron/scripts).")
    p_check.set_defaults(func=cmd_check_auth)

    p_acts = sub.add_parser("activities", help="List recent activities in AI-friendly format.")
    p_acts.add_argument("--limit", type=int, default=10, help="Number of activities to fetch.")
    p_acts.add_argument("--format", choices=("json", "md"), default="md", help="Output format.")
    p_acts.add_argument("--out", help="Optional output file path.")
    p_acts.set_defaults(func=cmd_activities)

    p_act = sub.add_parser("activity", help="Fetch details for a single activity ID.")
    p_act.add_argument("activity_id", type=int, help="Garmin Connect activity ID.")
    p_act.add_argument("--format", choices=("json", "md"), default="md", help="Output format.")
    p_act.add_argument("--out", help="Optional output file path.")
    p_act.set_defaults(func=cmd_activity)

    p_stats = sub.add_parser("stats", help="Fetch daily wellness stats.")
    p_stats.add_argument("--date", help="ISO date YYYY-MM-DD (default: today).")
    p_stats.add_argument("--out", help="Optional output file path.")
    p_stats.set_defaults(func=cmd_stats)

    p_csv = sub.add_parser("summarize-csv", help="Convert a raw 1-Hz FIT CSV export to AI format (offline).")
    p_csv.add_argument("csv_path", help="Path to the raw activity CSV file.")
    p_csv.add_argument("--split-meters", type=float, default=1000.0, help="Split distance in meters (default: 1000).")
    p_csv.add_argument("--format", choices=("json", "md"), default="md", help="Output format.")
    p_csv.add_argument("--out", help="Optional output file path.")
    p_csv.set_defaults(func=cmd_summarize_csv)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
