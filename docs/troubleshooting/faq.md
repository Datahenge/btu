# FAQ

## Do I need ERPNext?

No. BTU depends only on Frappe Framework.

## Why not Frappe Scheduled Job Types?

Scheduled Job Types and `scheduler_events` are developer hooks — schedules live in code, require deploys, and are opaque to non-developers. BTU targets **business-configured** automation with Desk visibility and full logs.

## Why two repos but one product?

The Frappe app provides UI, DocTypes, and RQ enqueue. The scheduler daemon must run continuously outside Frappe to evaluate cron — it cannot be a Frappe app or live in `apps/`. Both are **required** for recurring schedules. Documentation is unified here; code stays in two GitHub repos by necessity.

See [Why BTU](../get-started/why-btu.md).

## Which scheduler should I install?

**Only** [btu_scheduler_py](https://github.com/Datahenge/btu_scheduler_py). The Rust [btu_scheduler_daemon](https://github.com/Datahenge/btu_scheduler_daemon) is retired.

## Schedules never fire

1. Is the scheduler running (`btu-scheduler run-daemon`, or its container)?
2. Can it reach the site? In direct mode, does **Send 'ping' to Scheduler** in BTU Configuration get a reply? In webserver mode, does BTU Configuration show a recent poll?
3. Is the schedule **Enabled**?
4. In direct mode: are the scheduler's SQL settings correct (the same database as the site)? In webserver mode: are its API key and `Host` header correct, and does its User have the **BTU Scheduler** role?

## Tasks stuck In-Progress

Check worker is running, queue name matches, and review worker logs. BTU housekeeping marks long In-Progress logs timed out.

## Run Later never executes

Configure [Run Later poller](../recipes/set-up-run-later-poller.md) (BTU Task + Schedule every 1–5 min).
