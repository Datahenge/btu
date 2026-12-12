# Plan: RQ monitor Pages in BTU

Status: **DRAFT. Claude's proposal (2026-12-12), not yet approved by Brian.** Nothing here is
decided. Decisions that are Brian's are listed at the end. Background research:
[`dev-docs/rq-monitor-research.md`](../rq-monitor-research.md). GitHub issue: #2.

## Goal

Give Frappe users a real view of their background job queues, **inside the Desk**: see every queue
and job, read a failure in full, and retry, cancel, or clean up, without installing, proxying, or
logging in to a separate tool. Built as Frappe Pages, using what a site already has: login, roles,
HTTPS, and Frappe's own Redis connection.

The bar: **at least what rq-dashboard does**, plus what only Frappe can add (site, user, and BTU
context), with Frappe's permissions.

## Non-goals (for now)

- A general Redis browser (keys, types, TTLs) like Another Redis Desktop Manager or Redis Commander.
  A small read-only Redis health panel is a later phase; browsing arbitrary keys isn't planned.
- Monitoring other job systems (Celery, ARQ).
- Editing a job's arguments before retrying it.

## Facts this plan depends on (checked 2026-12-12)

- **Frappe v16 ships RQ 2.6.1.** It provides everything needed: `registry.get_job_ids(start, end,
  desc)` and `queue.get_job_ids(offset, length)` for real paging; `Job.fetch_many()`;
  `FailedJobRegistry.requeue()`; `Job.cancel()`, `delete()`, `latest_result()`, `return_value()`,
  `get_meta()`, `get_status()`; `Queue.empty()` and `count`.
- **Frappe's helpers** (`frappe.utils.background_jobs`): `get_redis_conn()`, `get_queues()`,
  `get_queue_list()`, `get_workers()`. No new Redis configuration is needed.
- **Job IDs** on a Frappe bench are `<site>||<id>`. Frappe filters a site's jobs by that prefix.
  BTU stores the `<id>` part on BTU Task Log (`rq_job_id`), so a job can be linked to its Task Log.
- **Retention:** finished jobs' results stay in Redis for **10 minutes** (`RQ_RESULTS_TTL`), failed
  jobs for **7 days** (`RQ_JOB_FAILURE_TTL`); both configurable in site config. So Redis alone
  can't show history or trends.
- **Pickle:** Frappe uses RQ's default (pickle) serializer. Reading a job's function and arguments
  unpickles data from Redis, which can run code. Anyone who can write to Redis can already run code
  on the workers, so this adds no new attack, but it's a reason to keep the Pages to trusted roles.
- **Frappe's own screens** (RQ Job, RQ Worker, System Health Report): no retry, no search, shallow
  detail, and wrong ordering across pages (`RQJob.get_list()` sorts one page after slicing). Details
  in the research note.
- **Pages:** a Frappe Page is a folder `btu/btu_core/page/<name>/` holding `<name>.json` (title,
  module, **roles**), `<name>.js` (`frappe.pages["<name>"].on_page_load`), optional `.py`,
  `.css`, and templates. BTU already has an (empty) `btu_core/page/` package.

## Who can use it *(proposal)*

- **System Manager:** everything.
- A new role, **BTU Queue Viewer** (name open): read-only (overview, lists, detail, workers), no
  actions.
- Every server method checks the role itself (Page roles only hide the menu entry), the same way the
  scheduler endpoints use `frappe.only_for()`.
- **Multi-site benches:** a site sees only its own jobs (by ID prefix), like Frappe's RQ Job. An
  option for Administrator to see all sites' jobs is an open question.

## The Pages

One Page, `btu-queue-monitor` (name open), with tabs and deep-linkable routes
(`/app/btu-queue-monitor/jobs/failed/short`, `/app/btu-queue-monitor/job/<id>`).

### 1. Overview

- A grid: one row per queue (`short`, `default`, `long`, and custom queues), one column per state
  (queued, started, failed, deferred, scheduled, finished, canceled), each cell a count that links to
  that list.
