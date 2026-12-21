# REST API (`/api/v1`)

Send JSON. Authenticate with `Authorization: Bearer <access_token>`.

```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" -d '{"username":"dev","password":"..."}'
```

| Method and path | Who | Success |
|---|---|---|
| `POST /auth/register` `{username,email,password}` | anyone | 201 |
| `POST /auth/login`, `POST /auth/refresh` `{refresh_token}` | anyone | 200 |
| `POST /auth/logout` (revokes all tokens), `GET /auth/me` | signed in | 204, 200 |
| `GET /issues` | signed in | 200 |
| `POST /issues` `{title,description,category?,severity?}` | signed in | 201 + `Location` |
| `GET /issues/{id}` | signed in | 200 |
| `PATCH /issues/{id}` `{title?,description?,category?,severity?,status?,assignee_id?,due_date?}` | see roles | 200 |
| `DELETE /issues/{id}` | admin | 204 |
| `GET`, `POST /issues/{id}/comments` `{body}` | signed in | 200, 201 |
| `DELETE /comments/{id}` | author, admin | 204 |
| `POST /issues/{id}/attachments` (multipart `file`) | owner, staff | 201 |
| `GET /attachments/{id}` | signed in | 200 |
| `POST /triage/preview` `{title,description}` (stores nothing) | signed in | 200 |
| `GET /issues/{id}/triage` | signed in | 200 |
| `POST /issues/{id}/triage/review` `{action:"accept"}` or `{action:"override",category?,severity?}` | developer, admin | 200 |
| `PATCH /issues/{id}/duplicates/{other}` `{status:"confirmed"\|"rejected"}` | developer, admin | 200 |
| `GET /stats` | signed in | 200 |
| `GET /issues/export.csv` | developer, admin | 200 |
| `GET /users`, `PATCH /users/{id}` `{role?,is_active?}` | admin | 200 |
| `GET /users/assignees` | developer, admin | 200 |

**Listing:** `page`, `per_page` (max 100), `sort` (`created_at`, `updated_at`, `severity`,
`status`, `title`, `due_date`; prefix `-` for descending), `status`, `category`, `severity`,
`assignee_id`, `reporter_id`, `unassigned`, `needs_review`, `q` (text search), `overdue` (past due
and not closed), `unscheduled` (no due date), `due_from` and `due_to` (ISO dates, inclusive).

**Due dates:** `due_date` is an ISO date (`2026-12-31`, from 2000 to 2100) or `null` to remove it.
Only developers and admins can set it. Every issue also reports `overdue`, which is true when the
due date is in the past (UTC) and the issue is not closed. Bugs without a due date sort last.

**Errors:** `{"error":{"code","message","request_id","details"?}}` with 400, 401, 403,
404, 405, 409 (conflict), 413, 415, 422 (validation), 429 or 500.

**Operations:** `GET /health/live`, `GET /health/ready`, `GET /metrics` (set
`METRICS_TOKEN` to require a bearer token).
