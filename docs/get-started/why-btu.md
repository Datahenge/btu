# Why BTU?

Frappe ships **Scheduled Job Types** and `scheduler_events` in `hooks.py`. That works when schedules are fixed in application code and only developers change them.

BTU exists for a different audience: **operations and power users** who need to configure, inspect, and audit background work from the Desk — without SSH, deploys, or Python edits.

## What BTU adds

| Capability | Frappe built-in | BTU |
|------------|-----------------|-----|
| Schedules editable in UI | Limited | Full cron + timezone per schedule |
| Task output logging | Minimal | Complete stdout/stderr in Task Log |
| Email on failure | Ad hoc | Built into Task / Schedule |
| Deferred execution with visibility | RQ delay (opaque) | Run Later DocType + poller |
| Non-developer ownership | No | Yes |

## One product, two repos

BTU is intentionally split:

| Component | Repo | Why separate |
|-----------|------|--------------|
| Frappe app | [Datahenge/btu](https://github.com/Datahenge/btu) | Only a Frappe app provides Desk, DocTypes, permissions |
| Scheduler daemon | [Datahenge/btu_scheduler_py](https://github.com/Datahenge/btu_scheduler_py) | Must run continuously; cannot live in `apps/` or as a Frappe app |

How they talk depends on the scheduler's connectivity mode:

- **Webserver mode** (the simplest choice on Docker): the scheduler talks only to the Frappe web server, over HTTP. It reads schedules, picks up commands, and fires Tasks through BTU's API endpoints. It needs no database or Redis access.
- **Direct mode** (the default): the scheduler reads schedules from the site database and receives commands over Redis (Redis RPC). It fires Tasks through the Frappe web server.

In both modes, Frappe's RQ workers run the Tasks.

The legacy Rust scheduler ([btu_scheduler_daemon](https://github.com/Datahenge/btu_scheduler_daemon)) is **retired**. Use `btu_scheduler_py` only.

## When BTU is not the right tool

- One-off `frappe.enqueue` from custom app code with no UI requirement
- Fixed cron in your app's `hooks.py` that never changes in production
- Work that must run inside Frappe's web request lifecycle

For everything else that looks like **business-configured automation**, BTU is the intended product.
