# Troubleshooting

Start with two checks. They answer most questions.

1. **Is the scheduler alive?** Open **BTU Configuration**. In direct mode, click
   **Send 'ping' to Scheduler**. In webserver mode, look at the banner at the top of the form: green means
   connected, orange means the scheduler has not contacted the site yet, and red means it did and then
   went quiet.
2. **Do workers run Tasks?** Click **Create Ping Task (10 s wait)**, then **Run via RQ Worker** on the
   new Task, and check its Task Log.

If both work, the problem is in one Task or Schedule. If the first fails, see
[Schedules never run](#schedules-never-run). If the second fails, see
[Workers and queues](workers.md).

## Schedules never run

- **Is the scheduler running?** `systemctl status btu-scheduler`, or `docker compose ps` for its
  container. Read its log for errors.
- **Is the Schedule enabled?** New Schedules start disabled.
- **Is the cron string in the time zone you meant?** Check **Schedule Description** and
  **Schedule Time Zone**.
- **Can the scheduler reach the site?**
    - *Direct mode:* are its database and Redis settings correct, and do they point at the same
      database and Redis as the site?
    - *Webserver mode:* are its API key and `BTU_SCHEDULER_WEBSERVER_HOST_HEADER` correct? Does its
      User have the **BTU Scheduler** role? Is the site's `btu_scheduler_connectivity_mode` set to
      `webserver`?
- **Has the scheduler heard about your change?** Click **Resubmit all Task Schedules** in
  BTU Configuration.

## The scheduler logs "Waiting for the Frappe web server"

At startup, the scheduler checks which Frappe site it reached. If the web server isn't answering yet,
it retries every 5 seconds for up to `BTU_SCHEDULER_STARTUP_WAIT_SECS` (2 minutes by default). That's
normal when the scheduler starts at the same moment as the bench, for example from the bench's
`Procfile` under `bench start`.

If the wait runs out: in **direct mode** the scheduler carries on, with a warning, and queues Tasks
once the web server answers; in **webserver mode** it stops. Check that the web server is running,
and that `BTU_SCHEDULER_WEBSERVER_IP` and `BTU_SCHEDULER_WEBSERVER_PORT` point at it.

A definite failure (the wrong site, a rejected token, a missing role) works the same way: **direct
mode** logs "Frappe site check failed" and keeps running, but can't queue Tasks until it's fixed;
**webserver mode** stops. Either way, the log says what's wrong.

## The scheduler gets "401" from the site

The site rejected the scheduler's API token. Check, in order:

- **Is the token right?** It's `token <api_key>:<api_secret>` for the scheduler's User, and the
  User is enabled.
- **Is the request reaching the right site?** On a development bench, `bench serve` (and
  `bench start`) serves only the bench's default site, whatever the `Host` header says. If the
  scheduler's site isn't the default, its requests reach a site where its User doesn't exist.
  Serve the site on its own port with `bench --site YOUR_SITE serve --port 8002`, and point
  `BTU_SCHEDULER_WEBSERVER_PORT` there. In production, behind nginx, check that
  `BTU_SCHEDULER_WEBSERVER_HOST_HEADER` is the site's name.

## A run was skipped

BTU skips a run if the Task still has a log that's **In-Progress**: one run at a time, per Task. If
the earlier run is genuinely still going, that's working as intended. If it crashed, see the next
section.

## Tasks stuck In-Progress

A log stays In-Progress when its run never finished: the worker stopped, the job never reached a
worker, or the run is still going.

- Is a worker listening on the Task's **Queue Name**?
- Read the worker's log.
- Every 5 minutes, BTU marks any log In-Progress for longer than its Task's **Max Task Duration** as
  **Timeout**. This check runs from Frappe's own scheduler, so it only happens if Frappe's scheduler
  is enabled on the site (`bench --site YOUR_SITE scheduler status`).

Until a stuck log is cleared, BTU skips new runs of that Task.

## Run Later never runs anything

Run Later needs its poller: a BTU Task that calls `poll_for_ready_work`, on a Schedule every few
minutes. See [Run Later](../using/run-later.md#set-up-the-poller-first).

## Task Log shows an ImportError

The worker couldn't import the function. Check the path for typos, check that the app is installed
on the bench where the worker runs, and restart the workers after a deploy.

## Task Log says the function is not on the allow-list

A Task is **Failed** with a message like *"Function 'myapp.tasks.run' is not on this site's allow-list
of Task functions"*, or a Task will not save or run. The site restricts which functions Tasks may call,
and this one is outside the list.

- Open **BTU Configuration → Security**. It says where the list comes from, and the allowed prefixes.
- To allow the function, add its prefix to the table (a System Manager), or to `site_config.json` and
  `bench restart` if the limit is set there. See
  [Restricting which functions Tasks can call](../using/task-allow-list.md).
- If the message says *"It resolves to 'posix.getcwd', which is not on the list"* (or *"It is defined at
  ..."*), the list is judged by where the function really is. List that full name, or its module.
- A decorator that does not use `functools.wraps` hides the function's name: it is judged as the
  decorator's inner `wrapper` and refused. Use `functools.wraps`.

## RQ job failed with a pickling error

Something passed a Python object (such as a Document or a function) instead of plain values. Pass
names, IDs, and dotted function paths as strings.

## No emails arrive

- Is **Default Email Account** set in BTU Configuration? Without it, BTU sends nothing.
- Does a recipient row have the right box ticked (**On Error**, and so on)?
- Is Frappe's email queue sending? Check **Email Queue** in the Desk.
- An email failure doesn't fail the Task, so a Task can show Success even when its email didn't go.

## Questions

**Do I need ERPNext?** No. BTU needs only Frappe Framework.

**Which scheduler should I install?** Only [btu_scheduler_py](https://github.com/Datahenge/btu_scheduler_py).
The Rust scheduler is retired.
