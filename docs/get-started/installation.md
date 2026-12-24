# Installation

BTU has two parts: the **BTU app**, installed on your bench like any Frappe app, and the
**BTU Scheduler**, a small service that runs beside it. You need both for Schedules. (To try BTU
first, the app alone is enough: see [Your first task](first-task.md).)

Any Frappe v16 site with RQ workers will do; ERPNext is optional. For Frappe v15, use the
`version-15` branches of both repositories.

## 1. Choose how the scheduler connects

Decide this first, because it changes step 3.

- **Webserver mode:** the scheduler talks only to the Frappe web server, over HTTP. It needs no
  database or Redis access. Choose this on a **Docker** stack, or whenever you'd rather the scheduler
  didn't hold database credentials.
- **Direct mode** (the default): the scheduler reads the site's database and uses its Redis. Choose
  this on a traditional server where the scheduler runs beside the bench.

Not sure? On Docker, use webserver mode. On a plain server, either works. See
[How the scheduler works](../scheduler/index.md#two-connectivity-modes).

## 2. Install the BTU app

From your bench directory:

```bash
bench get-app --branch version-16 https://github.com/Datahenge/btu
bench --site YOUR_SITE install-app btu
bench --site YOUR_SITE migrate
bench restart
```

The **Automated Tasks** workspace now appears in the Desk.

## 3. Install the BTU Scheduler

The scheduler is *not* a Frappe app. Don't clone it into your bench's `apps/` folder.

=== "Webserver mode (Docker)"

    Follow [Run in Docker](../scheduler/run-in-docker.md). In short, you'll:

    1. Create a User with only the **BTU Scheduler** role, and generate its API key.
    2. Tell the site: `bench --site YOUR_SITE set-config btu_scheduler_connectivity_mode webserver`.
    3. Run the scheduler as its own Docker Compose project, on the ERPNext stack's network.

=== "Direct mode (server)"

    Follow [Run on a server](../scheduler/run-on-server.md). In short, you'll:

    1. Create a User with only the **BTU Scheduler** role, and generate its API key.
    2. Install the scheduler with its install script, or by hand.
    3. Give it the site's database and Redis settings, plus the API key.
    4. Run it under systemd.

Either way, [Scheduler configuration](../scheduler/configuration.md) lists every setting.

## 4. Make sure workers are running

BTU runs Tasks on Frappe's RQ workers. Under `bench start` or a production setup they're already
running. Otherwise:

```bash
bench worker --queue short,default,long
```

Each Task names a queue, and a worker must listen on it. See [Workers and queues](../scheduler/workers.md).

## 5. Check it all works

1. Open **BTU Configuration** in the Desk.
2. Check that the scheduler can reach the site:
    - **Direct mode:** click **Send 'ping' to Scheduler**, and look for a reply.
    - **Webserver mode:** that button is disabled. Instead, the top of the form says whether the
      scheduler is connected: green within two minutes of its last contact, orange if it has not contacted the
      site yet, red if it did and then went quiet.
3. Click **Create Ping Task (10 s wait)**. It creates and submits a test Task.
4. Give that Task a **BTU Task Schedule** that runs every few minutes, for example `*/3 * * * *`,
   and tick **Enabled**.
5. After the next run, a **BTU Task Log** appears with a result of **Success**.

If it doesn't, see [Troubleshooting](../scheduler/troubleshooting.md).

## Next

- [Your first task](first-task.md), then [Your first schedule](first-schedule.md).
- If you'll use [Run Later](../using/run-later.md), set up its poller.
