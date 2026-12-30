#!/usr/bin/env bash
# Export recent Garmin Connect activities to AI-friendly Markdown & JSON
# and sync them to Google Drive via rclone.
#
# Prerequisites:
#   1. garmin-connect-ai installed and authenticated (`garmin-ai login`)
#   2. rclone configured with a remote (default: "gdrive")
#
# Optional environment overrides:
#   GARMIN_EXPORT_DIR   Local folder for exports (default: $HOME/garmin_exports)
#   GARMIN_LIMIT        Number of recent activities to fetch (default: 20)
#   GARMINTOKENS        Token directory (default: $HOME/.garminconnect)
#   RCLONE_REMOTE       rclone remote:path (default: gdrive:garmin_exports)

set -euo pipefail

EXPORT_DIR="${GARMIN_EXPORT_DIR:-$HOME/garmin_exports}"
LIMIT="${GARMIN_LIMIT:-20}"
RCLONE_REMOTE="${RCLONE_REMOTE:-gdrive:garmin_exports}"
export GARMINTOKENS="${GARMINTOKENS:-$HOME/.garminconnect}"

mkdir -p "$EXPORT_DIR"

echo "[$(date -Is)] Exporting last ${LIMIT} Garmin activities to ${EXPORT_DIR}..."
garmin-ai activities --limit "$LIMIT" --format md --out "${EXPORT_DIR}/recent_activities.md"
garmin-ai activities --limit "$LIMIT" --format json --out "${EXPORT_DIR}/recent_activities.json"

if command -v rclone >/dev/null 2>&1; then
    echo "[$(date -Is)] Syncing ${EXPORT_DIR} -> ${RCLONE_REMOTE}..."
    rclone sync "$EXPORT_DIR" "$RCLONE_REMOTE"
    echo "[$(date -Is)] Sync complete."
else
    echo "WARNING: rclone not found; skipping Google Drive sync." >&2
    exit 1
fi
