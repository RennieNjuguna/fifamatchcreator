# FIFA Match Creator (EA Sports FC 27 Match Generator & League Management)

A full-stack Django and Tailwind CSS web application for generating balanced **EA Sports FC 27** random matchups and managing complete round-robin football leagues using a unified **838-team** database (769 clubs and 69 national sides).

Production URL: [https://fifa.zaharaflowers.com/match-generator](https://fifa.zaharaflowers.com/match-generator)

---

## Key Features

### 1. Match Generator
- **Strict Same-Category Pairing**: Always generates `Club vs Club` or `Country vs Country` matchups—never mixed Club vs Country.
- **Granular Filtering**:
  - Gender (`Men`, `Women`, `Mixed`)
  - Team Type (`All`, `Club`, `Country`)
  - Inclusive half-star rating bounds (`0.5★` to `5.0★` in `0.5` increments)
  - Cascading `Country` and `Division` filters via `/api/filters/`
  - Optional locked Home Team (via `/match-generator?team=<id>`)
  - Batch size from `1` to `20` matches per draw
- **Unified Repetition Prevention**: Persistent toggle (`Exclude Previous Pairings & Played Teams`) skips previously generated matchups and played teams across browser sessions via long-lived `fmc_visitor_id` and session `fmc_session_id` cookies.
- **Match History**: Unlimited batch-grouped history distinguishing `Current Session` vs `Previous Session`, preserving historical snapshots (`GeneratedMatch`), per-match removal, and one-click `Clear History & Reset Exclusions`.

### 2. Teams Directory & Match of the Week
- **All Teams (`/teams`)**: Searchable directory of all 838 active EA Sports FC 27 clubs and national teams grouped by gender, country, and division, with individual team detail pages (`/teams/<slug>`) and direct "Generate a match" links.
- **Match of the Week (`/match-of-the-week`)**: Weekly featured matchup automatically rotated every Friday at 15:00 CET with a live countdown timer.

### 3. League Management (`/leagues`)
Built directly on top of the existing `Team` database without duplicating team records or polluting Match Generator history:
- **Stage 1 — League Configuration (`/leagues/create`)**:
  - Configurable league name, number of teams (`2–40`), format (`Single Round Robin` or `Double Round Robin`), gender (`Men`, `Women`, `Mixed`), team type (`Club` or `Country`), star rating range (`0.5–5.0★`), optional country & division filters, customizable points (`Win`/`Draw`/`Loss`), 4th tie-breaker (`Head-to-Head`, `Most Wins`, `Most Away Goals`, `Fewest Goals Conceded`, `Alphabetical`), and public sharing toggle.
  - Live eligible team pool preview from the existing EA FC 27 dataset.
- **Stage 2 — Team Selection (`/leagues/<id>/setup`)**:
  - **Random Selection**: Draws unique teams matching league filters, supports locking/unlocking individual slots before re-randomizing, and single-team random replacement.
  - **Manual Selection**: Live search & filter browser across eligible teams with duplicate and category/gender safeguards.
  - **Confirmation & Roster Lock**: Explicit confirmation step required prior to fixture generation; once fixtures are generated, participating teams are permanently locked to preserve schedule and standings integrity.
- **Round-Robin Fixture Generation**:
  - Balanced Berger / circle-method scheduling supporting **Single Round Robin** ($N(N-1)/2$ matches) and **Double Round Robin** ($N(N-1)$ matches with reversed home/away legs).
  - Automatic **bye rounds** (`LeagueRound.bye_team`) for odd numbers of teams.
- **League Dashboard (`/leagues/<id>`)**:
  - **Overview**: Teams count, total fixtures, completed/remaining counts, completion percentage progress bar, and total goals.
  - **Dynamic League Standings**: Calculated dynamically from completed fixtures (`Pos`, `Team`, `P`, `W`, `D`, `L`, `GF`, `GA`, `GD`, `Pts`, recent `Form`) with configurable points and tie-breakers.
  - **Fixtures & Results**: Round-by-round schedule with status filters (`All`, `Upcoming`, `Completed`, `Postponed`, `Cancelled`), transactional inline score entry/editing/clearing, match date/status scheduling, and intra-round fixture reordering.
  - **Team Performance**: Per-team breakdown of record, goals, points, league position, and complete fixture history.
  - **League Statistics**: Total goals, average goals per match, highest-scoring match, top-scoring team, and best defensive team.
  - **Sharing, Archiving & Exports**: Public read-only share URL (`/leagues/share/<share_token>`), league archiving/restoring, and zero-dependency **Excel (`.xlsx`)** and **PDF (`.pdf`)** report exports.

---

## Tech Stack

- **Backend**: Python 3.7+ / 3.10+, Django `3.2.18`, `python-decouple`, `pytz`
- **Database**: SQLite 3 (WAL-safe, configured via `DATABASE_PATH` for production isolation)
- **Frontend**: Django Templates, Vanilla JavaScript (`static/js/`), Tailwind CSS `v3.4.19`
- **Testing**: Django `TestCase`, `StaticLiveServerTestCase`, Playwright browser E2E suite

---

## Project Structure

```text
fifamatchcreator/
├── config/                         # Django project settings, URLs, WSGI/ASGI
├── generator/                      # Core application
│   ├── fixtures/
│   │   └── teams_fc27.json         # Complete EA Sports FC 27 dataset (838 teams)
│   ├── management/commands/
│   │   └── seed_teams.py           # Idempotent FC 27 seeding & refresh command
│   ├── migrations/                 # Database schema migrations (0001 - 0004)
│   ├── services/
│   │   ├── history.py              # Match Generator history & exclusion management
│   │   ├── identity.py             # Visitor/session cookie context resolution
│   │   ├── league.py               # League workflow, round-robin, standings & stats
│   │   ├── league_export.py        # Pure-Python .xlsx and .pdf exporters
│   │   └── match_generator.py      # Shared team filtering & randomizer engine
│   ├── templates/generator/        # HTML templates & reusable partials
│   ├── tests/                      # Model, service, integration & Playwright E2E tests
│   ├── admin.py                    # Django Admin registrations
│   ├── models.py                   # Team, UserPreferences, Match Generator & League models
│   ├── urls.py                     # Page and JSON API URL routing
│   ├── views.py                    # Match Generator, History, Teams & MOTW views
│   └── views_leagues.py            # League Management pages, exports & JSON APIs
├── static/
│   ├── css/
│   │   ├── input.css               # Tailwind CSS source
│   │   └── styles.css              # Compiled minified CSS bundle
│   ├── img/                        # App logo SVG & stadium background
│   └── js/                         # Modular frontend scripts
├── cpanel_deployment_guide.md      # Production deployment guide (LiteSpeed + Passenger)
├── deploy_helper.py                # One-shot cPanel migration/seed/collectstatic helper
├── manage.py
├── package.json                    # Tailwind CSS dev dependency
├── passenger_wsgi.py               # Phusion Passenger WSGI entrypoint + static sync
├── requirements.txt                # Production Python dependencies
└── tailwind.config.js
```

---

## Local Development Setup

### Prerequisites
- Python `3.7+` (tested on Python `3.7.9` locally and `3.10.x` in production)
- Node.js & npm (optional, only needed when rebuilding Tailwind CSS)

### 1. Install Dependencies & Initialize Database

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_teams
```

### 2. Run the Development Server

```bash
python manage.py runserver
```

Visit [http://127.0.0.1:8000/match-generator](http://127.0.0.1:8000/match-generator) or [http://127.0.0.1:8000/leagues](http://127.0.0.1:8000/leagues).

### 3. Rebuilding Tailwind CSS (After UI/Template Edits)

```bash
npm install
npx tailwindcss -i ./static/css/input.css -o ./static/css/styles.css --minify
```

*(On Windows PowerShell where `npx.ps1` execution policy is restricted, run `node ./node_modules/tailwindcss/lib/cli.js -i ./static/css/input.css -o ./static/css/styles.css --minify`.)*

---

## Environment Variables

Copy `.env.example` to `.env` for production or custom local setups:

| Variable | Description | Default (Dev) |
|---|---|---|
| `SECRET_KEY` | Django secret key | Built-in insecure dev fallback |
| `DEBUG` | Enable debug mode (`True`/`False`) | `True` |
| `ALLOWED_HOSTS` | Comma-separated hostnames | `localhost,127.0.0.1,testserver` |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated trusted origins | `http://localhost:8000,http://127.0.0.1:8000` |
| `DATABASE_PATH` | SQLite database file path | `./db.sqlite3` |
| `CPANEL_SUBDOMAIN_ROOT` | Document root for static symlink in `deploy_helper.py` | `/home/zaharaf1/fifa.zaharaflowers.com` |

---

## Routes & API Overview

### Page Routes
- `/match-generator` — EA Sports FC 27 Match Generator
- `/match-of-the-week` — Weekly featured fixture & countdown
- `/teams` and `/teams/<slug>` — Full team directory & team details
- `/match-history` — Batch-grouped randomizer history & exclusion controls
- `/leagues` — All Leagues list (with status tabs & archive management)
- `/leagues/create` — Stage 1: League Configuration
- `/leagues/<league_id>/setup` — Stage 2: Random/Manual Team Selection & Confirmation
- `/leagues/<league_id>` — League Dashboard (Overview, Standings, Fixtures, Team Performance, Stats)
- `/leagues/share/<share_token>` — Public read-only league dashboard
- `/leagues/<league_id>/export/excel` & `/leagues/<league_id>/export/pdf` — Report downloads

### JSON API Endpoints
- `GET /api/filters/` — Cascading countries & divisions by gender and team type
- `POST /api/generate/` — Draw matches and record randomizer history/exclusions
- `POST /api/preferences/` — Persist visitor filter & exclusion settings
- `POST /api/history/delete-match/<match_id>/` & `POST /api/history/reset/` — Manage randomizer history
- `GET /api/leagues/eligible-teams/` — Query eligible teams with filters & search
- `POST /api/leagues/create/` & `POST /api/leagues/<id>/config/` — Create or update draft league config
- `POST /api/leagues/<id>/select-random/`, `replace-team/`, `toggle-lock/`, `add-team/`, `remove-team/`, `set-teams/`, `confirm-teams/`, `unlock-teams/`, `generate-fixtures/` — Team selection & schedule generation
- `POST /api/leagues/<id>/fixtures/<fixture_id>/result/`, `delete-result/`, `schedule/`, and `POST /api/leagues/<id>/fixtures/reorder/` — Result entry & fixture scheduling
- `POST /api/leagues/<id>/archive/`, `unarchive/`, `delete/` — League lifecycle actions

---

## Testing

Run the full test suite (unit, integration, export validation, and Playwright desktop/mobile E2E browser tests):

```bash
python manage.py test -v 2
```

Run only unit & integration tests (without browser automation):

```bash
python manage.py test generator.tests.test_models generator.tests.test_services generator.tests.test_views generator.tests.test_leagues -v 2
```

*(Note: Playwright browser E2E tests in `test_e2e_browser.py` and `test_leagues_e2e.py` require `playwright` and Chromium/Edge/Chrome installed; if no browser binary is available, they skip cleanly.)*

---

## Deployment

See [`cpanel_deployment_guide.md`](./cpanel_deployment_guide.md) for the complete cPanel LiteSpeed + Phusion Passenger deployment workflow, including external SQLite database isolation (`DATABASE_PATH`), `deploy_helper.py` migration/seeding, and automatic static file synchronization via `passenger_wsgi.py`.
