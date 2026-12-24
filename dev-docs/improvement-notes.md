# BTU improvement notes

Ideas for fixes, improvements, and pull requests, collected by Claude while refactoring the docs
(started 2026-12-12). **These are Claude's observations and suggestions, not decisions.** Each one
was found in the code on `version-16` (Release 16.1.0) unless it says otherwise.

Priority guess: **High** = users can lose work or get misled; **Medium** = friction or
inconsistency; **Low** = tidy-up.

## Bugs and silent failures

1. **Report delivery: `File` and `Slack` don't work.** *(High)* **Fixed on branch
   `fix/report-delivery` (`86b7c25`), merged 2026-12-12.**
   *Correction (2026-12-12): first written as "passes validation and silently delivers nothing".
   Actually `validate_target_details()` raised "Unhandled target type", so a report with either
   target failed.* Brian chose to implement them: File saves a private File in a File Manager
   folder; Slack posts a summary through a **Slack Webhook URL** record. PDF output is not
   included (Frappe v16 has `get_pdf()`, which uses wkhtmltopdf, and a Chrome generator; a PDF
   format could use the latter).

2. **"Run only from Workers" isn't enforced.** *(Medium)*
   BTU Task field `run_only_as_worker` is set by `create_and_run_one_shot()` and the Subtask code,
   but nothing reads it. **Run on Web Server** ignores it. Enforce it in the web-server run path,
   or remove the field.

3. **Run Later poll: no status re-check after locking a row.** *(Medium, defense in depth)*
   **Fixed on branch `fix/run-later` (`356a44c`), merged 2026-12-12.**
   `run_later._run_tasks_from_sql_database()` lists `Pending Future` rows, then locks each with
   `get_doc(..., for_update=True)`, but never re-checks `execution_status` after the lock. The
   advisory lock (commit `1c35f78`) stops overlapping polls, which was the real cause of double
   runs. A status re-check would make the per-row lock correct on its own too.

4. **Webserver mode: Daylight Saving Time memory doesn't survive a restart.** *(Medium)*
   In webserver mode, the "already fired for this local slot" cache lives in the scheduler's
   memory (`lib/scheduled_store.py` in btu_scheduler_py). If the scheduler restarts during the
   repeated fall-back hour, a daily task in that hour could run twice. Rare, but it's the exact
   bug the cache exists to prevent. Options: persist the slot through a small BTU endpoint, or
   seed the cache from recent BTU Task Logs at startup.

13. **A stuck In-Progress log silently blocks every future run of that Task.** *(High)*
    **Fixed on branch `fix/stuck-runs` (`f0ed692`), merged 2026-12-12:** banner on the Task form; Run via
    RQ Worker says "Not queued"; scheduled skips flagged in the endpoint response.
    Before enqueueing, both run paths (`btu_task.py` and `enqueue_for_next_available_worker` in
    `btu_api/endpoints.py`) skip the run if the Task already has an In-Progress log, and only
    write a warning to the server log. If a worker dies mid-run, the log stays In-Progress until
    timeout housekeeping clears it. If that housekeeping isn't running (note 7), or Max Task
    Duration is huge, the Task never runs again, and nothing in the Desk says why. Suggestions:
    show "skipped: previous run still In-Progress (log X)" on the Task and Schedule, or record
    skipped runs somewhere a user can see.

14. **A Schedule's Queue Name is ignored.** *(Medium)*
    BTU Task Schedule has a **Queue Name** field (validated on save, and sent to the scheduler),
    but `enqueue_for_next_available_worker` queues the run on the *Task's* `queue_name`. Either
    honor the Schedule's queue (falling back to the Task's), or remove the field.

