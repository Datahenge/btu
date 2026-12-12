# Run a task on demand

Execute a BTU Task immediately without waiting for cron.

## From the Desk

Open the **BTU Task** (it must be *Submitted*) and click:

- **Run via RQ Worker**: queues the Task for a worker, exactly like a scheduled run.
- **Run on Web Server**: runs it right away, inside your browser's request.

## From bench

```bash
bench --site YOUR_SITE execute btu.btu_core.task_runner.run_task_by_id \
  --kwargs "{'task_id': 'BTU-000000001', 'site_name': 'YOUR_SITE'}"
```

Replace `BTU-000000001` with your Task's name. This runs the Task in your terminal's bench process, not on a worker.

## Verify

Check **BTU Task Log** for a new row with a result of Success or Failed.
