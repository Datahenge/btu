# Upgrade

## BTU 16.3.1

No schema changes and nothing to do beyond updating the app and running `bench restart`. In webserver mode, the BTU Configuration banner now says whether the scheduler has never contacted the site (orange), has gone quiet (red), or is connected (green).

## BTU 16.3.0

**Run `migrate` after upgrading.** This release adds a table to BTU Configuration, so it changes the
schema:

```bash
bench --site YOUR_SITE migrate
bench restart
```

**Nothing changes until you choose.** The headline feature is off by default.

### New: an allow-list for the functions Tasks can call

A BTU Task can call any Python function on the server, so anyone who can write a Task chooses what
code your workers run. You can now limit Tasks to the modules you list, in `site_config.json` (which a
System Manager cannot change from the Desk), in a new table on **BTU Configuration → Security**, or
both. When it is on, everything not listed is blocked, when a Task is saved and every time it runs.

- It is **off by default**, and upgrading does not turn it on.
- **Suggest from existing Tasks** builds a starting list from what your Tasks use today, and
  previews what it would block.
- After changing `site_config.json`, run `bench restart`.

Read [Restricting which functions Tasks can call](../using/task-allow-list.md) first.

### Also in this release

- The **BTU Task**, **BTU Task Schedule** and **BTU Configuration** buttons accept POST only, and the
  BTU Configuration buttons check permissions.
- **List Failed RQ Jobs**, **Describe Job** and **Delete Failed RQ Jobs** escape job text before
  showing it.
- The scheduler's `enqueue_for_next_available_worker` skips a disabled Schedule or a Task that is not
  Submitted.
- HTML notification emails escape Task output.

The BTU Scheduler needs no update. See the [Changelog](changelog.md) for the full list.

## BTU 16.2.1 (security)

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

## BTU 16.2.0

No schema changes. Run after upgrading the Frappe app:

```bash
bench --site YOUR_SITE migrate
bench restart
```

Update the [BTU Scheduler](https://github.com/Datahenge/btu_scheduler_py) to its latest `version-16` too. It now checks at startup that it reached the right site, using an endpoint new in this release.

### Your own code

Check these if your Tasks or apps call BTU's date functions, or import `temporal_lib`:

- **`temporal-lib` is no longer installed with BTU.** An existing bench keeps the package until its Python environment is rebuilt. If your code imports `temporal_lib`, add it to your own app's dependencies, or switch to `btu.temporal`.
- **`btu.get_system_timezone()` returns a `ZoneInfo`,** not a pytz zone. Code that calls pytz methods such as `localize()` on it will fail.
- **Stricter date functions.** `make_datetime_naive()`, `iso_string_to_date()`, `date_to_iso_string()`, and `validate_datatype()` raise on input they used to accept. The [Changelog](changelog.md) lists each change.

### Run Later

A failed row with a blank **Retry Until** is now retried for 24 hours after **Hold Until**, then marked Abandoned. It used to retry forever. Set **Retry Until** on any row that needs longer.

## BTU 16.1.0

Run after upgrading the Frappe app:

```bash
bench --site YOUR_SITE migrate
bench restart
```

### Scheduler permissions

The scheduler endpoints now require the **BTU Scheduler** or **System Manager** role. Migration creates the BTU Scheduler role.

1. Give the scheduler daemon's API user the **BTU Scheduler** role.
2. Remove any broader roles that user no longer needs (such as System Manager).
3. Open **BTU Configuration** and check **Run Scheduled Tasks As**. Scheduled Tasks run as that User (default Administrator), never as the daemon's API user.

### Webserver mode (optional)

To run the scheduler without SQL or Redis access, set the site's mode and the matching daemon variable:

```bash
bench --site YOUR_SITE set-config btu_scheduler_connectivity_mode webserver
# daemon: BTU_SCHEDULER_CONNECTIVITY_MODE=webserver
```

See [Run the scheduler in Docker](../scheduler/run-in-docker.md).

## BTU 16.0.0

Frappe v16 and Python 3.14. Run `bench migrate`. If you sent email through Mandrill, configure a Frappe **Email Account** instead.

## BTU 15.2.0

Run after upgrading the Frappe app:

```bash
bench --site YOUR_SITE migrate
bench restart
```

### Email configuration change

BTU Configuration no longer stores SMTP settings. Notifications use a standard Frappe **Email Account**. Migration patches move existing SMTP data on `bench migrate`.

After migrate:

1. Open **BTU Configuration** → confirm **Default Email Account**.
2. Send a test notification if needed.

### BTU Queue DocType removed

Queue names now come from bench worker configuration (`common_site_config.json`), not a BTU Queue DocType. Migration removes old BTU Queue records.

### Scheduler offline saves

BTU Task Schedule documents save even when the scheduler daemon is unreachable; a warning is shown instead of blocking the save.

## Scheduler upgrades

The scheduler upgrades separately from the app.

**On a server:**

```bash
cd btu_scheduler_py
git pull
pip install -e ".[direct]"   # direct mode; for webserver mode: pip install -e .
sudo systemctl restart btu-scheduler
```

**In Docker:** replace `src/` with the newer commit, update `src/COMMIT`, and run
`docker compose up -d --build`. See [Run in Docker](../scheduler/run-in-docker.md).

When Redis RPC or protocol changes land in both repos, upgrade **app and scheduler together**. See [Version policy](version-policy.md).

## Redis RPC migration (15.1.x)

If upgrading from a Unix-socket scheduler:

1. Upgrade BTU app to 15.1+.
2. Upgrade scheduler to a Redis-RPC-capable `btu_scheduler_py` build.
3. Remove Unix-socket-only configuration; control plane is Redis-only.

See [Redis RPC protocol](../internals/redis-rpc.md).
