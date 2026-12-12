# Research: an RQ monitor inside BTU

Research notes, 2026-12-12, for GitHub issue #2 ("Recreate equivalent of RQ Dashboard/Monitor inside
BTU"). **Not a plan, and not a commitment.** Facts below were checked in source code; opinions are
labeled with whose they are.

## What Frappe v16 offers (read from `frappe/core/doctype/rq_job`, `rq_worker`, and `desk/doctype/system_health_report`)

**RQ Job** (a virtual DocType: reads Redis live, stores nothing)

- **List:** filters by queue and status only (other filters are ignored); only the current site's
  jobs; 20 per page; auto-refresh. Sorting is wrong across pages: `get_list()` slices one page of
  job IDs first, then sorts only that page, so "newest first" doesn't hold across the list.
- **Detail:** job ID, job name, queue, status, arguments (JSON), error traceback (from the latest
  result), timeout, time taken, start and end times. Not shown: when it was queued, the worker, the
  return value, metadata, dependencies, retries left, result and failure TTLs.
- **Actions:** **Force Stop** (started or queued jobs); **Remove Failed Jobs** (all of the site's
  failed jobs, no filter); **Delete** (Administrator only). The controller has a `cancel()` method,
  but no button calls it. **No retry or requeue.** No bulk actions, no emptying a queue.

**RQ Worker:** read-only list: status, current job, success and failure counts, working time,
utilization.

**System Health Report:** summary counts only (queue lengths, total failed jobs, oldest unscheduled
job).

**BTU today:** BTU Configuration's **Redis Queue** menu has List Failed RQ Jobs, Describe Job, and
Delete Failed RQ Jobs (by date range and text). Results appear as text in a popup.

**Conclusion:** Brian's suspicion holds. Frappe's screens are thin: no retry, no search, shallow
detail, no history. Two exceptions: the traceback is visible, and a running job can be force-stopped.

## The comparison tools

### rq-dashboard ([Parallels/rq-dashboard](https://github.com/Parallels/rq-dashboard))

About 1,500 stars, active. Flask, Jinja templates, jQuery. Read from `rq_dashboard/web.py`:

- **Queues:** every queue, with counts per registry (queued, started, failed, deferred, finished,
  canceled, scheduled).
- **Workers** view.
- **Jobs:** paginated per queue and registry, with real ordering.
- **Job detail:** created, queued, started, ended; origin; status; **return value**; traceback;
  **metadata**; **dependencies**, with whether each still exists.
- **Actions:** requeue one job; **requeue all failed** in a queue; delete a job; **empty** a
  registry; **compact** a queue.
- Several Redis instances at once.
- **Authentication:** none built in ("RQ Dashboard does not contain any built-in authentication
  mechanism", `web.py`). Its CLI can add a single HTTP Basic username and password.
- **Deployment:** its own process; in production, a reverse proxy for HTTPS.

### Another Redis Desktop Manager ([qishibo/AnotherRedisDesktopManager](https://github.com/qishibo/AnotherRedisDesktopManager))

About 35,000 stars, MIT, active. A general Redis desktop client (Electron, Vue); it knows nothing
about RQ. From its README's feature log: tree view of keys (so `rq:job:*` and `rq:queue:*` group
neatly), a **Pickle viewer** (RQ stores job data pickled), **Monitor**, **Slow log**,
**Memory Analysis**, a command line, read-only mode, SSH and TLS, Sentinel.

- **Deployment:** a desktop app. No web server or proxy, but each user connects straight to Redis
  (usually through an SSH tunnel), with Redis's password; no per-user permissions. An
  administrator's tool, not one for ERPNext users.

### Redis Commander ([joeferner/redis-commander](https://github.com/joeferner/redis-commander))

About 4,000 stars, MIT, active; TypeScript (Node.js). Brian had remembered it as "RQ Commander";
like ARDM, it's a general Redis browser and knows nothing about RQ. From its README:

