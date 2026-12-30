"""Transform Garmin Connect API payloads and raw FIT CSVs into AI-friendly formats.

Raw 1-Hz FIT CSVs contain ~2,000+ rows per 30-min run, undocumented ``unknown_*``
columns, high-frequency GPS coordinates, and mixed SI/Garmin units. This module
normalizes units and aggregates activities into compact JSON and Markdown summaries
that fit efficiently in LLM context windows while preserving analytical signal.
"""

from __future__ import annotations

import csv
import math
from datetime import datetime
from pathlib import Path
from typing import Any


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _avg(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def format_duration(seconds: float | None) -> str:
    """Format seconds as HH:MM:SS or MM:SS."""
    if seconds is None or seconds < 0:
        return "n/a"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_pace_min_per_km(speed_m_per_s: float | None) -> str | None:
    """Convert speed in m/s to running pace string ``M:SS /km``."""
    if speed_m_per_s is None or speed_m_per_s <= 0.1:
        return None
    sec_per_km = 1000.0 / speed_m_per_s
    minutes, secs = divmod(int(round(sec_per_km)), 60)
    return f"{minutes}:{secs:02d}"


def _parse_timestamp(raw: str | None) -> datetime | None:
    if not raw:
        return None
    cleaned = raw.strip().replace("Z", "+00:00")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(cleaned[:19], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(cleaned)
    except ValueError:
        return None


def _summarize_bucket(rows: list[dict[str, float | None]]) -> dict[str, Any]:
    speeds = [r["speed"] for r in rows if r["speed"] is not None and r["speed"] > 0.5]
    hrs = [r["hr"] for r in rows if r["hr"] is not None]
    powers = [r["power"] for r in rows if r["power"] is not None]
    cadences = [r["cadence_spm"] for r in rows if r["cadence_spm"] is not None and r["cadence_spm"] > 100]
    step_lengths = [r["step_length_m"] for r in rows if r["step_length_m"] is not None]
    v_osc = [r["v_osc_cm"] for r in rows if r["v_osc_cm"] is not None]
    v_ratio = [r["v_ratio_pct"] for r in rows if r["v_ratio_pct"] is not None]
    gct = [r["gct_ms"] for r in rows if r["gct_ms"] is not None]
    alts = [r["alt_m"] for r in rows if r["alt_m"] is not None]

    avg_speed = _avg(speeds)
    elev_delta = round(alts[-1] - alts[0], 1) if len(alts) >= 2 else None

    return {
        "avg_pace_per_km": format_pace_min_per_km(avg_speed),
        "avg_speed_kmh": round(avg_speed * 3.6, 2) if avg_speed is not None else None,
        "avg_hr_bpm": round(sum(hrs) / len(hrs)) if hrs else None,
        "max_hr_bpm": round(max(hrs)) if hrs else None,
        "avg_power_w": round(sum(powers) / len(powers)) if powers else None,
        "avg_cadence_spm": round(sum(cadences) / len(cadences)) if cadences else None,
        "avg_step_length_m": _avg(step_lengths),
        "avg_vertical_osc_cm": _avg(v_osc),
        "avg_vertical_ratio_pct": _avg(v_ratio),
        "avg_ground_contact_ms": round(sum(gct) / len(gct)) if gct else None,
        "elev_delta_m": elev_delta,
    }


def _compute_elevation_gain_loss(alts: list[float], threshold_m: float = 0.5) -> tuple[float, float]:
    if len(alts) < 2:
        return 0.0, 0.0
    gain = 0.0
    loss = 0.0
    anchor = alts[0]
    for alt in alts[1:]:
        diff = alt - anchor
        if diff >= threshold_m:
            gain += diff
            anchor = alt
        elif diff <= -threshold_m:
            loss += abs(diff)
            anchor = alt
    return round(gain, 1), round(loss, 1)


def _compute_aerobic_decoupling_pct(records: list[dict[str, float | None]]) -> float | None:
    """Estimate pace:HR cardiac drift (%) between first and second half."""
    valid = [r for r in records if r["speed"] and r["speed"] > 0.5 and r["hr"] and r["hr"] > 0]
    if len(valid) < 20:
        return None
    mid = len(valid) // 2
    first, second = valid[:mid], valid[mid:]
    ef1 = (sum(r["speed"] for r in first) / len(first)) / (sum(r["hr"] for r in first) / len(first))
    ef2 = (sum(r["speed"] for r in second) / len(second)) / (sum(r["hr"] for r in second) / len(second))
    if ef1 <= 0:
        return None
    return round(((ef1 - ef2) / ef1) * 100.0, 2)


def convert_fit_csv_to_ai_summary(
    csv_path: str | Path,
    split_distance_m: float = 1000.0,
) -> dict[str, Any]:
    """Parse a raw 1-Hz Garmin FIT CSV export into a compact AI-friendly dict."""
    path = Path(csv_path)
    records: list[dict[str, float | None]] = []
    timestamps: list[datetime] = []
    activity_type = "unknown"

    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            if activity_type == "unknown" and row.get("activity_type"):
                activity_type = row["activity_type"].strip()

            ts = _parse_timestamp(row.get("timestamp"))
            if ts is not None:
                timestamps.append(ts)

            cadence_raw = _to_float(row.get("cadence"))
            frac_cad = _to_float(row.get("fractional_cadence")) or 0.0
            # Garmin FIT stores running cadence as single-foot cycles/min; *2 gives spm.
            cadence_spm = (cadence_raw + frac_cad) * 2.0 if cadence_raw is not None else None

            step_len_mm = _to_float(row.get("step_length"))
            v_osc_mm = _to_float(row.get("vertical_oscillation"))

            records.append(
                {
                    "distance_m": _to_float(row.get("distance")),
                    "speed": _to_float(row.get("enhanced_speed")),
                    "hr": _to_float(row.get("heart_rate")),
                    "power": _to_float(row.get("power")),
                    "cadence_spm": cadence_spm,
                    "step_length_m": step_len_mm / 1000.0 if step_len_mm is not None else None,
                    "v_osc_cm": v_osc_mm / 10.0 if v_osc_mm is not None else None,
                    "v_ratio_pct": _to_float(row.get("vertical_ratio")),
                    "gct_ms": _to_float(row.get("stance_time")),
                    "alt_m": _to_float(row.get("enhanced_altitude")),
                }
            )

    if not records:
        raise ValueError(f"No data rows found in {path}")

    distances = [r["distance_m"] for r in records if r["distance_m"] is not None]
    total_distance_m = distances[-1] if distances else 0.0
    duration_s = (
        (timestamps[-1] - timestamps[0]).total_seconds()
        if len(timestamps) >= 2
        else float(len(records))
    )

    alts = [r["alt_m"] for r in records if r["alt_m"] is not None]
    elev_gain_m, elev_loss_m = _compute_elevation_gain_loss(alts)

    overall = _summarize_bucket(records)
    overall["aerobic_decoupling_pct"] = _compute_aerobic_decoupling_pct(records)

    # Build distance splits (e.g. per-km)
    splits: list[dict[str, Any]] = []
    if total_distance_m > 0:
        bucket: list[dict[str, float | None]] = []
        split_idx = 1
        split_start_m = 0.0
        for rec in records:
            dist = rec["distance_m"]
            if dist is None:
                continue
            bucket.append(rec)
            if dist >= split_idx * split_distance_m:
                split_stats = _summarize_bucket(bucket)
                splits.append(
                    {
                        "split": split_idx,
                        "distance_km": round((dist - split_start_m) / 1000.0, 2),
                        **split_stats,
                    }
                )
                split_start_m = dist
                split_idx += 1
                bucket = []
        if bucket and (total_distance_m - split_start_m) >= 50.0:
            split_stats = _summarize_bucket(bucket)
            splits.append(
                {
                    "split": split_idx,
                    "distance_km": round((total_distance_m - split_start_m) / 1000.0, 2),
                    **split_stats,
                }
            )

    return {
        "source_file": path.name,
        "activity_type": activity_type,
        "start_time": timestamps[0].isoformat() if timestamps else None,
        "end_time": timestamps[-1].isoformat() if timestamps else None,
        "duration": format_duration(duration_s),
        "duration_s": round(duration_s, 1),
        "distance_km": round(total_distance_m / 1000.0, 2),
        "elevation_gain_m": elev_gain_m,
        "elevation_loss_m": elev_loss_m,
        "raw_row_count": len(records),
        "summary": overall,
        "splits": splits,
    }


def activity_summary_to_dict(activity: dict[str, Any]) -> dict[str, Any]:
    """Extract compact, normalized fields from a Garmin Connect API activity object."""
    dist_m = _to_float(activity.get("distance")) or 0.0
    duration_s = _to_float(activity.get("duration")) or 0.0
    avg_speed = _to_float(activity.get("averageSpeed"))
    act_type = (activity.get("activityType") or {}).get("typeKey", "unknown")

    return {
        "activity_id": activity.get("activityId"),
        "name": activity.get("activityName"),
        "activity_type": act_type,
        "start_time": activity.get("startTimeLocal"),
        "distance_km": round(dist_m / 1000.0, 2),
        "duration": format_duration(duration_s),
        "duration_s": round(duration_s, 1),
        "avg_pace_per_km": format_pace_min_per_km(avg_speed),
        "avg_speed_kmh": round(avg_speed * 3.6, 2) if avg_speed else None,
        "avg_hr_bpm": activity.get("averageHR"),
        "max_hr_bpm": activity.get("maxHR"),
        "avg_power_w": activity.get("avgPower"),
        "avg_cadence_spm": activity.get("averageRunningCadenceInStepsPerMinute"),
        "elevation_gain_m": activity.get("elevationGain"),
        "elevation_loss_m": activity.get("elevationLoss"),
        "calories": activity.get("calories"),
        "aerobic_te": activity.get("aerobicTrainingEffect"),
        "anaerobic_te": activity.get("anaerobicTrainingEffect"),
    }


def activity_to_markdown(summary: dict[str, Any]) -> str:
    """Render a normalized activity summary dict as compact Markdown for LLMs."""
    s = summary.get("summary", summary)
    title = summary.get("name") or summary.get("source_file") or f"Activity {summary.get('activity_id', '')}"
    lines = [
        f"# {title}",
        "",
        f"- **Type:** {summary.get('activity_type', 'unknown')}",
        f"- **Start:** {summary.get('start_time') or 'n/a'}",
        f"- **Distance:** {summary.get('distance_km', 'n/a')} km",
        f"- **Duration:** {summary.get('duration', 'n/a')}",
        f"- **Avg Pace:** {s.get('avg_pace_per_km') or 'n/a'} /km ({s.get('avg_speed_kmh') or 'n/a'} km/h)",
        f"- **Heart Rate:** {s.get('avg_hr_bpm') or 'n/a'} bpm avg / {s.get('max_hr_bpm') or 'n/a'} bpm max",
    ]

    if s.get("avg_power_w") is not None:
        lines.append(f"- **Avg Power:** {s['avg_power_w']} W")
    if s.get("avg_cadence_spm") is not None:
        lines.append(f"- **Avg Cadence:** {s['avg_cadence_spm']} spm")
    if s.get("avg_step_length_m") is not None:
        lines.append(f"- **Avg Step Length:** {s['avg_step_length_m']} m")
    if s.get("avg_vertical_osc_cm") is not None:
        lines.append(
            f"- **Vertical Osc / Ratio:** {s['avg_vertical_osc_cm']} cm / {s.get('avg_vertical_ratio_pct') or 'n/a'}%"
        )
    if s.get("avg_ground_contact_ms") is not None:
        lines.append(f"- **Ground Contact Time:** {s['avg_ground_contact_ms']} ms")
    if summary.get("elevation_gain_m") is not None or summary.get("elevation_loss_m") is not None:
        lines.append(
            f"- **Elevation:** +{summary.get('elevation_gain_m', 0)} m / -{summary.get('elevation_loss_m', 0)} m"
        )
    if s.get("aerobic_decoupling_pct") is not None:
        lines.append(f"- **Aerobic Decoupling (pace:HR drift):** {s['aerobic_decoupling_pct']}%")

    splits = summary.get("splits") or []
    if splits:
        lines.extend(
            [
                "",
                "## Splits",
                "",
                "| Split | Dist (km) | Pace (/km) | Avg HR | Power (W) | Cadence (spm) | GCT (ms) | Elev (m) |",
                "| ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for sp in splits:
            lines.append(
                f"| {sp['split']} "
                f"| {sp['distance_km']} "
                f"| {sp.get('avg_pace_per_km') or 'n/a'} "
                f"| {sp.get('avg_hr_bpm') or 'n/a'} "
                f"| {sp.get('avg_power_w') or 'n/a'} "
                f"| {sp.get('avg_cadence_spm') or 'n/a'} "
                f"| {sp.get('avg_ground_contact_ms') or 'n/a'} "
                f"| {sp.get('elev_delta_m') if sp.get('elev_delta_m') is not None else 'n/a'} |"
            )

    return "\n".join(lines)
