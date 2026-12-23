# Background Tasks Unleashed

**BTU** gives Frappe and ERPNext a built-in screen for background work: Tasks, Schedules, and Logs,
all in the Desk. Your users can create a schedule, change it, run a Task on demand, and read exactly
what happened, without a developer, SSH, or a deploy.

It's free and open source: [Datahenge/btu](https://github.com/Datahenge/btu).

## What you get

- **Tasks** run any Python function, with arguments you set in the Desk.
- **Schedules** use cron, written in *local* time, with a time zone per Schedule. BTU handles UTC
  and Daylight Saving Time.
- **Logs** keep the full story of every run: what it printed, what it returned, how long it took,
  and whether it worked.
- **Email** when a Task starts, succeeds, fails, or times out.
- **Run Later** defers one-off work to a future time, where you can see it waiting.
- **An optional allow-list** limits which Python functions Tasks may call. It is off by default; when
  you turn it on, everything not listed is blocked. See
  [Restricting which functions Tasks can call](using/task-allow-list.md).

<figure class="btu-screenshot" markdown="span">
![BTU Task Log for a completed weather task](assets/images/btu-task-log.png)
<figcaption>A Task Log: what the Task printed (Standard Output) and what it returned (Result Message)</figcaption>
</figure>

## Who it's for

BTU is for automation the *business* owns: work that someone configures, adjusts, and checks on,
rather than work fixed in an app's code.

I built BTU in 2021 for an e-commerce food delivery company running ERPNext. It went into production
in April 2022, and it has completed hundreds of thousands of Task runs there since. Typical jobs:
loading data on demand, reconciling data between systems on a schedule, and emailing reports.

**When you don't need it:** if a schedule is fixed in your app's code and never changes in
production, Frappe's built-in scheduler (`scheduler_events` in `hooks.py`) is fine. See
[Why BTU](get-started/why-btu.md).

## How it fits together

BTU is two open-source pieces:

1. **The BTU app** ([Datahenge/btu](https://github.com/Datahenge/btu)): a Frappe app with the Tasks,
   Schedules, Logs, and settings.
2. **The BTU Scheduler** ([Datahenge/btu_scheduler_py](https://github.com/Datahenge/btu_scheduler_py)):
   a small service that watches the clock and tells the app when each Schedule is due.

Frappe's own RQ workers run the Tasks. You need the scheduler for Schedules; Tasks you run by hand
work without it. See [How the scheduler works](scheduler/index.md).

## Get started

[Your first task :material-arrow-right:](get-started/first-task.md){ .md-button .md-button--primary }
[Installation](get-started/installation.md){ .md-button }

## Requirements

- Frappe Framework v16, with Redis and RQ workers. (For Frappe v15, use the `version-15` branches of
  both repositories.) ERPNext is optional.
- MariaDB or PostgreSQL.
- The BTU Scheduler running all the time, on the same server or in its own container. It needs
  Python 3.11 or newer.