- A **web app**: its own Node process (or Docker image), on port 8081 by default, listening on all
  addresses (`0.0.0.0`) unless told otherwise. It has a `--trust-proxy` option for running behind a
  reverse proxy.
- **Authentication:** one HTTP Basic username and password (`--http-auth-username`,
  `--http-auth-password`; the username defaults to `test`, the password to empty). No users or
  roles.
- `--read-only` mode; standalone Redis, Sentinel, and Redis Cluster.
- **Deployment:** a separate process, a proxy for HTTPS in production, and its own login: the same
  friction as rq-dashboard, without the RQ knowledge.

### Side by side

| | Frappe v16 | rq-dashboard | ARDM | Redis Commander |
|---|---|---|---|---|
| Counts per queue and registry | summary only | yes | raw keys | raw keys |
| Search jobs by function, arguments, date | no | no | key search | key search |
| Job detail (return value, metadata, dependencies) | partial | yes | raw, via Pickle viewer | raw (pickled) |
| Error traceback | yes | yes | raw | raw |
| Retry or requeue | no | yes (one, or all failed) | no | no |
| Stop or cancel | force stop only | no | no | no |
| Bulk actions | delete all failed | empty, requeue all | multi-delete keys | delete keys |
| Redis health (memory, slow log, monitor) | no | no | yes | server info |
| Frappe context (site, user, BTU Task, Task Log) | site only | no | no | no |
| Login and permissions | Frappe's | none (or one Basic login) | Redis password | one Basic login |
| Extra deployment | none | a process, plus a proxy in production | a desktop app, plus Redis network access | a process, plus a proxy in production |

## Licenses (checked 2026-12-12)

- **rq-dashboard: BSD 2-Clause.** Code may be copied and adapted if its copyright notice and license
  text are kept with it. (Its LICENSE also says "All Rights Reserved"; the BSD terms that follow are
  what grant the permissions.)
- **Another Redis Desktop Manager: MIT.** Code may be copied and adapted if the copyright notice and
  license text accompany any substantial portion.
- Both fit with BTU's MIT license. Ideas, features, and layouts aren't restricted by either.
  rq-dashboard is the closer source for *code* (its RQ calls are what BTU would use); ARDM is mostly
  a source of *ideas*.

## Why inside Frappe *(Brian's view, 2026-12-12)*

Both tools mean a separate installation and deployment, and rq-dashboard, a reverse proxy and its own
login. That's real friction for Frappe users, who already have a web server, a proxy in production,
and authentication. Everything a monitor needs on the server (connecting to Redis, querying RQ) is
already in Frappe Framework. Until late 2025 the barrier was building custom Frappe Pages: manual,
poorly documented, and slow to learn. With AI agents, a Frappe Page (HTML, CSS, JavaScript, calls to
Frappe server code) is now a matter of hours, not months.

## Cautions *(Claude's notes)*

- **Pickled job data.** Unpickling data read from Redis can execute code. Restrict any unpickling to
  System Managers, or show the raw form.
- **Scale.** Some sites keep tens of thousands of finished jobs. Page through registries in Redis
  (as rq-dashboard does); never load them all, and don't repeat Frappe's sort-one-page mistake.
- **Multi-site benches** share one Redis. Frappe filters jobs by site-name prefix; a monitor should
  do the same by default, and show other sites' jobs only to an Administrator, if at all.
- **Retry semantics.** Requeueing an RQ job re-runs it as-is. For a BTU Task, retrying through BTU
  (with a new Task Log and email) is probably what users expect.

## What a BTU monitor could add *(Claude's reading, not a decision)*

No single tool covers RQ actions, Redis depth, and Frappe context. (Redis Commander adds Redis browsing on the web, but no RQ actions either.) A BTU page could: link a job to
its BTU Task and Task Log; retry through BTU; search by function and arguments; and show failure
rates per function over time, which none of the three tools do.
