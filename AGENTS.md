# Notes for AI / automation

**Read this file first** before making changes in this repository.

## Read order

| Order | File | Why |
|-------|------|-----|
| 1 | [AGENTS.md](AGENTS.md) | This file — project map, conventions, boundaries |
| 2 | [README.md](README.md) | Product overview, links to official docs |
| 3 | [docs/index.md](docs/index.md) | Documentation home (MkDocs source) |
| 4 | [mkdocs.yml](mkdocs.yml) | Site nav and build config |
| 5 | Topic docs under [docs/](docs/) | get-started, using, scheduler, reference, internals |
| 6 | [docs/scheduler/index.md](docs/scheduler/index.md) and [docs/internals/redis-rpc.md](docs/internals/redis-rpc.md) | How the scheduler talks to the app, in both connectivity modes (when touching scheduler integration) |
| 7 | [docs/internals/](docs/internals/) | Technical design, Redis RPC, timezone cache |
| 8 | [dev-docs/](dev-docs/) | Internal, unpublished maintainer notes (ADRs, repository layout, docs conventions, improvement notes) |

Official user documentation: <https://btu.datahenge.com/>

## What this is

**Background Tasks Unleashed (BTU)** is a [Frappe Framework](https://frappeframework.com) app for scheduling and running Python background tasks. It replaces Frappe's built-in Scheduled Job Types with cron-based schedules, full standard-output logging, email notifications, and an external scheduler daemon.

- **Branch:** (see current git branch)
- **Python Version:** (see [pyproject.toml](pyproject.toml))
- **Publisher:** Datahenge LLC — maintainer Brian Pond
- **License:** MIT

## Related projects (separate repos)

BTU is **one product, two required components**. User docs are unified at btu.datahenge.com; code stays in separate repos.

| Project | Purpose |
|---------|---------|
| [btu_scheduler_py](https://github.com/Datahenge/btu_scheduler_py) | **Canonical** Python scheduler daemon |
| [btu_scheduler_daemon](https://github.com/Datahenge/btu_scheduler_daemon) | Rust scheduler — **retired** |

The scheduler reaches the app in one of two connectivity modes. **Direct mode** (the default): it reads the site database and receives commands over Redis RPC ([docs/internals/redis-rpc.md](docs/internals/redis-rpc.md)). **Webserver mode:** it talks only to the Frappe web server, through the endpoints in `btu/btu_api/endpoints.py`, restricted to the **BTU Scheduler** role. Site config key `btu_scheduler_connectivity_mode` must match the scheduler's `BTU_SCHEDULER_CONNECTIVITY_MODE`. See [docs/scheduler/index.md](docs/scheduler/index.md).

## Repository layout

```
btu/                          # Python package root (Frappe app)
├── hooks.py                  # Frappe hooks (scheduler_events, fixtures, before_job)
├── __init__.py               # Version; re-exports btu.utils and rq_admin shims
├── logging.py                # BTU logger configuration
├── utils/                    # Shared helpers (Result, dates, cron, messaging)
├── samples/                  # Example BTU Task target functions
├── diagnostics/              # bench execute smoke tests (not production tasks)
├── tests/                    # Cross-module unit tests
├── btu_core/                 # Core DocTypes and task execution
├── btu_api/                  # Scheduler daemon API (Redis RPC client, webserver-mode endpoints)
├── patches/                  # Migration patches
├── fixtures/                 # Exported Workspaces
└── config/                   # Desktop module config

docs/                         # MkDocs source → https://btu.datahenge.com/
mkdocs.yml                    # Documentation site configuration
```

Frappe modules (see [btu/modules.txt](btu/modules.txt)): `btu_core`, `btu_api`.

## Architecture (short)

1. **BTU Task** — defines a callable Python function path and arguments.
2. **BTU Task Schedule** — binds a Task to a cron expression (with timezone support).
3. **BTU Task Log** — records execution output, status, and timing.
4. **RQ (Redis Queue)** — Frappe workers execute tasks via `run_task_by_id` in `task_runner.py`.
5. **Scheduler daemon** (required for recurring schedules) — [btu_scheduler_py](https://github.com/Datahenge/btu_scheduler_py); controlled via Redis RPC (direct mode) or HTTP polling (webserver mode). See [docs/internals/technical-design.md](docs/internals/technical-design.md).

Key hook in [btu/hooks.py](btu/hooks.py):

- `scheduler_events` — cron job every 5 minutes to detect timed-out in-progress logs
- `before_job` — suppresses deprecation warnings in workers
- `fixtures` — exports BTU_Core Workspaces

## Development conventions

- **Match existing style** in each file (this codebase uses tabs in many Python files).
- **Frappe patterns:** DocTypes live in `doctype/<name>/` with `.json`, `.py`, and optional `.js` files.
- **Minimize scope:** BTU is a focused scheduling app — avoid unrelated refactors or new abstractions.
- **Result type:** Use `btu.Result` for functions that return success/failure with a message.
- **Logging:** BTU tasks use the `btu` logger; level is controlled by `BTU_LOG_LEVEL` env var and `BTU Configuration.force_debug_mode`.
- **Patches:** Add data migrations in [btu/patches.txt](btu/patches.txt) under `btu/patches/`.
- **Tests:** DocType tests live alongside DocTypes (`test_<doctype>.py`). Cross-module tests live in `btu/tests/`. Run via bench, not standalone pytest.
- **Do not** add cross-dependencies on other custom Frappe apps unless explicitly requested.

## Editor setup

Open [btu.code-workspace](btu.code-workspace) in VS Code / Cursor — **BTU + Frappe** (bench layout: `apps/btu`, `apps/frappe`, `env/bin/python`).

Optional cross-repo workspace: copy [btu-full.code-workspace.example](btu-full.code-workspace.example) to gitignored `btu-full.code-workspace` and set the scheduler folder path.

Docs: `pip install -e ".[docs]"` then `mkdocs serve`. See [dev-docs/contributing-docs.md](dev-docs/contributing-docs.md).

Ruff lint/format settings extend [../frappe/pyproject.toml](../frappe/pyproject.toml).

## Bench commands (typical)

```bash
bench --site <site> migrate
bench --site <site> run-tests --app btu
bench --site <site> console
bench restart
```

## Testing on a local bench

Traps that cost real time while testing BTU (2026-12-12). Check these before blaming BTU.

- **One web server serves one site.** Frappe's development web server (`bench serve`, which
  `bench start` runs) serves only the bench's **default site** and ignores the `Host` header. On a
  bench with more than one site, requests meant for a test site reach the default site instead.
  Symptom: a valid API token gets a bare 401. Fix: serve the test site on its own port, with
  `bench --site <site> serve --port <port>`, and point the scheduler there. (Production, behind
  nginx, routes by `Host` and doesn't have this problem.)
- **Set the time zone first.** `bench new-site` without the setup wizard leaves System Settings'
  time zone blank. Frappe then silently uses Asia/Kolkata (BTU's `btu.temporal.site_timezone()`
  raises instead), and records created meanwhile (including Frappe's Scheduled Job Types) get
  timestamps hours off. Frappe considers those jobs not yet due, so none run. Set it in System
  Settings right after creating the site (it's a System Settings field, not a site config key).
- **One Frappe scheduler per bench.** Frappe's scheduler process takes a lock file,
  `config/scheduler_process`, and quietly exits if another process holds it. After stopping a
  bench, check that no old `bench schedule` process survived.
- **Other benches.** A different bench on the same machine is fine if its ports differ (see each
  bench's `sites/common_site_config.json`). Check with `ss -ltn` before `bench start`.
- **Restarting does not clear the cache; always clear it too (2026-12-23).** Frappe keeps compiled
  form scripts (a DocType's `.js`) and DocType metadata in Redis (`redis_cache`), and that cache
  survives a restart of the web server and the workers. After changing a DocType's `.js` or `.json`,
  the server keeps sending the old script, so a new button or field does not appear even though the
  file on disk is right. Every time you restart a local bench, also run
  `bench --site <site> clear-cache`, then hard-refresh the browser (`Ctrl+Shift+R`), which keeps its
  own copy. Check what the server really sends by fetching
  `/api/method/frappe.desk.form.load.getdoctype?doctype=<DocType>` and looking in `docs[0].__js`.
- **Unit tests without a site.** Most of `btu/tests/` needs no database. Run them with the bench's
  Python from a folder that has a `../logs` directory (Frappe's logger expects one), with BTU on
  `PYTHONPATH`.

## Boundaries — do not change without explicit request

- Version numbers in [btu/__init__.py](btu/__init__.py) and git tags
- LICENSE or copyright headers
- Unrelated DocType JSON field changes (schema migrations need care)

## Cursor rules

Project-specific agent rules live in [.cursor/rules/](.cursor/rules/). They supplement this file with always-on or file-scoped guidance.