- Workers summary: how many, busy versus idle, any with a stale heartbeat.
- The scheduler status BTU already knows (webserver mode's last poll, or the ping), and whether
  Frappe's scheduler is enabled.
- Auto-refresh every 5 seconds, with a pause button, and paused while the tab is hidden.

### 2. Jobs

- Filter by queue and state; real paging (newest first or oldest first) straight from Redis.
- Columns: when, job name (function, or `DocType.method` for Frappe document methods, as Frappe
  shows), queue, state, duration, the first line of the error, and the BTU Task when there is one.
- **Search:** by job name, by text in the arguments, by user, and by date range. Redis can't index
  these, so search scans job data. It scans at most N jobs (proposal: 5,000) per request, and says
  so when it stops early.
- **Bulk actions** on selected jobs, or on everything matching the filter: retry, delete, cancel.
  Every bulk action shows a count and asks for confirmation.

### 3. Job detail

- Everything RQ knows: ID, queue, state, created, queued, started, ended, duration, timeout, worker,
  origin, retries left, result and failure TTLs, metadata, dependencies (with whether each still
  exists), arguments (formatted JSON), return value, and the **full traceback**, readable and
  copyable.
- **BTU context:** for a BTU job (`run_task_by_id`), links to the BTU Task, the BTU Task Schedule,
  and the BTU Task Log (matched by `rq_job_id`).
- **Actions:** Retry, Cancel, Force Stop (for a running job, as Frappe offers), Delete. For a BTU
  job, **Run the Task again**, which goes through BTU (a new Task Log, emails) rather than replaying
  the old job.

### 4. Workers

- Each worker: name, queues, state, current job (linked), last heartbeat (flagged when stale),
  successful and failed counts, working time, birth date.

### 5. Redis health *(later phase, read-only)*

- From `INFO`: version, memory used and peak, connected clients, uptime.
- RQ's keys: how many, and memory used (`MEMORY USAGE`, sampled).
- `SLOWLOG GET`: the slowest recent commands.
- No key browser, and no writes.

### 6. Trends *(later phase)*

Redis forgets finished jobs after 10 minutes, so history must be kept by BTU. Two options (a
decision for Brian):

- **From BTU Task Logs:** run counts, failures, and durations per BTU Task over time. Free (the logs
  already exist), but BTU jobs only.
- **Snapshots:** a scheduled job saves per-queue, per-state counts, and per-function failure counts,
  every few minutes, into a small DocType, deleted after N days. Covers all jobs, at the cost of a
  table and a scheduled job.

## Actions and safety

| Action | RQ call | Allowed for | Notes |
|---|---|---|---|
| Retry one failed job | `FailedJobRegistry.requeue()` | System Manager | Replays the job as it was. |
| Retry all failed (in a queue, or matching the filter) | same, per job | System Manager | Count and confirm first. |
| Run a BTU Task again | BTU's `push_task_into_queue()` | System Manager | New Task Log and emails; respects one-run-at-a-time. |
| Cancel a queued or deferred job | `Job.cancel()` | System Manager | |
| Force Stop a running job | `send_stop_job_command()` | System Manager | As in Frappe's RQ Job; warns that it's abrupt. |
| Delete a job | `Job.delete()` | System Manager | |
| Empty a state's list (failed, finished, canceled) | registry removals | System Manager | Never for started jobs. |

- Every action is **recorded**: who, when, which jobs, and the result. *(Proposal: Frappe's Activity
  Log, so there's no new DocType; to confirm.)*
- No action works on another site's jobs.
- Large bulk actions run as a background job themselves, with a progress message.

## How it's built

**Server:** `btu/btu_api/queue_monitor.py` (name open), whitelisted methods, each starting with a
role check:

| Method | Returns |
|---|---|
| `get_overview()` | counts per queue and state; worker summary; scheduler status |
| `list_jobs(queue, state, start, length, order)` | one page of serialized jobs |
| `search_jobs(filters, max_scanned)` | matches, and whether the scan stopped early |
| `get_job(job_id)` | full detail, with BTU links |
| `list_workers()` | workers |
| `job_action(action, job_ids)` | per-job results |
| `get_redis_health()` | (later phase) |

Paging uses Redis directly (registry and queue ID ranges) and fetches only that page's jobs with
`Job.fetch_many()`, so the cost doesn't grow with the size of a registry.

**Client:** a Frappe Page: `frappe.ui.make_app_page`, plain JavaScript and Frappe's own UI pieces
(list layout, filters, dialogs, indicators), `frappe.call` for data. No build step and no new
framework, so it stays easy to read and change. Polling for updates first; Frappe's realtime events
are an option later.

**Borrowing:** rq-dashboard (BSD 2-Clause) is the closest model; where code is adapted, its
copyright notice and license go in the file header and in a `THIRD_PARTY_NOTICES.md`. Another Redis
Desktop Manager (MIT) is a source of ideas only.

## Testing

- **Unit tests** (no database) for serialization, ID-prefix filtering, paging maths, search limits,
  and BTU-link matching, with RQ objects mocked.
- **On a test site** (the existing `btu-test.localhost` works): create jobs in every state (succeed,
  fail, long-running, scheduled, dependent), then check every Page, filter, and action against them,
  including a bench with two sites.
- **Scale:** load a queue with 20,000 finished and 2,000 failed jobs, and check that the Overview
  and a Jobs page stay fast.
- **Permissions:** the viewer role can't act; a user with neither role gets nothing from any method.

## Phases

1. **Read-only core:** server methods, Overview, Jobs (filter and page), Job detail, Workers. Role
   checks and tests.
2. **Actions:** retry, cancel, force stop, delete, empty; bulk actions; recording actions; Run the
   BTU Task again.
3. **Search:** by name, arguments, user, date; scan limits.
4. **Redis health** panel.
5. **Trends** (whichever source Brian chooses).
6. **Docs:** a "Queue monitor" page under Using BTU, with screenshots; retire the popup tools on BTU
   Configuration, or point them to the new Page.

Phases 1 and 2 are the useful core. Each phase ends with a test-site check and Brian's review.

## Open questions for Brian

1. **Name:** "Queue Monitor", "RQ Monitor", or something else? And the viewer role's name.
2. **Who:** System Manager only, or also a read-only viewer role?
3. **Recording actions:** Frappe's Activity Log, or a small BTU DocType?
4. **Trends:** from BTU Task Logs (BTU jobs only, free), from snapshots (all jobs, a new table), or
   skip?
5. **Other sites' jobs:** never, or visible to Administrator?
6. **BTU's popup tools on BTU Configuration:** keep, or replace with links to the new Page?
7. **Scope beyond BTU:** the Page is useful on any Frappe site, BTU or not. Keep it in BTU, or plan
   for a separate small app later?
