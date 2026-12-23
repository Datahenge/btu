# Public API

Selected entry points for integrators. Not exhaustive: see the source for full signatures.

## Task execution

| Path | Purpose |
|------|---------|
| `btu.btu_core.task_runner.run_task_by_id` | RQ worker entry; run task by name |
| `btu.btu_core.doctype.btu_task.btu_task.create_and_run_one_shot` | Create and enqueue one-shot |

A Task created from code is held to the site's [allow-list](../using/task-allow-list.md) like any
other: if the function path is not on it, saving the Task raises `TaskPolicyViolation`
(`btu.btu_core.task_policy`, a subclass of `frappe.PermissionError`).

## Run Later

| Path | Purpose |
|------|---------|
| `btu.btu_core.run_later.enqueue_for_later` | Redis-based deferral |
| `btu.btu_core.run_later.create_doc_run_later` | DocType-based deferral |
| `btu.btu_core.run_later.poll_for_ready_work` | Poller (schedule via BTU Task) |

## Scheduler control

| Path | Purpose |
|------|---------|
| `btu.btu_api.scheduler.SchedulerAPI` | Sends commands to the scheduler (Redis RPC in direct mode; queued for polling in webserver mode) |

## Auto Report

| Path | Purpose |
|------|---------|
| `btu.btu_core.auto_report.run_btu_report` | Scheduled report delivery |

## Utilities

| Path | Purpose |
|------|---------|
| `btu.Result` | Success/failure result type |
| `btu.get_system_datetime_now` | Timezone-aware now for site |