15. **Schedule Function Arguments reject JSON `true`, `false`, `null`.** *(Medium)*
    `BTUTaskSchedule.built_in_arguments()` uses only `ast.literal_eval`, so the override text must
    be a Python literal. BTU Task's `built_in_arguments()` tries `json.loads` first. A user who
    writes valid JSON with `true` on a Schedule gets an error at run time. Use the Task's parser
    for both. (The Task code also carries a "TODO (v16)" to migrate stored arguments to JSON and
    drop the `ast.literal_eval` fallback; it hasn't happened yet.)

16. **Run Later marks failed work as Success, so it never retries a failure.** *(High)*
    **Fixed on branch `fix/run-later` (`356a44c`), merged 2026-12-12.**
    `wrapped_function.enqueued_run_later_instance()` runs the work through
    `run_task_on_webserver()` (existing Task) or `create_and_run_one_shot()` (new Task). Both catch
    the task's own exceptions, write a Task Log with Failed, and *return* normally. The Run Later
    code ignores the returned success flag, so it sets **Last Result** = Success and
    **Execution Status** = Completed. Retry settings (**Retry Until**, **Do not retry**) only ever
    apply when BTU fails to *start* the work. Same if `_can_run_on_webserver()` refuses (missing
    mandatory arguments): no log at all, and the row says Success. Fix: use the returned success
    flag to set Last Result and decide on retry.

17. **Run Later: "Retry Until" raises a TypeError.** *(High)* **Confirmed by unit test, and fixed on
    branch `fix/run-later` (`6b3ccb2`), merged 2026-12-12.**
    `BTURunLater.can_retry()` compares `self.retry_until` (a naive datetime from the database)
    with `get_system_datetime_now()` (timezone-aware). In Python, comparing naive and aware
    datetimes raises `TypeError`. So setting **Retry Until** likely breaks the retry check: in the
    poll it lands in the per-row `except` (rolled back, printed, row stays Pending Future); in
    `enqueued_run_later_instance` it's raised from inside the `except` block. Needs a quick test on
    a real site. Elsewhere BTU uses `make_datetime_naive()` for exactly this comparison.

18. **Run Later retries forever by default.** *(Medium)* **Fixed on branch `fix/run-later`
    (`356a44c`), merged 2026-12-12.** Brian's decision (2026-12-12): with Retry Until blank, retry for
    24 hours after Hold Until, then Abandoned.
    With **Retry Until** blank and **Do not retry** unticked, `can_retry()` always returns True,
    so a row that fails to start is retried every poll, indefinitely. Consider a default retry
    limit or window.

19. **Run Later ignores "BTU Task Arguments" when it links an existing Task.** *(Low)*
    With **BTU Task ID** set, `enqueued_run_later_instance()` runs that Task with the Task's own
    arguments; the Run Later row's **BTU Task Arguments** are only used when **Create new task**
    is ticked. Either pass them as overrides (like a Schedule does) or hide the field when a Task
    is linked.

## Rough edges

5. **`run_task_by_id` requires `site_name`, even from `bench execute`.** *(Low)*
   `btu/btu_core/task_runner.py`. Under `bench --site X execute`, `frappe.local.site` is already
   set. Defaulting `site_name` to it would make the documented command shorter and harder to get
   wrong.

6. **Max Task Duration of 0 marks healthy runs as Timeout.** *(Medium)*
   **Fixed on branch `fix/stuck-runs` (`f0ed692`), merged 2026-12-12.**
   New Tasks get BTU Configuration's value (default 600). But a blank Int field is stored as 0.
   With 0, both enqueue paths (`btu_task.py`, `btu_api/endpoints.py`) give the worker a
   3600-second timeout, while `check_in_progress_logs_for_timeout` (`btu_task_log.py`) compares
   against the raw 0, so it marks the log **Timeout** at its next 5-minute run, even though the
   task is still running normally. Also, if a log's Task no longer exists, `int(None)` raises,
   and the exception (re-raised as `ValueError`, with no surrounding try) stops the timeout check
   for every remaining log in that run. Fixes: one fallback, from BTU Configuration, used in all
   three places; validate Max Task Duration > 0; skip (and log) a bad row instead of raising.

7. **Timeout housekeeping depends on Frappe's own scheduler.** *(Medium)*
   **Fixed (warning added) on branch `fix/stuck-runs` (`f0ed692`), merged 2026-12-12.**
   `check_in_progress_logs_for_timeout` runs from `scheduler_events` in `hooks.py`. If a site has
   Frappe's scheduler disabled (common on some test sites), logs stay In-Progress forever.
   BTU Configuration could warn when Frappe's scheduler is disabled.

8. **Report emails ignore BTU's Default Email Account.** *(Low)*
   Task notifications use BTU Configuration's **Default Email Account**; report delivery uses
   `frappe.sendmail` with the site's default outgoing account. Two senders for one app is
   surprising. Consider passing BTU's account as the sender.

9. **Typo in a scheduler setting name.** *(Low)*
   btu_scheduler_py: `BTU_SCHEDULER_FULL_REFRESH_INTERNAL_SECS` ("INTERNAL", likely meant
   "INTERVAL"). Accept both, deprecate the old one.

10. **No real "are my workers alive?" diagnostic.** *(Low)*
    The old docs referenced `btu.diagnostics.rq_workers.check_workers`, which doesn't exist. The
    closest is `test_rq_workers1`, which only enqueues a ping. A diagnostic (or a BTU
    Configuration button) that lists live workers per queue would answer the most common
    support question directly.

22. **Checking for a BTU-aware class runs its constructor.** *(Low)*
    `is_this_btu_aware_function()` (in both `btu_task.py` and `task_runner.py`) instantiates the
    class to test `isinstance(..., BTU_AWARE_FUNCTION)`, and prints any exception. A constructor
    with side effects runs an extra time. `issubclass(callable_function, BTU_AWARE_FUNCTION)`
    answers the same question without running anything.

23. **Task Logs capture standard output only.** *(Low)*
    `TaskRunner` uses `redirect_stdout`; standard error isn't captured, so output from Python's
    `logging` (which writes to stderr by default) goes to the worker log, not the Task Log. The
    old docs claimed "complete stdout/stderr". Either capture stderr too, or keep the docs
    explicit (they now are).

24. **"Debug Mode" turns on debug logging for every value, including "Never".** *(Medium)*
    BTU Configuration's `force_debug_mode` is a Select (*Defer To Code*, *Always*, *Never*;
    default *Defer To Code*). `task_runner._configure_btu_logger()` does
    `level = logging.DEBUG if force_debug else env_level`, and every option is a non-empty string,
    so the `btu` logger is always at DEBUG, and `BTU_LOG_LEVEL` is never used. Compare against
    the option values instead. (The old docs described the options as *Force On* / *Force Off*.)

