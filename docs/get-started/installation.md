# Installation

Install **both** components and verify they work together. ERPNext is not required — any Frappe v16 site with RQ workers is sufficient. (For Frappe v15, use the `version-15` branches of both repositories.)

## Part 1 — BTU Frappe app

From your bench directory:

```bash
bench get-app --branch version-16 https://github.com/Datahenge/btu
bench --site YOUR_SITE install-app btu
bench --site YOUR_SITE migrate
bench restart
```

Confirm the **Automated Tasks** workspace appears in the Desk.

## Part 2 — BTU Scheduler (Python)

The scheduler is **not** a Frappe app. Do not clone it into `apps/`.

First, choose its connectivity mode. On a Docker stack, use **webserver mode** and follow [Run the scheduler in Docker](../scheduler/run-in-docker.md) instead of the rest of this part. The steps below install the scheduler on a server, in either mode.

```bash
python3 -m venv ~/venvs/btu-scheduler
source ~/venvs/btu-scheduler/bin/activate
git clone https://github.com/Datahenge/btu_scheduler_py.git
cd btu_scheduler_py
# direct mode (the default) needs the SQL drivers:
pip install -e ".[direct]"
# webserver mode needs none:
# pip install -e .
```

Create configuration (see [Scheduler configuration](../scheduler/scheduler-config.md)):

```bash
mkdir -p ~/.config/btu-scheduler
cp .env.example ~/.config/btu-scheduler/.env
# edit BTU_SCHEDULER_* variables for your site
nano ~/.config/btu-scheduler/.env
```

Required settings include the Frappe API token for enqueue and, in direct mode, database credentials (same DB as your Frappe site) and the Redis/RQ host. Webserver mode needs no database or Redis settings; see [Run the scheduler in Docker](../scheduler/run-in-docker.md).

Start the daemon:

```bash
btu-scheduler run-daemon
```

For production, run under systemd or your process supervisor. See [Run the scheduler](../scheduler/run-scheduler.md).

## Part 3 — RQ workers

BTU tasks execute via Frappe RQ workers:

```bash
bench worker --queue short,default,long
```

Queue names must match values on BTU Task forms (loaded from `common_site_config.json`).

## Part 4 — Verify together

1. Open **BTU Configuration** in the Desk.
2. Check that the scheduler can reach the site. In direct mode, click **Send 'ping' to Scheduler** and look for an acknowledgement. In webserver mode that button is disabled; instead, the top of the form shows when the scheduler last polled (green if within the last two minutes).
3. Click **Create Ping Task (10 s wait)**. It creates and submits a test **BTU Task** that runs `btu.diagnostics.smoke.ping_with_wait`.
4. Create a **BTU Task Schedule** on that task (e.g. every 5 minutes) and confirm a **BTU Task Log** appears after the next fire.

## Linux build note

If you build scheduler dependencies from source on Debian/Ubuntu:

```bash
apt install pkg-config libsystemd-dev
```

## Next steps

- [Configuration overview](configuration-overview.md)
- [Mental model](../concepts/mental-model.md)
- [Set up Run Later poller](../recipes/set-up-run-later-poller.md)
