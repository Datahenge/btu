# Why BTU?

*I'm Brian Pond, and I wrote BTU. Here's why.*

In 2021 I needed Python code in Frappe and ERPNext to run:

1. On a schedule the *users* define.
2. On background workers, not web server threads.
3. Reliably, picking up again by itself after a reboot.
4. With schedules users can change in the browser, and confidence the scheduler picks up the change.
5. With *all* of a run's output captured in a log a human can read, in the Desk.
6. And it would be nice if ERPNext and the scheduler could talk to each other.

Frappe's **Scheduled Job Types** couldn't do the last three. So I wrote my own.

## What's wrong with the built-in scheduler?

Nothing, for what it's built for. But in plain Frappe:

- You schedule a task by writing Python in `hooks.py`. Users have no screen for it.
- You can't change a schedule without changing code, and deploying it.
- Every schedule uses the site's one time zone, from System Settings.
- Task output is lost, or ends up in a file on the server.
- There's no built-in email when a task fails.
- And how would you write a report about your background tasks?

Then there's time zones. Before writing BTU, I tried RQ Scheduler, a scheduler for the same job
queue Frappe uses. It wanted cron written in UTC. That's great for computers, and awful for people.

Say a job must run at 7:00 PM local time, every evening, all year. With UTC cron, you write the
expression for the current UTC offset. You set a reminder for the morning after Daylight Saving Time
starts. You log in, and rewrite the expression for the *new* offset. Then you do the same for every
other schedule you have. Twice a year, forever.

😬

In BTU you write `0 19 * * *` and pick `America/Los_Angeles`, whatever the site's own time zone is.
That's it. (Getting the clock changes
exactly right took me far too long. Not because I worked on it for years, but because I never had
the focused time to finish it. The details are in
[Time zones and Daylight Saving Time](../using/schedules.md#time-zones-and-daylight-saving-time).)

## Why two pieces?

The scheduler has to run all the time, on its own clock. A Frappe app only runs when something calls
it: a web request, or a worker job. I looked at teaching Frappe to start a scheduler on boot, and at
forking an existing RQ scheduler. Neither held up. Frappe's web server runs several workers, but the
schedule needs exactly one keeper. And I wanted Tasks to stay on schedule even while the web server
restarts.

So BTU is a Frappe app (the Tasks, Schedules, and Logs) plus a small, separate scheduler service.
The first scheduler was written in Rust. Since BTU v15 it's written in Python
([btu_scheduler_py](https://github.com/Datahenge/btu_scheduler_py)), and the Rust version is retired.

In 2026, BTU v16 added *webserver mode*: the scheduler talks to the site only through its web server,
with no database or Redis access. That makes it a good neighbor in a Docker deployment. See
[How the scheduler works](../scheduler/index.md).

## When BTU isn't the right tool

- One-off `frappe.enqueue()` calls from your own code, with no need for a screen.
- A schedule fixed in your app's `hooks.py` that never changes in production.
- Work that must happen inside a web request.

For automation the business configures and wants to see, BTU is the tool.

## Five years on

BTU has run in production since April 2022, for an e-commerce food delivery company. It's completed
hundreds of thousands of Task runs there.

I've been its only author. For four and a half years I wrote every line by hand; in 2026, AI agents
helped me port it to Frappe v16 and find bugs I'd chased for years.

## Want to help?

BTU has never had a human contributor, and I'd really like to change that. If you find a bug, want a
feature, or spot a mistake in these docs, open an issue or a pull request on
[GitHub](https://github.com/Datahenge/btu).