25. **"Create 'In-Progress' Logs" does nothing.** *(Low)*
    BTU Configuration's `create_in_progress_logs` checkbox (default on) is never read.
    `TaskRunner.create_new_log()` always writes an In-Progress log. Since the duplicate-run guard
    (note 13) and timeout detection both depend on that log, the simplest fix is to remove the
    checkbox.

## Docs infrastructure

11. **Pin the docs toolchain.** *(Low)*
    `.github/workflows/docs.yml` runs `pip install mkdocs-material` unpinned. A local build on
    2026-12-12 printed a Material warning about MkDocs 2.0 compatibility. Pin versions, so a
    release upstream can't break the published site.

12. **`AGENTS.md` describes direct mode only.** *(Low)* Covered by Phase 5 of the docs plan.

20. **btu_scheduler_py's `main` branch is stale.** *(Medium)*
    Its default branch is `version-16`, but `main` still exists, last updated 2026-07-03, and
    lacks `scripts/install-vps.sh` and `docker/`. The docs' install one-liner pointed at `main`
    and returned 404 (fixed in the docs). Anyone else linking to `main` gets old code. Consider
    deleting `main` or fast-forwarding it.

21. **Two different install commands for the scheduler.** *(Low)*
    The old Installation page used `pip install -e ".[direct]"`; Install scheduler used
    `pip install -e .`, which has no SQL drivers, so direct mode fails at startup. The docs
    refactor reconciles them, but `btu_scheduler_py`'s README is worth checking too.

## Found while fixing (2026-12-12)

26. **Timeout detection has been broken since 2025-05-04.** *(High)* **Fixed on branch
    `fix/stuck-runs` (`f0ed692`), merged 2026-12-12. Also present on `version-15`.**
    Commit `2b86d3c` inverted a condition in `check_in_progress_logs_for_timeout()`: it subtracted
    a naive `creation` from a timezone-aware "now", which raises `TypeError` at the first
    In-Progress log. So no log has been marked Timeout since then, and with note 13, a crashed
    run blocks its Task permanently.

27. **CSV and XLSX report emails had a garbage body.** *(Medium)* **Fixed on branch
    `fix/report-delivery` (`86b7c25`), merged 2026-12-12.** `send()` passed the attachment's content
    into the HTML template as its *columns*.

28. **Run via RQ Worker said "submitted" when the run was skipped.** *(Medium)* **Fixed on branch
    `fix/stuck-runs` (`f0ed692`), merged 2026-12-12.**

29. **"List Failed RQ Jobs" could crash on a job that never started.** *(Low)* **Fixed on branch
    `refactor/temporal` (PR #17), merged 2026-12-12.** `rq_admin.rq_job_to_dict()` formatted
    `last_heartbeat` and `created_at` without a `None` check.

30. **`test_btu_task_schedule.py` imports a function that no longer exists.** *(Low)* On
    `version-16`, it imports `schedule_to_cron_string`, which was removed when the Cron Helper
    dialog replaced it. The test can't even be imported. Rewrite it for the dialog's code, or
    delete it. **Done:** BTU PR #36 (released in 16.3.1) replaced it with tests of
    `BTUTaskSchedule.validate()`.

31. **The scheduler can't tell it reached the wrong site.** *(Medium)* **Done:** BTU PR #18
    (`get_scheduler_identity`) and btu_scheduler_py PR #1 (startup check, 401 hint). Found while testing
    (2026-12-12). Frappe's development web server (`bench serve`, used by `bench start`) serves
    only the bench's **default site** and ignores the `Host` header; production (nginx and
    gunicorn) routes by `Host`. So on a development bench with two sites, the scheduler's requests
    for site B reach site A, and its token fails with a bare 401. Suggestions: (a) btu_scheduler_py
    logs a hint on 401 ("is the web server serving site X? `bench serve` only serves the default
    site; use `bench --site X serve`"); (b) a small BTU endpoint returns the site name and the
    signed-in user, so the scheduler logs "connected to site X as Y" at startup and refuses to run
    if the site isn't the one in `WEBSERVER_HOST_HEADER`.

32. **Document local testing traps for contributors and agents.** *(Low)* **Done:** "Testing on a
    local bench" in `AGENTS.md`, and a 401 entry in Troubleshooting (docs PR #12). Put in `AGENTS.md` (or
    `dev-docs/`): run a test site with `bench --site <site> serve --port <port>` when the bench
    has other sites; set System Settings' time zone **before** anything else on a new site
    (`bench new-site` without the setup wizard leaves it blank, Frappe silently uses Asia/Kolkata,
    and its Scheduled Job Types get timestamps hours off, so no Frappe job runs); and Frappe's
    scheduler takes a per-bench lock file (`config/scheduler_process`) and exits silently if
    another process holds it.

