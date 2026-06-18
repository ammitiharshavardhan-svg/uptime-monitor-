# Pulse — a small uptime monitor

Registers URLs, pings each one on a schedule, and shows whether it's up or
down with the latest response time. Built as a strict MVP: two containers,
one command to run it, SQLite on disk, no auth, no multi-tenant anything.

```
uptime-monitor/
├── backend/         FastAPI service: registers URLs, runs the scheduler, persists checks
├── frontend/         Static dashboard (vanilla HTML/CSS/JS) served by nginx, which
│                      also reverse-proxies /api/* to the backend
├── docker-compose.yml
├── README.md          you are here
└── AI_LOG.md          AI collaboration log for this assignment
```

## 1-line setup

```bash
docker compose up --build
```

Then open:
- Dashboard: **http://localhost:3000**
- API directly (optional): **http://localhost:8000/api/urls**

First boot takes a few seconds while both images build. The backend creates
its SQLite file on startup; check history is persisted in a named Docker
volume (`backend_data`) so it survives `docker compose down` (not
`docker compose down -v`).

No `.env` file or API keys are required for the MVP.

## How it works

- **Backend** (`/backend`): FastAPI app exposing `POST /api/urls`,
  `GET /api/urls`, `DELETE /api/urls/{id}`, `GET /api/urls/{id}/history`, and
  `POST /api/urls/{id}/check` (manual re-check). A background `asyncio` task
  started in FastAPI's lifespan hook wakes up every `CHECK_INTERVAL_SECONDS`
  (default 60s, see `docker-compose.yml`) and pings every registered URL
  concurrently with `httpx`. Each result — status code, response time in ms,
  up/down, and any error — is written to a `checks` table in SQLite.
- **Frontend** (`/frontend`): a single static page with no build step. It
  polls `GET /api/urls` every 5 seconds and renders each URL's current
  status, latest response time, HTTP code, and last-checked time. nginx
  serves the static files and proxies `/api/*` to the backend container, so
  the browser only ever talks to one origin.
- A new URL is checked **immediately** on registration (in addition to the
  recurring schedule), so you see a real status right away instead of
  waiting up to 60 seconds.

## Verifying up/down detection

This is the test the assignment asks us to make reproducible:

1. Run `docker compose up --build` and open http://localhost:3000.
2. Add a **healthy** URL: type `https://example.com` into the form and click
   **Watch this URL**. Within a second or two it should show a green **UP**
   pill, an HTTP code (200), and a response time in ms.
3. Add a **broken** URL: type `https://this-domain-does-not-exist-aaa111.com`
   (or any URL that won't resolve — `http://localhost:9` also works, nothing
   listens there) and click **Watch this URL**. It should show a red
   **DOWN** pill with no HTTP code, and a short error reason (e.g. "Request
   timed out" or a DNS failure) under the "Last checked" column.
4. To see the recurring check fire instead of only the on-add check, leave
   the tab open for ~60 seconds (`CHECK_INTERVAL_SECONDS`) and watch the
   "Last checked" timestamp update on its own — or click the row's `×`
   button to remove it and re-add it.
5. The same can be verified without the UI, against the API directly:

   ```bash
   curl -X POST http://localhost:8000/api/urls \
     -H "Content-Type: application/json" \
     -d '{"url": "https://example.com", "name": "example"}'

   curl -X POST http://localhost:8000/api/urls \
     -H "Content-Type: application/json" \
     -d '{"url": "http://localhost:9", "name": "dead port"}'

   curl http://localhost:8000/api/urls
   ```

   The second `curl http://localhost:8000/api/urls` response should show
   `"is_up": true` for the example.com entry and `"is_up": false` (with an
   `error_message`) for the dead-port entry.

## Configuration

| Variable | Default | Where |
|---|---|---|
| `CHECK_INTERVAL_SECONDS` | `60` | `docker-compose.yml`, backend env |
| `DB_PATH` | `/app/data/monitor.db` | backend env |

## Deployment sketch (light)

This MVP maps almost 1:1 onto a small AWS setup: the two containers become
two ECS Fargate services behind an Application Load Balancer, and SQLite is
swapped for a managed Postgres instance since Fargate tasks don't share a
local disk (this is the one piece of the local architecture that wouldn't
survive multi-instance deployment as-is — see `AI_LOG.md`).

```
Route 53 → ALB (HTTPS) ─┬─ /          → frontend service (nginx, Fargate)  → static assets
                          └─ /api/*     → backend service (FastAPI, Fargate) → RDS Postgres (checks, urls)
                                                                  ↑
                                                    backend's own asyncio
                                                    scheduler task keeps
                                                    pinging on its interval
```

Hypothetical Terraform sketch (illustrative, not a complete/applyable
config — no state backend, variables, or security group rules shown):

```hcl
resource "aws_ecs_cluster" "pulse" {
  name = "pulse-mvp"
}

resource "aws_ecs_service" "backend" {
  name            = "pulse-backend"
  cluster         = aws_ecs_cluster.pulse.id
  task_definition = aws_ecs_task_definition.backend.arn
  desired_count   = 1
  launch_type     = "FARGATE"
  network_configuration {
    subnets         = var.private_subnet_ids
    security_groups = [aws_security_group.backend.id]
  }
}

resource "aws_ecs_service" "frontend" {
  name            = "pulse-frontend"
  cluster         = aws_ecs_cluster.pulse.id
  task_definition = aws_ecs_task_definition.frontend.arn
  desired_count   = 1
  launch_type     = "FARGATE"
  network_configuration {
    subnets         = var.public_subnet_ids
    security_groups = [aws_security_group.frontend.id]
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.frontend.arn
    container_name    = "frontend"
    container_port    = 80
  }
}

resource "aws_db_instance" "checks_db" {
  identifier        = "pulse-mvp-db"
  engine            = "postgres"
  instance_class    = "db.t4g.micro"
  allocated_storage = 20
  db_name           = "pulse"
  username          = "pulse_app"
  password          = var.db_password # pull from Secrets Manager in practice
  skip_final_snapshot = true
}
```

Notes:
- Backend gets the Postgres connection string via an environment variable
  (mirrors `DB_PATH` locally) and ECS task secrets in real life rather than
  a plain Terraform variable.
- `desired_count` would go to 2+ once the database swap is done, since
  that's what removes the single-writer SQLite assumption.
- A scheduled re-check could alternatively move to an EventBridge rule
  triggering a Lambda/Fargate task instead of an in-process asyncio loop,
  which would also let the check fleet scale independently of the API —
  not needed at "a few dozen URLs" scale, but the natural next step.
