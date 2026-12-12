# Workers and queues

BTU runs every Task on Frappe's standard RQ workers: the same workers and Redis that Frappe uses for
its own background jobs. There's nothing extra to install.

## Queues

Each Task names a **Queue Name**. A worker must be listening on that queue, or the Task waits
forever. BTU offers the queue names from your bench's worker configuration (`common_site_config.json`),
and checks them on save.

The usual bench command starts a worker for the three standard queues:

```bash
bench worker --queue short,default,long
```

Under `bench start` or a production setup, the bench's own process configuration starts the workers.

## After you change code

Workers load your app's code when they start. After you change a task function, or upgrade BTU,
restart them:

```bash
bench restart
```

## Check the workers

Queue a test job on the `default` queue, then watch the worker's log for it:

```bash
bench --site YOUR_SITE execute btu.diagnostics.rq_workers.test_rq_workers1
```

Or click **Create Ping Task (10 s wait)** in [BTU Configuration](../using/configuration.md), then
**Run via RQ Worker** on the new Task, and check its Task Log.

## When a job fails

Most failures show up in the [Task Log](../using/logs.md) as **Failed**, with the error. If the
worker itself failed the job (for example, it hit **Max Task Duration**), BTU adds the worker's
traceback to the log's **Standard Output**.

RQ also keeps its own list of failed jobs. **BTU Configuration → Redis Queue** can list, describe, and
delete them. Common causes:

- **Import error:** the function path is wrong, or the app isn't installed where the worker runs.
- **Time limit:** the job ran longer than **Max Task Duration**.
- **Pickling error:** something passed a Python object (such as a Document) instead of plain values.
  Pass names and IDs instead.

For anything lower-level, read the worker's own log.
