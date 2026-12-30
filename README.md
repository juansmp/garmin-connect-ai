# garmin-connect-ai

Garmin Connect connector that extracts your activities and health metrics into **compact, AI-friendly JSON and Markdown** formats.

Supports three modes from one shared package:

1. **Standalone local CLI** (`garmin-ai`)
2. **Google Colab notebook** ([`notebooks/garmin_connect_ai_colab.ipynb`](notebooks/garmin_connect_ai_colab.ipynb)) with Google Drive token persistence
3. **MCP Server** (`garmin-ai-mcp`) for AI assistants (Claude Desktop, Cursor, Antigravity, etc.)

> Built on `garminconnect >= 0.3.5` (native auth engine — the older `garth` dependency is no longer used).

---

## Installation

```bash
# Core (Local CLI & Colab)
pip install -e .

# With MCP server support
pip install -e ".[mcp]"
```

---

## 1. Local CLI Usage

Authenticate once (caches `garmin_tokens.json` in `~/.garminconnect`, or set `GARMINTOKENS`):

```bash
garmin-ai login
```

Fetch recent activities:

```bash
garmin-ai activities --limit 10 --format md
garmin-ai activities --limit 10 --format json --out exports/activities.json
```

Fetch a single activity or daily wellness stats:

```bash
garmin-ai activity 1234567890 --format md
garmin-ai stats --date 2026-08-10
```

Convert a raw 1-Hz FIT CSV export into an AI-friendly summary **offline** (no login needed):

```bash
garmin-ai summarize-csv path/to/activity.csv --format md
garmin-ai summarize-csv path/to/activity.csv --format json --out summary.json
```

### Environment Variables (optional)

| Variable | Purpose | Default |
| --- | --- | --- |
| `GARMINTOKENS` | Directory where `garmin_tokens.json` is stored | `~/.garminconnect` |
| `GARMIN_EMAIL` | Garmin account email (avoids interactive prompt) | Prompted |
| `GARMIN_PASSWORD` | Garmin account password (avoids interactive prompt) | Prompted via `getpass` |

---

## 2. Google Colab Usage

Open [`notebooks/garmin_connect_ai_colab.ipynb`](notebooks/garmin_connect_ai_colab.ipynb) in Google Colab. It installs the package, mounts Google Drive to persist session tokens, authenticates with MFA support, and exports recent activities as Markdown and JSON.

---

## 3. MCP Server Usage

First authenticate once in a terminal so tokens are cached (MCP stdio mode is non-interactive):

```bash
garmin-ai login
```

Then add the server to your MCP client config (e.g., Claude Desktop, Cursor, Antigravity):

```json
{
  "mcpServers": {
    "garmin-connect-ai": {
      "command": "garmin-ai-mcp",
      "env": {
        "GARMINTOKENS": "C:\\Users\\YOUR_USER\\.garminconnect"
      }
    }
  }
}
```

### Available MCP Tools

- `list_recent_activities(limit=10, output_format="json")`
- `get_activity_summary(activity_id)`
- `get_activity_splits(activity_id)`
- `get_activity_hr_zones(activity_id)`
- `get_daily_stats(date_iso="")`
- `get_sleep_summary(date_iso="")`
- `get_hrv_summary(date_iso="")`
- `summarize_local_csv(csv_path, output_format="md")`

### Transport Options

`garmin-ai-mcp` defaults to `stdio` for local desktop clients, and also supports HTTP transports for remote hosts (like a Raspberry Pi):

```bash
# Default local stdio mode
garmin-ai-mcp

# Remote Streamable HTTP mode (bound to loopback by default for safety)
garmin-ai-mcp --transport streamable-http --host 127.0.0.1 --port 8000
```

---

## 4. Raspberry Pi Setup (Always-On)

A Raspberry Pi lets you keep your Garmin data fresh 24/7 with two options:

- **Option A — Google Drive Sync (`cron` + `rclone`):** Best for **`gemini.google.com`** (the Gemini web app can attach files directly from Google Drive, whereas it does not connect to custom third-party MCP URLs). Zero open ports.
- **Option B — Remote HTTP MCP Server (`systemd`):** Best for **MCP-capable clients** (Antigravity, Cursor, Claude Desktop, Gemini CLI) querying your Pi live over a private network (Tailscale) or authenticated HTTPS tunnel.

### Shared Setup on the Pi

```bash
# 1. Clone and install in a virtual environment
git clone https://github.com/juansmp/garmin-connect-ai.git ~/garmin-connect-ai
cd ~/garmin-connect-ai
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[mcp]"

# 2. Authenticate once (stores garmin_tokens.json in ~/.garminconnect with 0600 permissions)
garmin-ai login

# 3. Smoke test
garmin-ai activities --limit 3 --format md
```

