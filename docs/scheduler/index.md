# Scheduler

The **BTU Scheduler** ([btu_scheduler_py](https://github.com/Datahenge/btu_scheduler_py)) is a standalone Python daemon — mandatory for cron-based Task Schedules.

## Responsibilities

- Read enabled BTU Task Schedules: from the site database (direct mode), or from BTU's API endpoints (webserver mode)
- Evaluate cron expressions with per-schedule time zones
- At fire time, call the Frappe web server over HTTP to enqueue the linked BTU Task
- Receive reload and cancel commands: over Redis RPC (direct mode), or by polling BTU's API (webserver mode). Only direct mode answers a ping.

On a Docker stack, use webserver mode: see [Run in Docker (webserver mode)](run-in-docker.md).

## Not responsible for

- Running Python task code (RQ workers do that)
- Storing Task Logs (Frappe app does that)
- Desk UI

## Legacy

The Rust [btu_scheduler_daemon](https://github.com/Datahenge/btu_scheduler_daemon) is **retired**. See [Legacy Rust scheduler](../internals/legacy-rust-scheduler.md).

## Operations

- [Install scheduler](install-scheduler.md)
- [Scheduler configuration](scheduler-config.md)
- [Run the scheduler](run-scheduler.md)
- [Run in Docker (webserver mode)](run-in-docker.md)
