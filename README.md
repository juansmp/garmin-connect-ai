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

---

## Why Not Feed Raw 1-Hz FIT CSVs to LLMs?

A raw 33-minute running CSV export (`~1,992 rows × 28 columns`) wastes **tens of thousands of tokens**, includes undocumented `unknown_*` columns and noisy GPS coordinates, and uses unlabelled Garmin units (`m/s`, half-cadence, `mm`).

`garmin-connect-ai` transforms it into:
- **Normalized JSON** (for structured pipelines, MCP tools, and multi-activity storage)
- **Compact Markdown** with a per-km splits table (for direct LLM prompting — typically ~400–600 tokens instead of 60,000+)
