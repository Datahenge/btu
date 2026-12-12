# How the scheduler works

BTU is two pieces of software:

1. **The BTU app** ([Datahenge/btu](https://github.com/Datahenge/btu)), a Frappe app. It holds your
   Tasks, Schedules, and Logs, and runs Tasks on Frappe's own RQ workers.
2. **The BTU Scheduler** ([Datahenge/btu_scheduler_py](https://github.com/Datahenge/btu_scheduler_py)),
   a small Python service. It watches the clock and tells the app when each Schedule is due.

The scheduler can't be part of the app. It must run all the time, on its own, and a Frappe app only
runs when something calls it. So it's a separate service, and you need it for any Schedule to run.

## What happens on a scheduled run

1. The scheduler reads the enabled Schedules and works out when each one runs next, in UTC.
2. When a Schedule is due, the scheduler calls the Frappe web server: "run this Schedule now."
3. BTU queues the Task for an RQ worker.
4. The worker runs the Task and writes its [Task Log](../using/logs.md).

The scheduler never runs your code. Workers do.

## Two connectivity modes

The scheduler reaches the site in one of two ways. Choose one when you install it.

=== "Webserver mode"

    The scheduler talks **only** to the Frappe web server, over HTTP. It reads Schedules, picks up
    commands, and fires Tasks through BTU's API endpoints. It needs no database or Redis access.

    ```mermaid
    flowchart LR
      S[BTU Scheduler] -->|HTTP + API key| W[Frappe web server]
      W --> R[(Redis queue)]
      K[RQ workers] --> R
      K --> D[(Database)]
    ```

    Use it on a Docker stack, or whenever the scheduler shouldn't hold database credentials.
    Commands such as "reload this Schedule" reach it at its next poll, up to one polling interval
    later. See [Run in Docker](run-in-docker.md).

=== "Direct mode"

    The scheduler reads Schedules straight from the site's **database**, and receives commands
    over **Redis**. It still fires Tasks through the Frappe web server.

    ```mermaid
    flowchart LR
      S[BTU Scheduler] -->|reads Schedules| D[(Database)]
      S <-->|commands| R[(Redis)]
      S -->|HTTP + API key| W[Frappe web server]
      W --> R
      K[RQ workers] --> R
      K --> D
    ```

    Commands arrive right away, and **Send 'ping' to Scheduler** works. This is the default. See
    [Run on a server](run-on-server.md).

In both modes the scheduler signs in as a User with only the **BTU Scheduler** role, and scheduled
Tasks run as the User in **Run Scheduled Tasks As**.

## What the scheduler does *not* do

- Run Python task code. RQ workers do that.
- Store Task Logs. The app does that.
- Provide any screens. Everything you see is in the app.

The older Rust scheduler (`btu_scheduler_daemon`) is retired. Use `btu_scheduler_py`. See
[Legacy Rust scheduler](../internals/legacy-rust-scheduler.md).
