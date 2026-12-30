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
#   NTFY_TOPIC          Optional ntfy.sh topic (or full URL) to alert on auth/sync failure
#   NOTIFY_WEBHOOK_URL  Optional webhook URL receiving {"text": "..."} JSON on failure

set -euo pipefail

EXPORT_DIR="${GARMIN_EXPORT_DIR:-$HOME/garmin_exports}"
LIMIT="${GARMIN_LIMIT:-20}"
RCLONE_REMOTE="${RCLONE_REMOTE:-gdrive:garmin_exports}"
export GARMINTOKENS="${GARMINTOKENS:-$HOME/.garminconnect}"

notify_failure() {
    local message="$1"
    echo "[$(date -Is)] ERROR: ${message}" >&2

    if [[ -n "${NTFY_TOPIC:-}" ]]; then
        local ntfy_url="$NTFY_TOPIC"
        if [[ "$ntfy_url" != http* ]]; then
            ntfy_url="https://ntfy.sh/${ntfy_url}"
        fi
        curl -fsS -H "Title: Garmin Connect AI Sync" -H "Priority: high" -d "$message" "$ntfy_url" >/dev/null || true
    fi

    if [[ -n "${NOTIFY_WEBHOOK_URL:-}" ]]; then
        local escaped="${message//\"/\\\"}"
        curl -fsS -H "Content-Type: application/json" -d "{\"text\":\"${escaped}\"}" "$NOTIFY_WEBHOOK_URL" >/dev/null || true
    fi
}

# 1. Verify cached tokens non-interactively before running exports
if ! garmin-ai check-auth --token-dir "$GARMINTOKENS"; then
    notify_failure "Garmin session expired or missing on $(hostname). SSH in and run: garmin-ai login"
    exit 2
fi

mkdir -p "$EXPORT_DIR"

echo "[$(date -Is)] Exporting last ${LIMIT} Garmin activities to ${EXPORT_DIR}..."
if ! garmin-ai activities --limit "$LIMIT" --format md --out "${EXPORT_DIR}/recent_activities.md"; then
    notify_failure "Garmin Markdown export failed on $(hostname)."
    exit 1
fi

if ! garmin-ai activities --limit "$LIMIT" --format json --out "${EXPORT_DIR}/recent_activities.json"; then
    notify_failure "Garmin JSON export failed on $(hostname)."
    exit 1
fi

if command -v rclone >/dev/null 2>&1; then
    echo "[$(date -Is)] Syncing ${EXPORT_DIR} -> ${RCLONE_REMOTE}..."
    if ! rclone sync "$EXPORT_DIR" "$RCLONE_REMOTE"; then
        notify_failure "rclone sync to ${RCLONE_REMOTE} failed on $(hostname)."
        exit 1
    fi
    echo "[$(date -Is)] Sync complete."
else
    notify_failure "rclone not found on $(hostname); Google Drive sync skipped."
    exit 1
fi
