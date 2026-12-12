# Scheduler configuration

The BTU Scheduler reads its settings from environment variables. They all start with
`BTU_SCHEDULER_`.

## Where settings come from

From highest priority to lowest:

1. The process environment (systemd `EnvironmentFile=`, Docker Compose `env_file:`, Kubernetes).
2. A `.env` file in the current directory.
3. `$XDG_CONFIG_HOME/btu-scheduler/.env`, usually `~/.config/btu-scheduler/.env`.
4. Built-in defaults.

The process environment always wins. Use the `.env` files on a development machine; use the process
environment in production. `btu-scheduler config path` shows which file it reads, and
`btu-scheduler config show` shows the settings it ended up with (secrets hidden).

## Connectivity mode

`BTU_SCHEDULER_CONNECTIVITY_MODE` decides how the scheduler reaches the site, and so which settings
it needs. See [How the scheduler works](index.md#two-connectivity-modes).

| Value | Reaches the site through | Needs database and Redis settings? |
|-------|--------------------------|------------------------------------|
| `direct` (the default) | The database and Redis, plus the web server to fire Tasks | Yes |
| `webserver` | The web server only | No |

In webserver mode, tell the site too, so BTU doesn't wait for Redis replies that will never come:

```bash
bench --site YOUR_SITE set-config btu_scheduler_connectivity_mode webserver
```

## The scheduler's User

The scheduler signs in to the site with an API key and secret. Create a User for it, give that User
**only** the **BTU Scheduler** role, and generate its keys. The role has no Desk access, and BTU's
scheduler endpoints refuse anyone without it (or System Manager).

Scheduled Tasks don't run as this User. They run as **BTU Configuration → Run Scheduled Tasks As**
(Administrator by default), so the scheduler's User needs nothing else.

## Required in both modes

| Variable | What it is |
|----------|------------|
| `BTU_SCHEDULER_WEBSERVER_IP` | The Frappe web server's host name or address. (Despite the name, a DNS name or Docker service name works.) |
| `BTU_SCHEDULER_WEBSERVER_PORT` | Its port, for example `443`, or `8000` inside a Docker network. |
| `BTU_SCHEDULER_WEBSERVER_TOKEN` | `token <api_key>:<api_secret>` for the scheduler's User. Keep it secret. |
| `BTU_SCHEDULER_SCHEDULER_POLLING_INTERVAL` | Seconds between checks for due Schedules. In webserver mode, also how often it polls for commands. `30` is typical. |
| `BTU_SCHEDULER_FULL_REFRESH_INTERNAL_SECS` | Seconds between full reloads of every Schedule. `30` is typical. (The name really is spelled "INTERNAL".) |

## Required in direct mode only

| Variable | What it is |
|----------|------------|
| `BTU_SCHEDULER_SQL_TYPE` | `mariadb` or `postgres` |
| `BTU_SCHEDULER_SQL_HOST` | Database host |
| `BTU_SCHEDULER_SQL_PORT` | Database port |
| `BTU_SCHEDULER_SQL_DATABASE` | The site's database name |
| `BTU_SCHEDULER_SQL_USER` | Database user |
| `BTU_SCHEDULER_SQL_PASSWORD` | Database password |
| `BTU_SCHEDULER_RQ_HOST` | Redis host: the same Redis as the bench's `redis_queue` |
| `BTU_SCHEDULER_RQ_PORT` | Redis port |

## Optional

| Variable | Default | What it is |
|----------|---------|------------|
| `BTU_SCHEDULER_CONNECTIVITY_MODE` | `direct` | `direct` or `webserver` |
| `BTU_SCHEDULER_WEBSERVER_HOST_HEADER` | unset | The site name, sent as the `Host` header. Needed when the bench serves more than one site, or when you connect by service name. |
| `BTU_SCHEDULER_RQ_PASSWORD` | unset | Redis password, if Redis needs one (direct mode) |
| `BTU_SCHEDULER_STARTUP_WAIT_SECS` | `120` | At startup, how long to keep retrying while the Frappe web server can't be reached (for example, when the scheduler starts at the same moment as the bench). |
| `BTU_SCHEDULER_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` |
| `BTU_SCHEDULER_TRACING_LEVEL` | unset | Old name for `LOG_LEVEL` |

The definitive list is `btu_scheduler/lib/config.py` in
[btu_scheduler_py](https://github.com/Datahenge/btu_scheduler_py).