33. **Security audit of the whole project (2026-12-23).** *(High)* **Done in 16.3.0:** found by a
    whole-project security review. Fixed: the BTU Task and Schedule buttons accepted GET (POST only
    now), the BTU Configuration buttons had no permission check, RQ job text and HTML notification
    emails were not escaped, and the scheduler endpoint would run a disabled Schedule. The largest
    finding, that a Task's `function_string` is an unrestricted import-and-call, is addressed by the
    optional allow-list ([guide](../docs/using/task-allow-list.md), [ADR-0006](adr/0006-task-function-allow-list.md)).

34. **Open items left after the allow-list (Claude's observations, not decisions).** *(Low)*
    - A component whose module path is simply wrong writes no Task Log (it predates the allow-list).
    - `btuStyleBanners` is copied into both `btu_task.js` and `btu_configuration.js`; a test keeps the
      copies identical, but one shared file would be simpler.
    - For compiled functions such as `os.getcwd` (really `posix.getcwd`), BTU reads source and cannot
      see the real name until the function runs. The suggestion dialog marks these, and the refusal
      message names the real function, but an entry can still look right and be refused at run time.
    - The allow-list is on `version-16` only. Version 15 does not have it; a backport needs Python 3.14
      syntax removed and real testing.

**`temporal-lib` replacement status:** implemented on branch `refactor/temporal` (`9ec86cf`),
rebuilt on the merged fixes; PR #17, merged 2026-12-12.

### Docs to update once the fix branches merge (done 2026-12-12, in docs PR #12)
- Report delivery: File and Slack targets (folder and Slack Webhook URL in `target_details`).
- Run Later: the 24-hour default retry window; failed work is now retried.
- Troubleshooting and Tasks: the Task form banner, the "Not queued" message, and the BTU
  Configuration warning about Frappe's scheduler.

## Plan: replace the `temporal-lib` dependency (approved by Brian, 2026-12-12)

**Why.** BTU uses about seven functions from `temporal-lib` 0.1.2, which pulls in six packages
BTU doesn't otherwise need (`cron-converter`, `cron-descriptor`, `local-crontab`,
`python-dateutil`, `toml`, `tzlocal`). Three of the bugs fixed on 2026-12-12 came from mixing
timezone-aware values (`get_system_datetime_now()`) with the naive site-local values Frappe stores.

**Brian's concerns, which the plan must respect.** He wrote `temporal-lib` because (a) some Frappe
datetime functions have dangerous defaults, no type hints, and inconsistent return types; and
(b) the standard library made time zone conversion error-prone: it was easy to "switch" zones and
have the instant *move* relative to UTC. Both were confirmed in code:
- Frappe v16 `frappe.utils.get_system_timezone()` falls back to `"Asia/Kolkata"` when the site has
  no time zone (its own comment: `# Default to India ?!`). `getdate()` turns `None` or `""` into
  today's date, though its type hint allows `None`.
- `dt.replace(tzinfo=pytz.timezone(...))` attaches pytz's historical LMT offset (-7:53 for
  Los Angeles), moving the instant. A naive `astimezone()` assumes the *server's* zone.
- `temporal-lib`'s `make_datetime_naive()` is `replace(tzinfo=None)`: correct only if the value is
  already in the site's zone. (Claude's timeout fix missed this; corrected in PRs #15 and #16.)

**Plan.**
1. Copy only the functions BTU uses into a new module, `btu/temporal.py`: type hints, a note on
   where each came from, a docstring stating its preconditions, and a check that *raises* when
   the input breaks them, rather than quietly giving a wrong answer.
2. Replace `pytz` with `zoneinfo` (standard library).
3. Use a Frappe function only after reading its source in both v15 and v16; record what was
   checked. Don't use `frappe.utils.get_system_timezone()`, or `getdate()` on possibly-empty input.
4. Test every function at the edges: both Daylight Saving Time changes, naive vs aware, strings,
   `None`.
5. Remove `temporal-lib` from `pyproject.toml` last, once nothing imports it.
