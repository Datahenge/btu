# Changelog

All notable changes to Background Tasks Unleashed (BTU) are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [16.3.1] - 2026-12-24

The BTU Configuration scheduler banner says what is wrong, plus a test fix. No schema changes, no `bench migrate` needed.

### Changed

- **The scheduler banner on BTU Configuration says what is wrong, and is only red when something has failed.** In webserver mode it used to show "no poll recorded yet" in red before the scheduler had ever connected. It now says "The BTU Scheduler has not contacted this site yet", explains that recurring Task Schedules will not run until the scheduler is started and pointed at the site, and shows orange. Red is kept for a scheduler that was connected and went quiet ("last contacted this site 5 minutes ago ... may have stopped"). Green means connected. **Send 'ping' to Scheduler** in webserver mode shows the same message.

### Fixed

- **Developer tests:** `test_btu_task_schedule.py` tested a function removed long ago, which broke test discovery for `bench run-tests --app btu`. It now tests `BTUTaskSchedule.validate()`. No change for users.

## [16.3.0] - 2026-12-23

An optional allow-list for the functions Tasks can call, a clearer BTU Configuration, and the security fixes since 16.2.1. **Run `bench migrate` after upgrading:** this release adds a table to BTU Configuration. Nothing about what runs changes until you set a list. See [Upgrade](https://btu.datahenge.com/get-started/upgrade/).

### Added

- **Allow-list for the functions Tasks can call.** A Task's function path is an import-and-call, so anyone who can write a Task chooses what code the workers run. A site can now limit Tasks to listed module prefixes, set in `site_config.json` (`btu_allowed_task_prefixes`, which a System Manager cannot change), in the new **Allowed Task Prefixes** table on BTU Configuration's **Security** tab, or in both. With both, a function must pass both lists, so the table can add more restrictions on top of `site_config.json` but never remove one. **It is off by default, so nothing changes until you set a list.** When it is on, BTU checks the path before importing anything, checks where the resolved function is really defined (so `myapp.tasks.os.system` is refused), and checks again in the worker, for Tasks saved before the list existed. A path is judged by where its function is really defined (found by reading source, never by running it), so a re-exported name is judged as the function behind it. A few of BTU's own functions (its samples, smoke tests, Auto Report runner and Run Later poller) are always allowed; the rest of `btu` is not, because some of it calls any function it is given. Restart the web server and workers (`bench restart`) after changing `site_config.json`; the table takes effect at once. **Suggest from existing Tasks** proposes a starting list from your Tasks and previews what it would block, and the **Suggest site_config.json List** button builds the ready-to-run `bench set-config` command for the same suggestions. Both buttons are in the **Suggestions** column of the Security tab's summary table. The prefixes table has a **Module/Function** column that BTU fills in when you save (it reads the module's source and runs nothing), and the section links to the documentation. Details: [Restricting which functions Tasks can call](https://btu.datahenge.com/using/task-allow-list/).
- **A clearer Security tab.** BTU Configuration's **Security** tab now opens with a small table showing whether a list is set in `site_config.json` and in the table (**On/Off**), where, and its value. Each warning appears in full at the top of the form with the other warnings, and beside the field it is about (the Administrator warning next to **Run Scheduled Tasks As**). **Run Scheduled Tasks As** gets an **(i)** popover and a link to the documentation, and the suggestion dialogs list each exact function your Tasks call, with the Tasks that call it, and show at the top, in red and live as you tick, which Tasks a list would block. When a list is on and an existing Task is blocked by it, BTU Configuration now says so in red, at the top and beside the table, naming the Task. BTU only ever suggests exact functions, never a module or package.
- **Warnings while the list is off.** The Task form shows a banner for a Task that calls a function from `os`, `subprocess`, `shutil`, `builtins` or similar, and the Security tab lists such Tasks and suggests a dedicated user when scheduled Tasks run as Administrator. Nothing is blocked.

### Changed

- **BTU Configuration and the Task form no longer pop up the same message on every save.** A pop-up now appears only when the save itself causes it: clearing the Default Email Account, adding a risky prefix or a row outside the `site_config.json` list to the table, or giving a Task a risky function. Whatever is wrong with the configuration as a whole is a warning on the form instead: at the top with the other warnings, and beside the field it is about. The banners on both forms can no longer be dismissed, since they come back on the next page load.

### Security

- **The BTU Task and BTU Task Schedule buttons accept POST only.** **Run on Web Server**, **Run via RQ Worker**, **Unlock (revert to Draft)** and **Test Email** were callable with GET, which Frappe's CSRF check does not cover. The form buttons already send POST, so nothing changes for users.
- **The BTU Configuration buttons check permissions and accept POST only.** Send Hello Email, Send Ping, Resubmit All Task Schedules, Create Ping Task and Reload Timezone Cache now reload the document from the database and require write permission, as the BTU Task buttons do. **Create Ping Task** therefore uses the saved **Queue Name**, not an unsaved edit in the form.
- **The RQ job tools escape job text.** **List Failed RQ Jobs**, **Describe Job** and **Delete Failed Jobs** now escape job descriptions, results, tracebacks and the values you type, before showing them. Before, markup in a job's text ran in the System Manager's browser.
- **The scheduler endpoint refuses runs the scheduler would never fire.** `enqueue_for_next_available_worker` now skips a disabled Task Schedule, or a Task that is not Submitted, and says why in `skipped_because_not_runnable`. Before, a BTU Scheduler credential could run any Schedule by name.
- **HTML notification emails escape Task output.** With **Email Body Is HTML** checked, the text a Task prints or returns is escaped, so markup in it can no longer inject links into the mail. Line breaks still become `<br>`. Plain-text mode is unchanged.

## [16.2.1] - 2026-12-23

Permission checks on BTU Task and BTU Task Schedule actions. No schema changes.

### Security

- **BTU Task and BTU Task Schedule actions now check permissions.** A request that called one of these through Frappe's `run_doc_method` needed only read permission, and the method then worked from the document in the request body instead of the database. Each action now reloads the document from the database and requires write permission: **Run on Web Server**, **Run via RQ Worker**, **Unlock (revert to Draft)**, and **Test Email** on a Task Schedule.
- **`get_new_task_defaults` requires read permission on BTU Configuration, and `get_rq_queue_names` requires read permission on BTU Task.** Before, any signed-in user could call them.

### Changed

- **`BTUTask.run_task_on_webserver()` is no longer a whitelisted method.** The button now calls `btn_run_on_webserver()`, which also enforces **Run only from Workers** on the server (before, only the form hid the button). Python code is not affected: `run_task_on_webserver()` still runs a Task in the current process. Anything that called it over HTTP must call `btn_run_on_webserver` instead.

## [16.2.0] - 2026-12-13

Fixes for the timeout check and Run Later, report delivery to File and Slack, and no more `temporal-lib`. Some date functions are stricter; see [Upgrade](https://btu.datahenge.com/get-started/upgrade/).

### Added

- **Report delivery to File and Slack:** a `File` target saves the report as a private file in a File Manager folder; a `Slack` target posts a one-line summary through a **Slack Webhook URL** record. Both target types were listed before, but any report that used one failed.
- **Visible skipped runs:** while an In-Progress run blocks a Task, the Task form shows a banner naming the log, and **Run via RQ Worker** says "Not queued" (it used to say "submitted").
- **BTU Configuration warns when Frappe's scheduler isn't running,** since BTU's timeout check depends on it.
- **`get_scheduler_identity` endpoint:** returns the site, the signed-in user, the BTU version, and the connectivity mode. The BTU Scheduler calls it at startup and refuses to run against the wrong site. Restricted to the BTU Scheduler role.
- **`btu/temporal.py`:** BTU's own date and time functions, plus `to_site_naive()`, `site_now_naive()`, and `site_timezone()`.

### Changed

- **`temporal-lib` is no longer a dependency** (nor the six packages it brought). Its functions are now in `btu/temporal.py`, and `pytz` is replaced by `zoneinfo`.
- **Stricter date functions** (`btu.make_datetime_naive()`, `btu.iso_string_to_date()`, `btu.date_to_iso_string()`, `validate_datatype()`): they raise on input they used to accept quietly. `make_datetime_naive()` refuses a naive value, or one not in the site's time zone; `iso_string_to_date()` raises on empty or invalid input instead of returning `None`; `date_to_iso_string()` refuses a `datetime`; `validate_datatype()` always checks (it was a no-op unless `TEMPORAL_TYPE_CHECKING` was set).
- **`btu.get_system_timezone()` returns a `ZoneInfo`,** not a pytz zone.
- **Run Later retries:** with **Retry Until** blank, a failed row is retried for 24 hours after **Hold Until**, then marked Abandoned (it used to retry forever).
- **One Max Task Duration fallback:** a blank value uses BTU Configuration's (else 600 seconds) for both the worker's time limit and the timeout check.

### Fixed

- **The In-Progress timeout check had failed since 2025-05-04:** no log was marked Timeout, so a crashed run blocked its Task for good. Also fixed on `version-15`.
- **Run Later marked failed work as Success,** so it was never retried. New One-Shot work now runs in the worker that picked up the row, instead of being queued again for another one.
- **Run Later "Retry Until" raised a `TypeError`.**
- **CSV and XLSX report emails had a garbled body.**
- **"List Failed RQ Jobs" could fail** on a job that never started.

## [16.1.0] - 2026-11-21

Webserver connectivity mode is released. It has been running in production on a Frappe v16 implementation.

### Added

- **Webserver connectivity mode:** the BTU Scheduler daemon can run with no direct SQL or Redis access, reaching the site only through BTU's REST endpoints (`get_enabled_task_schedules`, `get_task_schedule_details`, `get_pending_scheduler_commands`). Opt in by setting `btu_scheduler_connectivity_mode: "webserver"` in site config to match the daemon's `BTU_SCHEDULER_CONNECTIVITY_MODE=webserver`. The default (`direct`) is unchanged. Suited to Docker: the daemon can run as its own Compose project on the ERPNext stack's private network. See [Run the scheduler in Docker](https://btu.datahenge.com/scheduler/run-in-docker/).
- **BTU Scheduler role:** an API-only role (no Desk access) for the scheduler daemon's user. Created on install and by a patch on migrate.
- **Run Scheduled Tasks As:** a new field in BTU Configuration choosing the User that scheduled Tasks run as (default Administrator). Tasks a person queues by hand still run as that person.
- **Scheduler liveness in webserver mode:** BTU Configuration shows when the daemon last polled, in green or red.
- **"Create Ping Task" button** in BTU Configuration, for a quick end-to-end check.

### Changed

- **Scheduler endpoints require the BTU Scheduler or System Manager role.** Previously any signed-in user could call them. Give the daemon's API user only the BTU Scheduler role.
- **Scheduled Tasks no longer run as the daemon's API user**, so that user no longer needs broad roles such as System Manager.
- **BTU Task Schedule** no longer grants read access to "All".
- **Other whitelisted methods locked down.** The RQ failed-job tools (`list_failed_jobs`, `print_job_details`, `remove_failed_jobs`) now require System Manager, and `delete_logs_by_dates` requires delete permission on BTU Task Log. Functions meant only for `bench execute` or for BTU Tasks (`poll_for_ready_work`, `resubmit_all_task_schedules`, `run_btu_report`, `check_in_progress_logs_for_timeout`, `reload_timezone_cache`, `send_hello_email_to_current_user`, `ping_with_wait`, `wait_then_throw_error`, `test_rq_workers2`, `test_hello_world_bytes`) are no longer callable over HTTP. Calling them from Python or as a BTU Task is unchanged.
- **Default Email Account is optional.** Saving without one shows a warning, and failure emails are skipped instead of raising an error.
- Clearer scheduler command responses in schedule logs.
- Workspace fixture refreshed for Frappe v16.
- Removed unused code: `localize_datetime()` in BTU Task Schedule and the legacy `btu/config/docs.py`.

### Fixed

- **Deleting a BTU Task failed on MariaDB** (error 1064).
- Explicit task Result failures are now honored.
- Three incorrect error messages.

### Upgrade notes

1. Run `bench migrate` after upgrading.
2. Give the scheduler daemon's API user the **BTU Scheduler** role, and remove any broader roles it no longer needs.
3. Check **BTU Configuration → Run Scheduled Tasks As**.
4. To use webserver mode, set `btu_scheduler_connectivity_mode` on the site and the matching variable on the daemon.

---

## [16.0.0] - 2026-07-10

BTU for Frappe v16. Includes everything in 15.2.0 below.

### Added

- **Frappe v16 and Python 3.14 support.**
- **Desk workspace tile and icon** ("Automated Tasks"), created on install.
- **New documentation** for v16.

### Changed

- **BTU Scheduled Task Summary and BTU Task Log Summary** are now Script Reports, compatible with MariaDB and PostgreSQL.

### Removed

- **Mandrill / Mailchimp Transactional email support.** Use a Frappe Email Account.
- Legacy `rq.compat` code and obsolete environment variables. BTU no longer pins `rq` itself; Frappe owns it.

### Fixed

- SQL bugs in the summary reports (minutes shown as months, hard-coded time zone).

### Upgrade notes

1. Run `bench migrate` after upgrading.
2. If you sent email through Mandrill, configure a Frappe Email Account.

---

## [15.2.0] - 2026-07-06

### Added

- **Autocomplete for queue names**: BTU Task and BTU Run Later forms load queue names from bench worker configuration (`common_site_config.json`) with validation.
- **Autocomplete for schedule time zones**: BTU Task Schedule uses IANA time zone names with validation.
- **Migration patches**: Automatic upgrade helpers for SMTP → Email Account and removal of deprecated BTU Queue records.

### Changed

- **Email configuration**: BTU Configuration no longer stores its own SMTP server settings. Notifications use a standard Frappe **Email Account**. Existing SMTP settings are migrated on `bench migrate`.
- **Saving schedules when the scheduler is offline**: BTU Task Schedule documents save successfully even when the scheduler daemon is unreachable; a warning is shown instead of blocking the save.

### Removed

- **BTU Queue DocType**: Queue names come from bench worker configuration, not a separate DocType. Migration removes existing BTU Queue records on upgrade.

### Upgrade notes

1. Run `bench migrate` after upgrading.
2. Confirm **BTU Configuration → Default Email Account** after migrate.
3. Verify queue names on BTU Task and BTU Run Later forms match your bench workers.

---

## [15.1.1] - 2026-07-02

### Added

- **Per-schedule time zones**: Each BTU Task Schedule can specify its own IANA time zone. Cron times are entered in local time; UTC conversion happens at scheduling time. Defaults to the site time zone from System Settings.
- **Scheduler Redis RPC**: Control commands between the Frappe app and the BTU Scheduler daemon (ping, reload, cancel) now use Redis instead of Unix domain sockets. See [Redis RPC protocol](https://btu.datahenge.com/internals/redis-rpc/).
- **Documentation**: Technical design overview, Architecture Decision Records (ADRs), expanded Auto Report guide, and contributor layout docs.
- **Repository layout**: Shared utilities (`btu/utils/`), sample tasks (`btu/samples/`), and diagnostics (`btu/diagnostics/`). Deprecated top-level shims remain for compatibility.
- **Contributor tooling**: `AGENTS.md`, VS Code workspace, and Ruff lint/format configuration.
- **Unit tests**: Coverage for cron, datetime, Result type, form options, and auto report helpers.

### Changed

- **RQ task entry point**: Workers call `run_task_by_id` with primitive arguments instead of pickling bound methods or Frappe Document objects.
- **`TaskComponent` API**: The `function` argument must be a fully-qualified dotted path string (e.g. `myapp.module.my_function`). Function objects are no longer accepted.
- **Logging**: Replaced ad-hoc `print()` and `dprint()` calls with standard Python logging via the `btu` logger.
- **Non-production scripts**: Moved out of the main package to documented Gists (listed in [dev-docs/archived-scripts.md](https://github.com/Datahenge/btu/blob/version-16/dev-docs/archived-scripts.md)).

### Fixed

- **RQ pickling failures** ([#9](https://github.com/Datahenge/btu/issues/9): Scheduler-enqueued tasks no longer fail when RQ cannot pickle bound methods or Frappe Documents.
- **Failed jobs not logged** ([#11](https://github.com/Datahenge/btu/issues/11): RQ worker failures (including timeouts and SIGKILL) now update the BTU Task Log with a traceback and trigger failure email notifications.
- **RQ Job ID on Task Logs**: Job ID is recorded reliably at enqueue time and indexed for lookup.
- **Duplicate task runs**: Tasks with an existing In-Progress log are skipped rather than enqueued again.
- **Run Later polling lock**: Advisory locks (MariaDB `GET_LOCK` / PostgreSQL `pg_try_advisory_lock`) survive `frappe.db.commit()`, preventing overlapping poll runs.
- **Cron string generation**: Fixed edge cases in `schedule_to_cron_string()`.
- **Email failures**: A failure to send the result email no longer marks the task itself as failed.
- **Task log stdout formatting**: Fixed an f-string quoting bug when appending captured output ([#7](https://github.com/Datahenge/btu/pull/7)).

### Upgrade notes

1. Run `bench migrate` after upgrading.
2. Update the **BTU Scheduler daemon** (`btu_scheduler_py`) to a version that supports Redis RPC.
3. If you call `TaskComponent` programmatically, pass a dotted function path string instead of a function reference.

---

## [15.1.0]

Prior releases are not documented in this file. See [git tags](https://github.com/Datahenge/btu/tags) for earlier versions.

[16.2.0]: https://github.com/Datahenge/btu/compare/v16.1.0...v16.2.0
[16.1.0]: https://github.com/Datahenge/btu/compare/v16.0.0...v16.1.0
[16.0.0]: https://github.com/Datahenge/btu/compare/v15.2.0...v16.0.0
[15.2.0]: https://github.com/Datahenge/btu/compare/15.1.1...v15.2.0
[15.1.1]: https://github.com/Datahenge/btu/compare/15.1.0...15.1.1
