# Command line

BTU is primarily Desk-driven. Useful bench commands:

## Run a task by ID

```bash
bench --site SITE execute btu.btu_core.task_runner.run_task_by_id \
  --kwargs "{'task_id': 'BTU-000000001', 'site_name': 'SITE'}"
```

## Run Later test enqueue

```bash
bench --site SITE execute btu.btu_core.run_later.test_one
```

## Diagnostics

```bash
bench --site SITE execute btu.diagnostics.smoke.ping_with_wait \
  --kwargs "{'seconds_to_wait': 2}"
bench --site SITE execute btu.diagnostics.rq_workers.test_rq_workers1
```

## Scheduler CLI

On the scheduler host (not bench):

```bash
btu-scheduler config show
btu-scheduler config path
btu-scheduler run-daemon
```

Commands that read or change the scheduler's queue directly need direct mode. In webserver mode the queue lives in the daemon's memory.

Legacy Rust `btu_scheduler` binary is retired.
