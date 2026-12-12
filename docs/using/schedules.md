# Schedules

A **BTU Task Schedule** says *when* a Task runs, as a cron expression in a time zone you choose.
You write the schedule in local time, the way people think about it ("7:00 PM, Pacific"), and BTU
handles the conversion to UTC, including Daylight Saving Time.

Schedules need the [BTU Scheduler](../scheduler/index.md) running. Without it, Tasks can still run
by hand or through [Run Later](run-later.md), but nothing runs on a schedule.

## Create a Schedule

1. Open the Task, or create a new **BTU Task Schedule** and pick the **Task**.
2. Enter a **Cron String**, or click **Cron Helper** to build one in a dialog.
3. Choose a **Schedule Time Zone**. If you leave it blank, BTU uses the time zone in System Settings.
4. Tick **Enabled**. New Schedules start disabled.
5. Save.

**Schedule Description** fills itself in from the cron string ("At 07:00 PM, Monday through
Friday"), so you can check what you wrote.

## Fields

| Field | What it does |
|-------|--------------|
| Task | The BTU Task to run. |
| Enabled | When unticked, the scheduler ignores this Schedule. |
| Cron String | Five fields: minute, hour, day of month, month, day of week. See [Cron fields](../reference/schedule-cron-fields.md). |
| Schedule Time Zone | An IANA time zone, for example `America/Los_Angeles`. The cron string is read in this zone. |
| Function Arguments | Optional overrides for the Task's arguments, as a Python dictionary, for example `{'days': 30}`. Keys here replace the Task's keys of the same name. |
| Queue Name | Stored on the Schedule, but scheduled runs currently use the **Task's** queue. |

The **Email and Overrides** tab also has an email recipient table. A new Schedule copies its Task's
recipients, and you can change them per Schedule. **Simulate Log Email** sends a sample
notification, so you can check the recipients. See [Email](email.md).

## What happens when you save

Saving tells the scheduler to reload the Schedule:

- **Direct mode:** right away, over Redis. If the scheduler is offline, the save still works, with a
  warning.
- **Webserver mode:** at the scheduler's next poll (every 30 seconds in the example settings).

If the scheduler ever seems out of step, **Resubmit all Task Schedules** in
[BTU Configuration](configuration.md) sends every enabled Schedule again.

## Who a scheduled run runs as

Scheduled runs run as the User in **BTU Configuration → Run Scheduled Tasks As** (Administrator by
default). They never run as the scheduler's own API User.

## Time zones and Daylight Saving Time

Twice a year the clock does something strange, and BTU handles both cases:

**In spring, an hour disappears.** In North America on March 8, 2026, the clock jumped from 1:59 AM
straight to 3:00 AM. A Task scheduled for 2:30 AM that night runs at **3:00 AM**: thirty minutes
late, instead of a full day late.

**In autumn, an hour happens twice.** On November 1, 2026, the clock ran from 1:00 to 1:59 AM, then
went back and did it again. A daily (or hourly) Task scheduled for 1:30 AM runs **once**, at the
first 1:30. A Task that runs every 15 minutes runs at both 1:30s, because those really are two
different runs.

If your Task must run at an exact UTC moment, set **Schedule Time Zone** to `UTC`. Then nothing
shifts when local clocks change.

## Example: weekdays at 9:00 AM Eastern

| Field | Value |
|-------|-------|
| Cron String | `0 9 * * 1-5` |
| Schedule Time Zone | `America/New_York` |
| Enabled | ticked |

After the next 9:00 AM on a weekday, check **BTU Task Log** for the run.
