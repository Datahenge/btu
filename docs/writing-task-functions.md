# Writing task functions

A Task can run any Python function that the workers can import. This page covers what BTU passes to
your function, and how it reads what comes back.

## Where the function lives

Put it in a Frappe app installed on the bench where your workers run. The Task's
**Path to Function or BTU-aware Class** is its dotted import path:

```
myapp.tasks.send_reminders
```

It must be a string path. BTU doesn't accept function objects.

After you change the function, restart the workers (`bench restart`), or they'll keep running the
old code.

!!! warning "The site may restrict which functions Tasks can call"
    If your site uses the [allow-list](using/task-allow-list.md), a Task can call **only** BTU's own
    sample and diagnostic functions and the entries on the list. A function outside them is refused when
    the Task is saved, and again each time it runs. If you add a new app, ask whoever runs the site to
    add its functions. Decorate with `functools.wraps`, or BTU will see the decorator's wrapper instead
    of your function.

## Arguments

BTU passes the Task's **Function Arguments** as keyword arguments. With
`{"days": 7, "dry_run": true}` on the Task, BTU calls:

```python
send_reminders(days=7, dry_run=True)
```

A Schedule's **Function Arguments** override the Task's, key by key. There's no base class to inherit
from, and no special signature.

## What the Task Log records

- **Standard Output:** everything the function prints with `print()`. Use it for progress notes
  people should see. (Python's `logging` writes to standard error, which goes to the worker's log,
  not the Task Log.)
- **Result Message:** what the function returns.
- **Result:** Success if it returns normally, Failed if it raises.

## Expected failures

Raise an exception for an *unexpected* failure: the Task Log gets the error.

For an *expected* failure with a reason someone can act on, return a `btu.Result` instead:

```python
from btu import Result

def send_reminders(days: int, dry_run: bool = False):
	customers = find_overdue(days)
	if not customers:
		return Result(False, "No overdue customers found. Is the import running?")
	...
	return Result(True, f"Sent {len(customers)} reminders.")
```

`Result(False, ...)` marks the log **Failed** and puts your message in **Result Message**, without a
traceback.

## Who the function runs as

A scheduled run runs as the User in **BTU Configuration → Run Scheduled Tasks As** (Administrator by
default). A run you start by hand runs as you. Permission checks inside your function follow that
User.

## BTU-aware classes

Instead of a function, the path can point to a class that inherits from
`btu.btu_core.doctype.btu_task.btu_task.BTU_AWARE_FUNCTION`. BTU creates it with the Task's ID and
calls its `run()` method with the arguments. The class knows which Task is running it (as
`self.btu_task_id`), so it can split work into parts that each write their own Task Log. See
`btu/samples/aware.py` for an example.

## Samples

| Path | What it shows |
|------|---------------|
| `btu.samples.weather.get_current_weather` | Prints *and* returns a value. Used in [Your first task](get-started/first-task.md). |
| `btu.samples.simple.ordinary_function` | A plain function that counts to `number_to_count`. |
| `btu.samples.errors.wait_then_throw_error` | A task that fails, for testing failure emails. |
| `btu.samples.aware.btu_aware_example1` | A BTU-aware class that splits its work into components. |
| `btu.diagnostics.smoke.ping_with_wait` | Waits a few seconds, then returns. Good for testing workers. |
