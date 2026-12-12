# Background Tasks Unleashed (BTU)

**BTU** gives Frappe and ERPNext a built-in screen for background work: Tasks, Schedules, and Logs,
all in the Desk. Users can create a schedule, change it, run a Task on demand, and read exactly what
happened, without a developer, SSH, or a deploy.

**Documentation: [btu.datahenge.com](https://btu.datahenge.com/)**

In production since April 2022.

## What you get

* **Tasks** run any Python function, with arguments set in the Desk.
* **Schedules** use cron with a **time zone per Schedule**, whatever the site's own time zone is.
  BTU handles UTC and Daylight Saving Time.
* **Logs** keep every run's output, result, and timing, so you can see what happened without the
  server.
* **Email** when a Task starts, succeeds, fails, or times out.
* **Run Later** defers one-off work to a future time, where you can see it waiting.
* **Report delivery** runs a Frappe Report on a schedule and sends it by email, to a file, or to
  Slack.

It's an alternative to Frappe's built-in Scheduled Job Types, for automation the business configures
rather than automation fixed in an app's code.

## Two pieces

1. **This Frappe app**: the Tasks, Schedules, Logs, and settings.
2. **The [BTU Scheduler](https://github.com/Datahenge/btu_scheduler_py)**: a small service that
   watches the clock and tells the app when each Schedule is due. You need it for Schedules; Tasks
   you run by hand work without it. It connects in one of two ways:
   * **Webserver mode:** it talks only to the Frappe web server, with no database or Redis access.
     The natural choice in Docker, and fine anywhere.
   * **Direct mode:** it reads the site's database and uses its Redis.

The older Rust scheduler is [retired](https://btu.datahenge.com/internals/legacy-rust-scheduler/).

## Requirements

| | `version-16` branch | `version-15` branch |
|---|---|---|
| Frappe Framework | v16 | v15 |
| Database | MariaDB or PostgreSQL | MariaDB (see note) |
| BTU Scheduler | its `version-16` branch | its `version-15` branch |

ERPNext is optional. The BTU Scheduler needs Python 3.11 or newer.

Note: `version-15` also contains PostgreSQL code, written for one deployment that ran forked Frappe
and ERPNext repositories to get PostgreSQL support early. On standard Frappe v15, use MariaDB.

## Installation

```bash
bench get-app --branch version-16 https://github.com/Datahenge/btu
bench --site YOUR_SITE install-app btu
```

Then install the BTU Scheduler, and make sure RQ workers are running. The
**[Installation guide](https://btu.datahenge.com/get-started/installation/)** covers both modes.

## Quick links

| Topic | Link |
|-------|------|
| Try it in five minutes | [Your first task](https://btu.datahenge.com/get-started/first-task/) |
| Why BTU exists | [Why BTU](https://btu.datahenge.com/get-started/why-btu/) |
| Running the scheduler | [How the scheduler works](https://btu.datahenge.com/scheduler/) |
| Something's wrong | [Troubleshooting](https://btu.datahenge.com/scheduler/troubleshooting/) |
| What changed | [Changelog](https://btu.datahenge.com/get-started/changelog/) |

## Contributing

Bug reports, ideas, and pull requests are welcome: [open an issue](https://github.com/Datahenge/btu/issues).

* Start with [AGENTS.md](AGENTS.md): the project map and conventions (written for AI agents, and
  just as useful for people), including how to test on a local bench.
* Most tests in `btu/tests/` need no database.
* Maintainer notes, decision records, and known improvement ideas are in [dev-docs/](dev-docs/).

## License

MIT. Copyright Datahenge LLC.
