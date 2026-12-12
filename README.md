## Background Tasks Unleashed (BTU) v16

**BTU** gives Frappe and ERPNext a built-in screen for background work: Tasks, Schedules, and Logs,
all in the Desk. Users can create a schedule, change it, run a Task on demand, and read exactly what
happened, without a developer, SSH, or a deploy.

**Documentation: [btu.datahenge.com](https://btu.datahenge.com/)**

### What you get

* **Tasks** run any Python function, with arguments set in the Desk.
* **Schedules** use cron in *local* time, with a time zone per Schedule. BTU handles UTC and Daylight
  Saving Time.
* **Logs** keep every run's output, result, and timing.
* **Email** when a Task starts, succeeds, fails, or times out.
* **Run Later** defers one-off work, where you can see it waiting.

It's an alternative to Frappe's built-in Scheduled Job Types, for automation the business configures.

### Two pieces

1. This Frappe app.
2. The **[BTU Scheduler](https://github.com/Datahenge/btu_scheduler_py)**, a small service that tells
   the app when each Schedule is due. It's required for Schedules. It can run beside the bench, or in
   its own Docker container with no database access (webserver mode).

The older Rust scheduler is [retired](https://btu.datahenge.com/internals/legacy-rust-scheduler/).

### Installation

```bash
bench get-app --branch version-16 https://github.com/Datahenge/btu
bench --site YOUR_SITE install-app btu
```

Then install the BTU Scheduler, and make sure RQ workers are running. The
**[Installation guide](https://btu.datahenge.com/get-started/installation/)** covers both. For
Frappe v15, use the `version-15` branches.

### Quick links

| Topic | Link |
|-------|------|
| Try it in five minutes | [Your first task](https://btu.datahenge.com/get-started/first-task/) |
| Why BTU exists | [Why BTU](https://btu.datahenge.com/get-started/why-btu/) |
| Running the scheduler | [How the scheduler works](https://btu.datahenge.com/scheduler/) |
| Run Later | [Run Later](https://btu.datahenge.com/using/run-later/) |
| Changelog | [Changelog](https://btu.datahenge.com/get-started/changelog/) |

### Contributing

Bug reports, ideas, and pull requests are welcome. See [Why BTU](https://btu.datahenge.com/get-started/why-btu/#want-to-help).

### License

MIT, Datahenge LLC