### Option A: Scheduled Sync to Google Drive (for Gemini Web)

1. **Install and configure `rclone`:**
   ```bash
   sudo apt update && sudo apt install -y rclone
   rclone config
   ```
   Create a new remote named `gdrive` pointing to **Google Drive** (if your Pi is headless, follow `rclone`'s remote auth prompt using a browser on your PC).

2. **Test the sync script** ([`deploy/raspberry-pi/sync_to_gdrive.sh`](deploy/raspberry-pi/sync_to_gdrive.sh)):
   ```bash
   chmod +x ~/garmin-connect-ai/deploy/raspberry-pi/sync_to_gdrive.sh
   PATH="$HOME/garmin-connect-ai/.venv/bin:$PATH" \
     ~/garmin-connect-ai/deploy/raspberry-pi/sync_to_gdrive.sh
   ```
   Verify `recent_activities.md` and `recent_activities.json` appear in `garmin_exports/` on your Google Drive.

3. **Schedule it daily with `crontab -e`:**
   ```cron
   0 7 * * * PATH=/home/pi/garmin-connect-ai/.venv/bin:/usr/local/bin:/usr/bin:/bin /home/pi/garmin-connect-ai/deploy/raspberry-pi/sync_to_gdrive.sh >> /home/pi/garmin_sync.log 2>&1
   ```
   Optional overrides inside crontab:
   - `GARMIN_LIMIT=30` — number of recent activities to export
   - `GARMIN_EXPORT_DIR=...` — local export folder
   - `RCLONE_REMOTE=gdrive:my_folder` — destination remote and folder
   - `NTFY_TOPIC=your-private-topic` — send a push alert via [ntfy.sh](https://ntfy.sh) (or a self-hosted ntfy URL) if tokens expire or sync fails
   - `NOTIFY_WEBHOOK_URL=https://...` — send a `{"text": "..."}` JSON alert to a Slack/Discord-compatible webhook on failure

   You can also check token validity manually at any time (non-interactive, safe for cron/scripts):
   ```bash
   garmin-ai check-auth
   # Exit codes: 0 = valid, 2 = missing/expired (run garmin-ai login), 3 = rate limit
   ```

4. **Use with `gemini.google.com`:** Click **+** → **Google Drive** and attach `recent_activities.md` (or link it in a Gemini Gem with your coaching instructions).

### Option B: Always-On Remote MCP Server (`systemd`)

1. **Install the service template** ([`deploy/raspberry-pi/garmin-ai-mcp.service`](deploy/raspberry-pi/garmin-ai-mcp.service)):
   ```bash
   sudo cp ~/garmin-connect-ai/deploy/raspberry-pi/garmin-ai-mcp.service /etc/systemd/system/
   sudo nano /etc/systemd/system/garmin-ai-mcp.service   # Adjust User / paths if not "pi"
   sudo systemctl daemon-reload
   sudo systemctl enable --now garmin-ai-mcp
   sudo systemctl status garmin-ai-mcp
   ```

2. **Connect securely (choose one):**
   - **Tailscale (recommended private access):** Install Tailscale on the Pi and your devices, then change `--host 127.0.0.1` in the service file to your Pi's Tailscale IP (`100.x.x.x`), restart the service, and point your MCP client to `http://<pi-tailscale-ip>:8000/mcp`.
   - **Cloudflare Tunnel + Access (authenticated public HTTPS):** Keep `--host 127.0.0.1`, run `cloudflared` on the Pi forwarding your HTTPS subdomain to `http://127.0.0.1:8000`, and require authentication via Cloudflare Access.

> **Security:** Never expose `--host 0.0.0.0` or port `8000` directly to the public internet without VPN or authentication — anyone who could reach it could query your Garmin account. Keep `~/.garminconnect/garmin_tokens.json` private (`chmod 600`).

---

## Why Not Feed Raw 1-Hz FIT CSVs to LLMs?

A raw 33-minute running CSV export (`~1,992 rows × 28 columns`) wastes **tens of thousands of tokens**, includes undocumented `unknown_*` columns and noisy GPS coordinates, and uses unlabelled Garmin units (`m/s`, half-cadence, `mm`).

`garmin-connect-ai` transforms it into:
- **Normalized JSON** (for structured pipelines, MCP tools, and multi-activity storage)
- **Compact Markdown** with a per-km splits table (for direct LLM prompting — typically ~400–600 tokens instead of 60,000+)
