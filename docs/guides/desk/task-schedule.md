# BTU Task Schedule

Links a BTU Task to cron timing.

## Fields

| Field | Notes |
|-------|-------|
| Task | Link to BTU Task |
| Cron | Standard five-field cron |
| Time Zone | IANA name; cron interpreted locally |
| Enabled | When off, scheduler skips |

## Save behaviour

Saving tells the scheduler to reload the schedule: right away over Redis RPC in direct mode, or at its next poll in webserver mode. In direct mode, if the scheduler is offline, the save still succeeds, with a warning.

## Requires scheduler

Cron firing needs `btu-scheduler run-daemon` running continuously.

See [Recurring schedule recipe](../../recipes/recurring-schedule-with-timezone.md).
