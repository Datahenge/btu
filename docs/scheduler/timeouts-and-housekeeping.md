# Timeouts and housekeeping

## In-progress log timeout

Every 5 minutes, `check_in_progress_logs_for_timeout` marks any Task Log still **In-Progress** after its Task's **Max Task Duration** as **Timeout**. It runs from Frappe's own scheduler (`scheduler_events` in `hooks.py`), so Frappe's scheduler must be enabled on the site.

## Run Later timeouts

`poll_for_ready_work` calls `identify_timeouts`, which marks **BTU Run Later** rows In-Progress for more than one hour as timed out, then retries them or gives up according to their retry rules.

## Scheduler polling

Tune `BTU_SCHEDULER_SCHEDULER_POLLING_INTERVAL` and `BTU_SCHEDULER_FULL_REFRESH_INTERNAL_SECS` for load vs responsiveness tradeoffs.
