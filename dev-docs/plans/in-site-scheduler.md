# Plan: an in-site scheduler, for Frappe Cloud

Status: **DRAFT. Claude's proposal (2026-12-12), not yet approved by Brian.** Nothing here is
decided; the open questions at the end are Brian's to answer.

## Why

On Frappe Cloud you can't run a separate service, so there's no BTU Scheduler. BTU Schedules would
never run. The idea (Brian's, 2026-12-12): let a Frappe scheduled job in BTU's `hooks.py` act as the
clock, and have it do what the BTU Scheduler does today: find the Schedules that came due, and queue
them.

## Facts this plan depends on (checked in Frappe's source, 2026-12-12)

- **Frappe's scheduler ticks every 4 minutes by default in v16** (`DEFAULT_SCHEDULER_TICK = 4 * 60`
  in `frappe/utils/scheduler.py`), and every 60 seconds in v15. So a `* * * * *` job in `hooks.py`
  really runs about every 4 minutes on v16. **Each tick must fire everything that came due since the
  previous tick**, not just "what's due now".
  - *Why:* frappe/frappe PR #26657, "perf: Slightly efficient scheduling" (Ankush Menat,
    2024-06-04). Frappe's most frequent built-in jobs (the "All" event) run every 4 minutes, so a
    1-minute tick found nothing to do 3 times in 4, for every site on the bench. The tick is now
    aligned to the clock (:00, :04, :08, ...). The PR states the cost: "Anything not aligned with
    the scheduler interval will be delayed."
  - *Changing it:* `scheduler_tick_interval` in `common_site_config.json` (for example `60`) sets
    another tick. Frappe aligns only the 4-minute default to the clock; a custom tick runs every N
    seconds from whenever the scheduler started. A self-hosted bench can set it.
  - *Unknown:* whether Frappe Cloud lets a customer set `scheduler_tick_interval`, on a private
    bench or a shared one. To check with Frappe Cloud before deciding open question 1.
  - *Effect on BTU today:* none on the BTU Scheduler, which keeps its own clock. BTU's own
    `0/5 * * * *` timeout check runs at the next 4-minute mark after it comes due, so a stuck log
    is marked Timeout a few minutes later than its cron suggests.
- **Dormant sites.** On Frappe Cloud only, `is_dormant()` skips scheduling for a site with no user
  activity in the last `dormant_days` (System Settings). BTU's tick would stop with it. For
  unattended automation, that matters.
- **Skipped ticks.** If the previous run of a scheduled job is still waiting in the queue (busy
  workers), Frappe skips queueing it again ("Skipped queueing ... found in queue").
- **Frappe's scheduler must be enabled** on the site. (BTU Configuration already warns when it
  isn't.)
- Frappe evaluates `hooks.py` cron in the site's time zone, and stores `last_execution` naive.

## Proposed design *(Claude's proposal)*

1. **A third connectivity mode**, `in-site` (name open), set like today's:
   `btu_scheduler_connectivity_mode`.
2. **A tick job in `hooks.py`:** `scheduler_events = {"cron": {"* * * * *": [".../tick"]}}`. It does
   nothing unless the mode is `in-site`, so a site is never driven by both the tick and an external
   scheduler.
3. **Each tick:**
   - takes a database advisory lock (as the Run Later poll does), so two ticks never overlap;
   - for each enabled Schedule, lists the times it came due between the previous tick and now, in
     the Schedule's own time zone;
   - queues each one through the same code the scheduler's endpoint uses today (moved into a
     function both can call);
   - records the time it got to.
4. **Daylight Saving Time:** the same rules as the BTU Scheduler (spring-forward runs at the
   transition; fall-back runs once per local slot; 15-minute schedules run in both copies of the
   repeated hour). The cron and DST code moves from btu_scheduler_py into BTU, the way
   `btu/temporal.py` was done: copied, reviewed, tested.
5. **State lives in the database**, not Redis, so it survives a Redis flush: a "last fired" time per
   Schedule (also useful to show users on the Schedule form), and the "already fired for this local
   slot" record for the fall-back hour.
6. **No command channel.** The tick reads Schedules from the database every time, so saving a
   Schedule needs no reload command; in this mode `SchedulerAPI` sends nothing.
7. **Visibility:** BTU Configuration shows when the tick last ran (like the webserver-mode "last
   polled" banner), and warns when the site is dormant.

## Phases

1. Move cron + DST logic into BTU, with tests (no behavior change).
2. Move "queue this Schedule" into a function the endpoint and the tick share.
3. The tick, the mode, state, and the BTU Configuration banner.
4. Test on a v16 site with the default 4-minute tick, and on v15 (60 seconds).
5. Docs: a "Frappe Cloud" page, and the mode in How the scheduler works.

## Open questions for Brian

1. **Missed runs.** A tick arrives 4 minutes after the previous one. A once-a-minute Schedule came
   due 4 times: run it **once**, or **4 times**? A daily 7:00 Schedule: run it at 7:03 when the
   tick arrives (late), or skip it?
2. **How late is too late?** After an outage of several hours, should old due times be dropped
   beyond some limit (say 1 hour), instead of all firing at once?
3. **Frappe Cloud only, or everywhere?** No second service suits small self-hosted sites too. But it
   reverses a 2021 reason for a separate daemon: keeping schedules running even when the site isn't
   healthy.
4. **Dormant sites:** document it and warn, or also try to prevent it (for example, by keeping the
   site "active")? Preventing it may work against Frappe Cloud's intent.
5. **The mode's name.**
6. **Is v15 in scope?** It ticks every 60 seconds by default, which fits better.
