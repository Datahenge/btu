# Run Later

**Run Later** runs something once, at a future time, and lets you see it waiting.

RQ can delay a job too, but a delayed RQ job is invisible in the Desk, and it doesn't write a Task
Log or send BTU's emails. Run Later trades a few minutes of precision (it runs at the next poll after
its time arrives) for being able to see, and change, what's waiting.

## Set up the poller first

Nothing runs later until a poller checks for ready work. The poller is an ordinary BTU Task, on a
short Schedule:

1. Create a **BTU Task**:

    | Field | Value |
    |-------|-------|
    | Short Description | `Run Later poller` |
    | Path to Function or BTU-aware Class | `btu.btu_core.run_later.poll_for_ready_work` |
    | Queue Name | `short` |

2. Submit it.
3. Give it a **BTU Task Schedule** that runs every 1 to 5 minutes, for example `*/2 * * * *`, and
   tick **Enabled**.

Because the poller is a BTU Task, it gets Task Logs and email alerts like any other. On each run it:

- takes a database lock, so two polls never overlap;
- queues every Redis entry and **BTU Run Later** row whose time has arrived;
- marks rows that have been In-Progress for more than an hour as timed out, then retries them or
  gives up (see [Retries](#retries)).

## Two ways to run something later

| | BTU Run Later document | `enqueue_for_later()` |
|---|---|---|
| Stored in | The database | Redis |
| Visible in the Desk | Yes, as a document | No, until it runs |
| Survives Redis being cleared | Yes | No |

Use the document unless you need something very light.

### The BTU Run Later document

Create one in the Desk, or from code. The key fields:

| Field | What it does |
|-------|--------------|
| Content Type | A label for the kind of work, for your own filtering. |
| Hold Until | Don't run before this date and time. |
| BTU Task ID | Run this existing Task. |
| Create new task | Instead, create a *One-Shot* Task to run, using **New Task Name**, **New Task Function Path**, and **BTU Task Arguments**. If your site uses the [allow-list](task-allow-list.md), the function path must be on it, or the Task is refused. A refused Redis entry is kept for seven days, marked `refused`, and is not retried; a refused Run Later document is **Abandoned**, with the reason as a comment on it. |
| Redis Queue | The queue the work goes to. |
| Retry Until / Do not retry | See [Retries](#retries). |
| Execution Status | **Pending Future** (waiting), **In-Progress**, **Completed**, or **Abandoned**. |
| Last Attempt / Last Result | When it last ran, and how that went. |

The **Relations** tab can link the row to other documents, such as the Sales Order it's about.

From code, `create_doc_run_later()` creates the document for you:

```python
from datetime import timedelta
from btu import get_system_datetime_now
from btu.btu_core.run_later import create_doc_run_later

create_doc_run_later(
	comms_type="Order follow-up",
	hold_until_datetime=get_system_datetime_now() + timedelta(days=1),
	task_name="Follow up on order SO-0042",
	task_function_path="myapp.orders.send_follow_up",
	task_arguments={"sales_order": "SO-0042"},
	redis_queue_name="short",
)
```

### `enqueue_for_later()`

This stores the work in Redis instead, with no document:

```python
from datetime import timedelta
from btu import get_system_datetime_now
from btu.btu_core.run_later import enqueue_for_later

enqueue_for_later(
	short_name="sync_contacts",
	not_before_time=get_system_datetime_now() + timedelta(hours=2),
	target_queue="default",
	path_to_function="myapp.tasks.sync_contacts",
	arguments={"full": True},
	unique_identifier="sync-contacts-2026-07-03",
)
```

If an entry with the same `unique_identifier` is already waiting, the call does nothing. That makes
it safe to call twice.

When the time comes, the poller creates and runs a *One-Shot* Task, so the run still gets a Task Log.

## Retries

If the work fails (it raises an error, or BTU can't start it), the row's **Last Result** is
**Error**, and BTU tries again at a later poll:

- **Do not retry** ticked: no retries. The row is **Abandoned**.
- **Retry Until** set: retries until then, then **Abandoned**.
- Neither: retries for 24 hours after **Hold Until**, then **Abandoned**.

Each attempt writes its own Task Log, with the details of what went wrong.
