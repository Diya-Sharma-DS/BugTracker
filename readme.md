# Bug Tracker

[![CI](https://github.com/Diya-Sharma-DS/BugTracker/actions/workflows/ci.yml/badge.svg)](https://github.com/Diya-Sharma-DS/BugTracker/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)

An issue tracker that takes a bug from first report to closed. Report a bug and a model
suggests a category and flags likely duplicates. Your team reviews it, assigns an owner, sets
a due date, and moves it across a Table, Kanban or Calendar board. **People always have the
final say.**

Built with Flask, PostgreSQL with pgvector, scikit-learn and MiniLM embeddings. It starts with
one Docker command.

![The dashboard of a sample project](bugtracker/web/static/landing/dashboard.webp)

*The screenshots in this README show a sample project with invented data.*

## What it does

**Work with bugs**

- Three views of the same bugs: **Table**, **Kanban** and **Calendar**, with filters, sorting
  and search.
- **Due dates** with an **Overdue** flag, an Overdue list, and drag-to-reschedule in the
  Calendar.
- Owners, comments, file attachments and CSV export.
- A **dashboard** with a status chart, severity and category bars, a list of what is overdue
  or due soon, and the most recent bugs.

**Triage that suggests, never decides**

- A classifier suggests a category and severity, with its confidence shown.
- Likely duplicates are ranked with pgvector embeddings.
- A person's choice is never overwritten. See [How triage behaves](#how-triage-behaves).

**Access and integration**

- Three roles (reporter, developer, admin) and a user admin page.
- A token-based [REST API](docs/API.md).
- A public landing page for signed-out visitors. Set `ALLOW_REGISTRATION=false` to close
  sign-up.

**Running it**

- Docker Compose for local use, Prometheus and Grafana for monitoring, Terraform for AWS,
  and GitHub Actions for tests and linting.

## Screenshots

<table>
  <tr>
    <td><img src="bugtracker/web/static/landing/table.webp" alt="Table view"><br><sub><b>Table.</b> Bugs grouped by status, with owner, severity and due date.</sub></td>
    <td><img src="bugtracker/web/static/landing/kanban.webp" alt="Kanban view"><br><sub><b>Kanban.</b> Drag a card to the next column.</sub></td>
  </tr>
  <tr>
    <td><img src="bugtracker/web/static/landing/calendar.webp" alt="Calendar view"><br><sub><b>Calendar.</b> Bugs on their due day. Drag one to reschedule it.</sub></td>
    <td><img src="bugtracker/web/static/landing/triage.webp" alt="A bug's triage suggestion and a possible duplicate" width="55%"><br><sub><b>Triage.</b> A suggestion with its confidence, and a possible duplicate.</sub></td>
  </tr>
</table>

## Run it (Docker)

You need Docker Desktop (Windows/macOS) or Docker Engine with Compose.

1. Copy `.env.example` to `.env`.
2. Fill `SECRET_KEY`, `JWT_SECRET` and `POSTGRES_PASSWORD`. For each, use the output of
   `python -c "import secrets; print(secrets.token_hex(32))"`.
3. Start it. The first build downloads the 90 MB embedding model.

```bash
docker compose up --build -d --wait
docker compose exec web flask --app bugtracker seed-demo
```

`seed-demo` asks for a password (10+ characters) and creates `admin`, `dev` and
`reporter`, plus five sample issues. Open <http://localhost:8001>.

To create just a real admin instead:

```bash
docker compose exec web flask --app bugtracker create-user yourname you@example.com
```

**Monitoring:** set `GRAFANA_PASSWORD` in `.env`, run
`docker compose --profile monitoring up -d`, then open <http://localhost:3000>
(user `admin`). Prometheus is on port 9090.

## Settings

Set these in `.env` (Docker) or in your host's environment settings.

| Setting | What it does |
|---|---|
| `APP_ENV` | `development` by default. Use `production` on a deployed site. `seed-demo` refuses to run in production. |
| `SECRET_KEY`, `JWT_SECRET` | Sign session cookies and API tokens. Use different random values in each environment. |
| `POSTGRES_PASSWORD` | The database password for the Docker setup. Letters and digits only. |
| `DATABASE_URL` | The database connection, for hosts that provide their own PostgreSQL (needs pgvector). |
| `ALLOW_REGISTRATION` | `true` by default. `false` hides the sign-up links and closes registration. |
| `AUTO_APPLY_SEVERITY` | `false` by default. See [How triage behaves](#how-triage-behaves). |
| `GRAFANA_PASSWORD` | The admin password for the optional monitoring dashboards. |

Never commit `.env`. It is already in `.gitignore`.

## Try the triage

1. Sign in as `reporter`, report a bug and leave category and severity blank.
2. Sign in as `dev`, open it, and accept or override the suggestion.
3. Report "Firefox login page shows nothing" and look at *Possible duplicates*.

## Boards and views

**All bugs** is a board with three views. The sidebar also has shortcuts for *Reported by me*
and *Overdue*, and for developers *Assigned to me* and *Awaiting review*.

- **Table** groups bugs by status, with coloured status and severity cells and a severity bar
  under each group. Developers and admins change a status or a due date straight from the
  row.
- **Kanban** shows the same bugs as columns. Developers and admins drag a card to another
  column. Both views use the same transition rules as the detail page (a closed bug can only
  be reopened), and a move the rules forbid is put back with a message.
- **Calendar** shows one month at a time, Monday first, and keeps whatever filters you set.
  Bugs without a due date wait in a list beside it. Drag one onto a day to schedule it, or
  drag a scheduled bug back onto the list to remove its date.

**Due dates.** Developers and admins set a due date from the Table, from the bug's detail
page, or by dragging in the Calendar. A bug that is past due and not closed is flagged
**Overdue** in the Table, on its Kanban card and in the Calendar. Days are counted in UTC.

**Dashboard.** Counts by status, severity and category link to the matching filtered list. A
list shows open bugs that are overdue or due in the next 7 days, soonest first.

**Limits.** Drag and drop needs a mouse; on a touch screen use the Table's status and date
cells. The Calendar shows at most 100 bugs a month.

## Roles

| Action | reporter | developer | admin |
|---|:-:|:-:|:-:|
| Read, report, comment | ✓ | ✓ | ✓ |
| Edit title/description | own, while open | ✓ | ✓ |
| Attach files | own issues | ✓ | ✓ |
| Status, assignment, severity, category, due date | | ✓ | ✓ |
| Review predictions and duplicates, export CSV | | ✓ | ✓ |
| Delete issues, manage users | | | ✓ |

Every signed-in user can read every issue, including security reports.

## How triage behaves

- A value chosen by a person is never overwritten.
- The model **never assigns `critical`**. A possible critical is queued for a person.
- Category is applied automatically only at 50% confidence or more.
- Severity is a suggestion only (`AUTO_APPLY_SEVERITY=false`).
- Duplicates are suggestions only. Nothing is closed without a confirmation.
- If a model fails, the bug report is still saved.

Retrain from the seed set plus human-reviewed issues:
`docker compose exec web flask --app bugtracker train`.
Measured performance and its limits are in [docs/EVALUATION.md](docs/EVALUATION.md).

## REST API

Send JSON and authenticate with `Authorization: Bearer <access_token>`.

```bash
# 1. Sign in. The response contains an access_token.
curl -X POST http://localhost:8001/api/v1/auth/login \
  -H "Content-Type: application/json" -d '{"username":"dev","password":"..."}'

# 2. Use it. For example, list overdue bugs, soonest first.
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8001/api/v1/issues?overdue=true&sort=due_date"
```

Every issue reports `due_date` and `overdue`. The list can be filtered by status, category,
severity, owner, `overdue`, `unscheduled`, `due_from` and `due_to`. All endpoints are in
[docs/API.md](docs/API.md).

## Deploying

- **AWS** with Terraform: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
- **Another host:** point `DATABASE_URL` at a PostgreSQL database that has the `pgvector`
  extension, set the secrets above, and set `APP_ENV=production`.

**Database changes.** The Docker image applies migrations when it starts. A host that does
not (for example a serverless one) needs this run against its database *before* you deploy a
release that adds a migration:

```bash
flask --app bugtracker db upgrade
```

The latest migration, `0002`, adds due dates.

## Run the tests

Tests need PostgreSQL with pgvector. They **erase** the database they point at, and refuse
any database whose name does not end in `_test`.

```bash
docker run -d --name bt-test -p 5433:5432 -e POSTGRES_USER=bugtracker \
  -e POSTGRES_PASSWORD=bugtracker -e POSTGRES_DB=bugtracker_test pgvector/pgvector:pg16

python -m venv .venv
source .venv/bin/activate            # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

# PowerShell: $env:TEST_DATABASE_URL = "postgresql+psycopg://..."
export TEST_DATABASE_URL=postgresql+psycopg://bugtracker:bugtracker@localhost:5433/bugtracker_test
python scripts/download_model.py     # optional; without it one MiniLM test is skipped
pytest --cov
ruff check . && ruff format --check .
```

Use Python 3.12 outside Docker; newer versions have not been tested.

## Layout

```
bugtracker/
  api/         REST routes and serialisers (HTTP only)
  web/         server-rendered pages, styles, fonts and landing-page screenshots (HTTP only)
  services/    business logic, the triage policy and the calendar's month maths
  security/    tokens, authentication, permission rules
  ml/          embeddings, classifier, duplicate ranking, baselines, seed data
  models.py    SQLAlchemy models      schemas.py   input validation
  errors.py    exception handling     observability.py  logs, metrics, health
migrations/    Alembic                evaluation/  reproducible ML benchmarks
tests/         unit and integration   deploy/      AWS (Terraform)
```

Dependencies point inwards: `api`/`web` → `services` → `models`/`ml`.

## Security notes and limits

- Passwords are hashed with scrypt. API tokens are short-lived JWTs, revoked on logout.
- Web forms use CSRF tokens. The API accepts only `Authorization: Bearer`.
- Pages are served with a strict content security policy (`default-src 'self'`), so fonts and
  images come from the app itself. The landing page bundles the Inter font (SIL OFL 1.1; see
  `bugtracker/web/static/fonts/LICENSE-Inter.txt`).
- Login is rate limited per client address, in memory, so run one application process.
- Not included: password reset, email verification, multi-factor login, and malware
  scanning of attachments.

Licensed under GPL-3.0 (see `LICENSE`).
