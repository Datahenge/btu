# Configuration overview

BTU configuration is split across two sides of the product.

## Frappe app — BTU Configuration

Single DocType: **BTU Configuration** (singleton).

| Area | Purpose |
|------|---------|
| Environment Prefix | Prefix for email subjects (e.g. `PROD`, `STAGING`) |
| Default email account | Frappe Email Account used for notifications |
| Default task settings | Default queue name, max task duration |
| Scheduler buttons | Ping the scheduler (direct mode only), resubmit all schedules |

See [BTU Configuration guide](../guides/desk/configuration.md) and [Reference → Configuration fields](../reference/configuration-fields.md).

## Scheduler — environment variables

The Python scheduler reads `BTU_SCHEDULER_*` variables from:

- Process environment (systemd, Docker, Kubernetes), and/or
- `~/.config/btu-scheduler/.env` (optional developer convenience)

Process environment **always wins** over the `.env` file.

See [Scheduler configuration](../scheduler/scheduler-config.md) and [Reference → Scheduler environment variables](../scheduler/scheduler-env-vars.md).

## Shared infrastructure

What the scheduler shares with the site depends on its connectivity mode.

**Webserver mode:** nothing but the Frappe web server. The scheduler needs the site's URL, an API key for a User with the **BTU Scheduler** role, and the site's `Host` header if the bench serves more than one site. Set `btu_scheduler_connectivity_mode` to `webserver` in the site config too, so BTU knows not to wait for Redis replies. See [Run the scheduler in Docker](../scheduler/run-in-docker.md).

**Direct mode:** both components use the **same**:

- Site database (the scheduler reads Task Schedules directly)
- Redis instance (RQ job queues + `btu:scheduler:commands` RPC channel)

In direct mode, ensure `redis_queue` in `site_config.json` / `common_site_config.json` matches `BTU_SCHEDULER_RQ_HOST` and `BTU_SCHEDULER_RQ_PORT`.

## Checklist after install

- [ ] BTU app installed and migrated
- [ ] Scheduler `.env` or env vars set: Frappe API token, plus DB and Redis settings in direct mode
- [ ] `btu-scheduler run-daemon` running
- [ ] `bench worker` running with expected queues
- [ ] BTU Configuration shows the scheduler is alive (ping in direct mode, last poll in webserver mode)
