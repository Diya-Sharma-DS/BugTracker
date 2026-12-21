# Bug Tracker

A modular-monolith issue tracker: Flask, PostgreSQL with pgvector, a REST API, role-based
access control, and ML-assisted triage that people can review and override.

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

## Try the triage

1. Sign in as `reporter`, report a bug and leave category and severity blank.
2. Sign in as `dev`, open it, and accept or override the suggestion.
3. Report "Firefox login page shows nothing" and look at *Possible duplicates*.

## Boards and views

**All bugs** is a board. The Table view groups bugs by status, with coloured status and severity cells and a severity bar under each group. Developers and admins can change a status straight from the cell. The Kanban view shows the same bugs as columns; developers and admins drag a card to another column. Both use the same transition rules as the detail page (a closed bug can only be reopened), and a move the rules forbid is put back with a message. Drag and drop needs a mouse; on a touch screen use the Table view's status cell.

**Due dates and the Calendar.** Developers and admins set a due date from the Table view's Due cell, from the bug's detail page, or by dragging a bug in the Calendar. A bug that is past due and not closed is flagged **Overdue** in the Table, on its Kanban card and in the Calendar, and the dashboard and sidebar link to an Overdue list. The Calendar view shows a month at a time (Monday first), and keeps whatever filters you set. Bugs without a due date wait in a list beside it; drag one onto a day to schedule it, or drag a scheduled bug back onto the list to remove its date. Days are counted in UTC.

The sidebar has shortcuts for *Reported by me*, and for developers *Assigned to me* and *Awaiting review*.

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
  web/         server-rendered pages (HTTP only)
  services/    business logic and the triage policy
  security/    tokens, authentication, permission rules
  ml/          embeddings, classifier, duplicate ranking, baselines, seed data
  models.py    SQLAlchemy models      schemas.py   input validation
  errors.py    exception handling     observability.py  logs, metrics, health
migrations/    Alembic                evaluation/  reproducible ML benchmarks
tests/         unit and integration   deploy/      AWS (Terraform)
```

Dependencies point inwards: `api`/`web` → `services` → `models`/`ml`.

## Roles

| Action | reporter | developer | admin |
|---|:-:|:-:|:-:|
| Read, report, comment | ✓ | ✓ | ✓ |
| Edit title/description | own, while open | ✓ | ✓ |
| Attach files | own issues | ✓ | ✓ |
| Status, assignment, severity, category | | ✓ | ✓ |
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

## More

- [REST API](docs/API.md)
- [Deploying to AWS](docs/DEPLOYMENT.md)

## Security notes and limits

- Passwords are hashed with scrypt. API tokens are short-lived JWTs, revoked on logout.
- Web forms use CSRF tokens. The API accepts only `Authorization: Bearer`.
- Login is rate limited per client address, in memory, so run one application process.
- Not included: password reset, email verification, multi-factor login, and malware
  scanning of attachments.

Licensed under GPL-3.0 (see `LICENSE`).
