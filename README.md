# Facebook Ads Manager Extraction — PoC

A proof-of-concept that demonstrates automated extraction of Facebook Ads Manager
metrics through an [Octo Browser](https://octobrowser.net/) anti-detect profile.
The goal is to validate the *technical approach* — programmatic profile control,
CDP-attached automation, session-safe authentication, structured extraction, and
a clean delivery surface — before committing to a full product build.

The code is intentionally production-shaped at PoC scale: layered architecture,
typed exceptions, structured logging, persistence, and tests. Same shape as the
real product would have; just narrower scope.

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│  Presentation Layer                                     │
│  - FastAPI REST endpoints (/health, /extract, /runs)    │
│  - Minimal Jinja2 dashboard (single page)               │
└────────────────────┬────────────────────────────────────┘
                     │
┌────────────────────▼────────────────────────────────────┐
│  Service Layer (orchestration)                          │
│  - MetricsService: coordinates a full extraction run    │
│  - SessionService: profile lifecycle management         │
└────────┬───────────────────────┬────────────────────────┘
         │                       │
┌────────▼─────────┐   ┌─────────▼──────────────────────┐
│  Octo Client     │   │  Scraper                       │
│  - start/stop    │   │  - Playwright over CDP         │
│  - status        │   │  - Auth flow                   │
│  - WS endpoint   │   │  - Page object models          │
└────────┬─────────┘   └─────────┬──────────────────────┘
         │                       │
┌────────▼───────────────────────▼────────────────────────┐
│  Infrastructure                                         │
│  - Config (pydantic-settings)                           │
│  - Logging (structlog, JSON output)                     │
│  - Persistence (SQLite via SQLAlchemy)                  │
│  - Exceptions (typed exception hierarchy)               │
└─────────────────────────────────────────────────────────┘
```

Key design choices:

- **Octo owns the browser; we attach.** Playwright connects over CDP using the
  websocket Octo returns from `/profiles/start`. We never call `browser.close()`
  in a way that would terminate the profile.
- **Selectors are centralised.** When Facebook ships a DOM change, only
  `app/scraper/selectors.py` should need an update.
- **Exceptions are typed and mapped once.** A single FastAPI exception handler
  converts the `PocError` hierarchy into HTTP status codes; routes stay clean.
- **Persistence stores raw + parsed.** `metric_snapshots.raw_json` preserves the
  full extracted dict, so future schema additions don't require re-scraping.

---

## Setup

### Prerequisites

- Python 3.11+
- [Octo Browser](https://octobrowser.net/) desktop app installed and running
  - At least one profile created and signed into Facebook once (so the session
    cookie is persisted in the profile)
  - The local API enabled — by default it listens on `localhost:58888`
  - The profile UUID copied from the Octo UI

### Install

```bash
make install          # pip install -e ".[dev]" + playwright install chromium
cp .env.example .env  # then fill in OCTO_PROFILE_UUID and (optionally) OCTO_API_TOKEN
```

`.env` keys:

| Key                          | Required | Notes                                              |
| ---------------------------- | -------- | -------------------------------------------------- |
| `OCTO_API_URL`               | no       | Defaults to `http://localhost:58888/api`           |
| `OCTO_API_TOKEN`             | no       | Sent as `X-Octo-Api-Token` if set                  |
| `OCTO_PROFILE_UUID`          | **yes**  | Identifies the profile to drive                    |
| `FB_EMAIL` / `FB_PASSWORD`   | no       | Fallback only — prefer pre-warmed profile session  |
| `EXTRACTION_TIMEOUT_SECONDS` | no       | Default 60                                         |
| `DATABASE_URL`               | no       | Default `sqlite:///./poc.db`                       |
| `LOG_LEVEL`, `LOG_FORMAT`    | no       | `LOG_FORMAT=console` for dev, `json` for prod      |

---

## How to run

```bash
make verify   # confirm Octo + profile reachable BEFORE the demo
make run      # uvicorn on :8000
# or:
make demo     # verify then run
```

Then visit:

- Dashboard: <http://localhost:8000/>
- OpenAPI docs: <http://localhost:8000/docs>
- Health: <http://localhost:8000/health>

### REST endpoints

| Method | Path              | Purpose                                                  |
| ------ | ----------------- | -------------------------------------------------------- |
| GET    | `/health`         | Liveness + Octo reachability                             |
| POST   | `/extract`        | Trigger a synchronous extraction run                     |
| GET    | `/runs`           | List recent runs (newest first, default 20)              |
| GET    | `/runs/{id}`      | Run detail with its captured metrics                     |
| GET    | `/`               | Minimal dashboard (trigger button + recent runs + table) |

---

## Demo script

Walk-through to use in front of engineering leadership:

1. **Pre-check** (run from your terminal):
   ```bash
   make verify
   ```
   Expected:
   ```
   → Octo API URL : http://localhost:58888/api
   → Profile UUID : <uuid>
   ✓ Octo API reachable.
   ✓ Profile state: stopped
   All checks passed. Ready for the demo.
   ```
   This is the “we didn't faceplant in front of the manager” insurance.

2. **Start the app**:
   ```bash
   make run
   ```
   Watch the structured startup logs — point out the JSON shape and the
   per-run context binding (`run_id`, `profile_uuid`).

3. **Open the OpenAPI docs** at `/docs`. Show that schemas are typed end-to-end.

4. **Open the dashboard** at `/`. Click *Run extraction now*.
   - The Octo profile launches on the host.
   - Logs show: `profile_start_requested` → `cdp_connected` → `auth_check_passed`
     → `ads_manager_navigate` → `extraction_start` → `extraction_complete` →
     `profile_stop_requested`.
   - The dashboard reloads showing the captured table.

5. **Show resilience**: trigger a failure (e.g. stop Octo before clicking, or
   point `OCTO_PROFILE_UUID` at a non-existent profile). The run is recorded as
   `failed` with a typed error, and `artifacts/<run_id>/` contains a screenshot
   + HTML dump when the failure happens inside the page.

6. **Show observability**: `tail -f` the server logs, or pipe through `jq` if
   running with `LOG_FORMAT=json`. Every line in a run carries the same
   `run_id`, so a single grep gives you the full trace.

7. **Wrap with the limitations + path-to-production sections of this README.**

---

## Testing

```bash
make test
```

Coverage:

- `tests/test_octo_client.py` — HTTP behaviour mocked with `respx`. Covers
  happy path, already-running 409, idempotent stop, auth failure, transport
  failure, ping, and header propagation.
- `tests/test_metrics_service.py` — Full orchestration with Octo client,
  Playwright CDP, auth, and Ads Manager page all patched out. Verifies status
  transitions, persistence, and lifecycle ordering.
- `tests/test_selectors.py` — Structural sanity: every `CampaignMetrics` field
  must have a selector tuple, no empty entries, no typos.

`scripts/verify_octo.py` is a hand-run preflight, not a pytest test — keep it
that way so it never blocks CI on a missing Octo install.

---

## Project layout

```
fb-ads-poc/
├── app/
│   ├── main.py                 FastAPI entrypoint + exception mapping
│   ├── config.py               pydantic-settings, loaded from .env
│   ├── logging_config.py       structlog wiring + secret scrubbing
│   ├── exceptions.py           Typed PocError hierarchy
│   ├── api/
│   │   ├── routes.py           /health, /extract, /runs, /
│   │   └── schemas.py          Request/response pydantic models
│   ├── services/
│   │   ├── metrics_service.py  High-level orchestration
│   │   └── session_service.py  Octo profile lifecycle (context manager)
│   ├── octo/
│   │   ├── client.py           Sync httpx client with retry + auth
│   │   └── models.py           Pydantic models for Octo responses
│   ├── scraper/
│   │   ├── browser.py          CDP attach helper (context manager)
│   │   ├── auth.py             Login + session detection
│   │   ├── ads_manager.py      Page object for Ads Manager
│   │   └── selectors.py        Single source of truth for the DOM
│   ├── models/
│   │   ├── db.py               SQLAlchemy engine + session_scope
│   │   └── entities.py         ExtractionRun, MetricSnapshot
│   └── templates/
│       └── dashboard.html      One-page Jinja2 UI
├── tests/
├── scripts/verify_octo.py
├── .env.example
├── pyproject.toml
├── Makefile
└── docker-compose.yml
```

---

## Known limitations

- **2FA / checkpoint screens are not auto-solved.** They're detected and
  surfaced as `AuthenticationRequiredError` with HTTP 409. Production needs a
  manual-intervention path (notification + browser hand-off).
- **Selector fragility.** Facebook's DOM is unstable and uses obfuscated class
  names. The PoC uses test-ids and aria-labels where possible and falls back
  through a small chain per column, but a real product needs synthetic
  monitoring against canary profiles to detect drift early.
- **Single profile, no concurrency.** One Octo profile drives one extraction
  at a time. The synchronous endpoint blocks for the duration of the run.
- **No queuing.** `/extract` is fire-and-wait. Long-running or scheduled
  extractions would need a job queue.
- **No proxy/fingerprint rotation logic in code.** Octo provides the proxy and
  fingerprint per profile; this PoC trusts whatever the profile is configured
  with.
- **SQLite + sync everything.** Fine for a demo, not for a service handling
  many concurrent clients or accounts.
- **Facebook ToS.** Automated scraping of Ads Manager is in a gray zone under
  Meta's ToS. For a real product, prefer the Marketing API for everything it
  exposes, and reserve UI scraping for the gaps. Get legal sign-off.
- **Octo API shape may differ across versions.** The client is defensive about
  response envelopes but assumes `/profiles/start`, `/profiles/stop`,
  `/profiles/{uuid}` endpoint shapes. Pin against the version you're deploying
  to.

---

## Path to production

What changes for the real build:

| Area              | PoC                              | Production                                                      |
| ----------------- | -------------------------------- | --------------------------------------------------------------- |
| Extraction model  | Sync, one request = one run      | Async job queue (Celery / Arq / Temporal) + worker pool         |
| Profile pool      | Single profile from `.env`       | Pool with leasing, health, cooldown, automatic retirement       |
| Scheduling        | Manual via UI / `POST /extract`  | Cron-style + on-demand triggers per account                     |
| Source of truth   | UI scrape only                   | Marketing API for everything available; UI scrape for the gaps  |
| Secrets           | `.env` file                      | Secret manager (Vault, AWS SSM, Doppler); short-lived creds     |
| Persistence       | SQLite                           | Postgres with proper migrations (Alembic), time-series store for metrics |
| Observability     | Structured logs to stdout        | Logs + metrics + traces shipped to OTEL; SLO dashboards         |
| Anti-detect ops   | Trust whatever Octo profile has  | Profile rotation, behavioural variance, proxy quality SLOs      |
| Failure handling  | Screenshot + HTML on scraper err | Same + auto-ticket + selector drift alerts                      |
| Authentication    | Persisted session, password fallback | Hand-off to human-in-the-loop for any challenge; vaulted sessions |
| Multi-tenancy     | Single account                   | Per-tenant isolation, RBAC, audit log                           |
| Frontend          | One Jinja page                   | Proper SPA with filtering, charts, alerts                       |
| Testing           | Unit + selector sanity           | + Live smoke against canary profile, contract tests for Octo    |

---

## License & compliance

Internal proof of concept. Do not point at production advertiser accounts
without legal sign-off. The `.env` file is gitignored — keep credentials out
of source control.
