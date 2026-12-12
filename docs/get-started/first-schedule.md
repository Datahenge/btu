# Your first schedule

This continues [Your first task](first-task.md). You'll run the weather Task on a schedule, in your own
time zone, and then change the schedule without touching any code.

!!! info "What you need"
    The weather Task from [Your first task](first-task.md), and the BTU Scheduler running (see
    [Installation](installation.md)). Without the scheduler, nothing runs on a schedule.

## 1. Create the Schedule

Open the **Get current weather** Task, and in **Connections**, add a **BTU Task Schedule**. (Or create
one from the list, and pick the Task.)

| Field | Value |
|-------|-------|
| Cron String | `*/5 * * * *` (every 5 minutes, so you don't wait long) |
| Schedule Time Zone | Your own, for example `America/Los_Angeles` |
| Enabled | ticked |

New Schedules start *disabled*, so don't skip **Enabled**.

Save. **Schedule Description** fills itself in ("Every 5 minutes"), so you can check that the cron
string says what you meant. If cron is new to you, click **Cron Helper** to build one in a dialog.

## 2. Watch it run

Within five minutes, a new **BTU Task Log** appears for the Task, and another every five minutes after
that. Its **Task Schedule** field shows which Schedule started it.

Nothing appears? See [Schedules never run](../scheduler/troubleshooting.md#schedules-never-run).

## 3. Change it

Every five minutes is too often for a weather report. Change the **Cron String** to `0 7 * * *`
(7:00 AM every day) and save.

That's all. BTU tells the scheduler about the change, and from now on the Task runs at 7:00 AM *in
your time zone*, all year, including after the clocks change.

## 4. Get an email when it fails

On the Task's **Email** tab, add your address and tick **On Error**. If the weather service is ever
down, you'll hear about it. (This needs a **Default Email Account** in BTU Configuration. See
[Email](../using/email.md).)

## What you learned

- A **BTU Task Schedule** runs a Task on a cron string, in the time zone you choose.
- Changing a Schedule is a save in the Desk. No code, no deploy.
- New Schedules start disabled.

**Next:** everything a Schedule can do, including Daylight Saving Time, is in
[Schedules](../using/schedules.md).
