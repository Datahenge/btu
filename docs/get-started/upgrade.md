# Upgrade

## BTU 15.2.3 (security)

No schema changes. Run after upgrading the Frappe app:

```bash
bench --site YOUR_SITE migrate
bench restart
```

`migrate` also clears the cache, so the Task form loads its updated button code.

### What changed

These actions now reload the document from the database and require **write** permission: **Run on Web Server**, **Run via RQ Worker**, **Unlock (revert to Draft)**, and a Task Schedule's **Test Email**. A user with only read access, such as the **BTU Scheduler** role, can no longer use them. **Run on Web Server** also now refuses a Task marked **Run only from Workers**.

`get_new_task_defaults` needs read permission on BTU Configuration, and `get_rq_queue_names` needs read permission on BTU Task.

The BTU Scheduler does not call any of these, so it needs no update.

### Your own code

`BTUTask.run_task_on_webserver()` is no longer callable over HTTP. Python code is not affected. If a client script or integration calls it as a method on a BTU Task document, call `btn_run_on_webserver` instead.

## BTU 15.2.2

No schema changes. Upgrade the app and run `bench restart`.

Once the timeout check works again, it may mark old In-Progress logs as Timeout on its first run. That's expected: those runs had ended long ago, and their Tasks will run again on schedule.

## BTU 15.2.1 (security)

1. Run `bench --site YOUR_SITE migrate`.
2. Give the scheduler daemon's API user the **BTU Scheduler** role, unless it already has System Manager. Without it, the daemon can no longer fetch or enqueue Tasks.
3. Restart the scheduler daemon.

See the [changelog](changelog.md) for the full list of changes.

## BTU 15.2.0

Run after upgrading the Frappe app:

```bash
bench --site YOUR_SITE migrate
bench restart
```

### Email configuration change

BTU Configuration no longer stores SMTP settings. Notifications use a standard Frappe **Email Account** (Mandrill remains supported). Migration patches move existing SMTP data on `bench migrate`.

After migrate:

1. Open **BTU Configuration** → confirm **Default Email Account**.
2. Send a test notification if needed.

### BTU Queue DocType removed

Queue names now come from bench worker configuration (`common_site_config.json`), not a BTU Queue DocType. Migration removes old BTU Queue records.

### Scheduler offline saves

BTU Task Schedule documents save even when the scheduler daemon is unreachable; a warning is shown instead of blocking the save.

## Scheduler upgrades

Upgrade the scheduler package separately:

```bash
cd btu_scheduler_py
git pull
pip install -e .
# restart btu-py run-daemon
```

When Redis RPC or protocol changes land in both repos, upgrade **app and scheduler together**. See [Version policy](version-policy.md).

## Redis RPC migration (15.1.x)

If upgrading from a Unix-socket scheduler:

1. Upgrade BTU app to 15.1+.
2. Upgrade scheduler to a Redis-RPC-capable `btu_scheduler_py` build.
3. Remove Unix-socket-only configuration; control plane is Redis-only.

See [Redis RPC protocol](../reference/redis-rpc.md).
