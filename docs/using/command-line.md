# Command line

BTU is meant to be run from the Desk, but a few things are handy from a terminal.

## On the bench

Run these from your bench directory.

Run a Task by its name, in your terminal's process (not on a worker):

```bash
bench --site YOUR_SITE execute btu.btu_core.task_runner.run_task_by_id \
  --kwargs "{'task_id': 'BTU-000000001', 'site_name': 'YOUR_SITE'}"
```

Queue a test entry for [Run Later](run-later.md), due in three minutes:

```bash
bench --site YOUR_SITE execute btu.btu_core.run_later.test_one
```

Check that a worker on the `default` queue picks up a job (watch the worker's log):

```bash
bench --site YOUR_SITE execute btu.diagnostics.rq_workers.test_rq_workers1
```

Run the ping function directly, to check that BTU imports and runs:

```bash
bench --site YOUR_SITE execute btu.diagnostics.smoke.ping_with_wait \
  --kwargs "{'seconds_to_wait': 2}"
```

## On the scheduler's host

The scheduler has its own command, `btu-scheduler` (also installed as `btu`):

```bash
btu-scheduler config path    # where it looks for its .env file
btu-scheduler config show    # its settings, with secrets hidden
btu-scheduler run-daemon     # run it in the foreground
```

Commands that read or change the scheduler's queue directly need direct mode. In webserver mode, the
queue lives in the scheduler's memory.
