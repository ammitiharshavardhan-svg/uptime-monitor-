# AI Collaboration Log

## AI tech stack

- **Assistant:** Claude (Claude Sonnet 4.6), used directly in chat to design,
  generate, and revise the full stack in one sitting — backend, frontend,
  Docker setup, and this log itself.
- No separate IDE-integrated tool (Cursor/Copilot) was used for this pass;
  everything below was generated as complete files from chat and dropped
  into the repo as-is, then read back and reasoned about before committing.

## The prompts that shipped it

These are close to the actual prompts used, lightly trimmed:

1. **Backend skeleton:**
   > "Build a FastAPI backend for a simple uptime monitor. Endpoints to
   > register a URL, list URLs with their latest status, get a URL's check
   > history, and delete a URL. A background task should ping every
   > registered URL on an interval and store status code, response time in
   > ms, up/down, and timestamp in SQLite. Keep it to a few files, no ORM,
   > MVP scale — a few dozen URLs checked roughly every minute."

2. **Frontend dashboard:**
   > "Now a frontend that lists those URLs with status pills (up/down),
   > response time, and last-checked time, polling the API every few
   > seconds. No React/build step — plain HTML/CSS/JS served by nginx,
   > and have nginx proxy /api/* to the backend container so there's no
   > CORS configuration to get wrong. Give it a real visual identity, not a
   > default admin-template look — this is a monitoring tool, so lean into
   > that (e.g. a literal pulse/heartbeat motif for the 'up' state) rather
   > than a generic dashboard theme."

3. **Containerization:**
   > "Write Dockerfiles for both services and a docker-compose.yml so the
   > whole thing comes up with one `docker compose up`. Backend needs a
   > persisted volume for the SQLite file. Frontend container should be
   > nginx serving static files plus reverse-proxying /api to the backend
   > service by its compose service name."

4. **Verification + deployment docs:**
   > "Write the README's testing section so it's copy-pasteable: one URL
   > that resolves and is reachable, one that doesn't, and what the
   > dashboard/API should show for each. Then add a short, clearly
   > hypothetical Terraform sketch for deploying this to AWS — ECS Fargate
   > for both containers, swap SQLite for RDS since Fargate tasks don't
   > share disk. Keep it illustrative, not a complete applyable config."

## Course corrections

Two real ones from this build, both architectural rather than syntax bugs:

1. **Sync HTTP calls inside an async API.** The first draft of the ping
   logic used the `requests` library (`requests.get(url, timeout=10)`)
   called directly from inside FastAPI's async route handlers and the
   scheduler loop. `requests` is blocking, so a single slow/unreachable URL
   would stall the *entire* event loop — including unrelated API requests
   from the dashboard — for up to the full timeout. Caught this by tracing
   through what happens when 20+ URLs are checked back-to-back instead of
   concurrently. Fix: switched the whole check path to `httpx.AsyncClient`
   and ran all checks in a cycle concurrently via `asyncio.gather`, so one
   dead URL no longer delays the others or blocks the API from answering
   dashboard polls. This is `app/monitor.py` and `app/scheduler.py` as
   written now.

2. **Per-URL background threads instead of one loop.** An earlier
   structure spun up a `threading.Timer` per registered URL to "schedule"
   its own recurring check. It looked fine for 2–3 URLs but doesn't reflect
   how the MVP is actually meant to scale ("a few dozen URLs"): every add
   leaks another long-lived thread, there's no clean way to cancel a timer
   that's mid-sleep when its URL gets deleted, and SQLite writes from many
   threads at once is exactly the kind of incidental complexity the brief
   says to avoid. Replaced it with the single `scheduler_loop` asyncio task
   in `app/scheduler.py` that re-reads the URL list from the database every
   cycle and fans out concurrent checks — simpler, and deleting a URL just
   means it's absent from the next cycle's query, no cancellation logic
   needed.

3. **Minor, but worth naming:** the first cut of the frontend assumed the
   backend would be reachable at `http://localhost:8000` hardcoded into
   `app.js`, which works locally but breaks the moment the backend's
   published port changes or the app is deployed where the frontend can't
   reach `localhost:8000` from the browser. Fixed by routing all frontend
   calls through a relative `/api` path and having nginx reverse-proxy that
   to the backend container over the compose network — this is also what
   makes CORS configuration unnecessary in the deployed topology, not just
   locally.
