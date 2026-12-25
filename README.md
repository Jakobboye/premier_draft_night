# Premier Draft

Premier Draft is a local-first web app for drafting fantasy Premier League teams for one gameweek. A shared group can create named participants, complete a snake draft, and score the finished squads using the official point totals returned by Fantasy Premier League.

## Features

- Persistent SQLite storage
- Current FPL player, club, and gameweek synchronization
- Two or more named local participants
- Server-authoritative snake draft
- Eleven unique players per participant
- Roster validation: one goalkeeper, at least three defenders, at least two midfielders, at least one forward, and no more than three players from one club
- Official FPL gameweek player points
- Responsive browser UI
- Home Assistant Ingress add-on support

Premier Draft is not affiliated with the Premier League or Fantasy Premier League. FPL is accessed through its public, unofficially documented API, so its availability and response shape are outside this app's control.

## Run locally

Python 3.12 or newer is required.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py -m uvicorn app.main:app --host 0.0.0.0 --port 8989
```

Open `http://localhost:8989` on the host computer, or `http://<host-LAN-IP>:8989`
from another device on the same private network. The database is created under
`data/` by default.

On Windows, allow port 8989 for the Private profile from an elevated
PowerShell prompt if Windows Firewall blocks other devices:

```powershell
New-NetFirewallRule -DisplayName "Premier Draft TCP 8989" `
  -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8989 -Profile Private
```

Select **Sync FPL data** after the first launch and before creating a game.

## Run with Docker

```powershell
docker build -t premier-draft .
docker run --rm -p 8989:8989 -v premier-draft-data:/data premier-draft
```

Open `http://localhost:8989`.

## Install in Home Assistant

1. Publish this folder as an add-on repository, or copy it into the Home Assistant local add-on repository.
2. In Home Assistant, open **Settings > Add-ons > Add-on store**.
3. Open the menu, select **Repositories**, and add the repository URL.
4. Install **Premier Draft**, start it, and open it in the sidebar.
5. Use **Sync FPL data**, create a game, add participants, arrange their order, and start the draft.

The add-on stores `premier_draft.db` in `/data`. It is included in normal Home Assistant add-on backups. Access is through Home Assistant Ingress; there is no host port or separate account system in the initial version.

The container requires outbound HTTPS access to `fantasy.premierleague.com`. A failed synchronization reports an error and leaves the last successfully synchronized data intact.

## Draft and scoring behavior

- Draft order is fixed from setup.
- Odd rounds use the configured order; even rounds reverse it.
- Every pick is checked in a database transaction to prevent simultaneous clients from claiming the same player.
- A partial roster must remain capable of becoming a legal eleven-player team.
- Drafts contain only the 11-player lineup; there is no bench.
- FPL's own `stats.total_points` value for the selected event is used for each player.
- Live scores can change, so use **Refresh gameweek points** after the gameweek has finished or whenever updated scores are wanted.
- Official Fantasy Premier League points are stored as a snapshot after each successful refresh.

## Configuration

Environment variables for development or deployment:

| Variable | Default | Purpose |
| --- | --- | --- |
| `PREMIER_DRAFT_DATA_DIR` | `./data` | Storage directory |
| `PREMIER_DRAFT_DB_PATH` | `<data dir>/premier_draft.db` | Explicit SQLite file path |
| `PREMIER_DRAFT_FPL_BASE_URL` | `https://fantasy.premierleague.com` | FPL server base URL |
| `PREMIER_DRAFT_FPL_TIMEOUT_SECONDS` | `20` | Upstream request timeout |

## Development

Install test dependencies and run the tests:

```powershell
py -m pip install -r requirements.txt pytest pytest-asyncio
py -m pytest
```

The app intentionally has no frontend build step. Static assets are served directly by FastAPI.

