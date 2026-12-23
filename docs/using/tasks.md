# Tasks

A **BTU Task** says *what* to run: the path to a Python function, and the arguments to pass it.
One Task can have many Schedules, and every run of it writes a [Task Log](logs.md).

A Task is a submittable document. **Submit** it before it can run. To edit a submitted Task, click
**Unlock (revert to Draft)**, make your changes, and submit it again.

<figure class="btu-screenshot" markdown="span">
![BTU Task, Details tab](../assets/images/btu-task-get_current-weather.png)
<figcaption>A BTU Task for the weather sample: function path, arguments, and run buttons</figcaption>
</figure>

## Fields

| Field | What it does |
|-------|--------------|
| Short Description | The Task's name, as people see it in lists and emails. |
| Type | *Persistent* (the default) for a reusable Task. BTU sets *One-Shot* and *Subtask* itself, for Tasks it creates to run once. |
| Task Description | Optional notes. |
| Group | Optional label, for grouping Tasks in lists. |
| Path to Function or BTU-aware Class | The dotted import path, for example `btu.samples.weather.get_current_weather`. BTU checks it on save. If your site uses the [allow-list](task-allow-list.md), the path must be under an allowed prefix. See [Writing task functions](../writing-task-functions.md). |
| Queue Name | The RQ queue the run goes to: `short`, `default`, `long`, or a custom queue. It must be a queue your workers listen to. |
| Function Arguments | Keyword arguments for the function, as a JSON object, for example `{"days": 7}`. |
| Max Task Duration (secs) | How long a run may take. The worker stops the job after this many seconds, and BTU marks a log still In-Progress after this long as **Timeout**. New Tasks start with the value from [BTU Configuration](configuration.md) (600 by default). |
| Last Runtime | When the Task last ran. |

The **Misc** tab has two more options:

| Field | What it does |
|-------|--------------|
| Repeat log in stdout | Also writes the Task's output to the worker's own log, not just the Task Log. |
| Run only from Workers | Meant to stop the Task from running on the web server. It isn't enforced yet (16.1). |

## Run a Task now

Open the Task and click one of these:

- **Run via RQ Worker** queues the Task for a worker, exactly as a scheduled run would. This is the
  normal way to run a Task by hand.
- **Run on Web Server** runs the function immediately, inside your browser's request, and writes a
  Task Log when it finishes. Keep this for quick tests: a long Task ties up the web request.

Either way, the Task runs as *you*. (Scheduled runs use the User in **Run Scheduled Tasks As**.)

!!! note "One run at a time"
    If the Task already has a log that's **In-Progress**, BTU skips the new run. This stops a slow
    Task from piling up behind itself. While that's happening, the Task form shows a banner naming
    the In-Progress log, and **Run via RQ Worker** says **Not queued** instead of queuing it.

    If a run crashed and left its log In-Progress, BTU marks it **Timeout** after
    **Max Task Duration**, and new runs go ahead again. That check runs from Frappe's own
    scheduler, so it needs Frappe's scheduler enabled on the site. BTU Configuration warns you
    when it isn't.

To run a Task from a terminal, in your bench directory:

```bash
bench --site YOUR_SITE execute btu.btu_core.task_runner.run_task_by_id \
  --kwargs "{'task_id': 'BTU-000000001', 'site_name': 'YOUR_SITE'}"
```

Replace `BTU-000000001` with your Task's name. This runs the Task in your terminal's process, not on
a worker. Check **BTU Task Log** for the result.

## Run a function once, from code

You don't need a Task document to run something once. `create_and_run_one_shot` creates a
*One-Shot* Task, submits it, and queues it for a worker:

```python
from btu.btu_core.doctype.btu_task.btu_task import create_and_run_one_shot

create_and_run_one_shot(
	short_description="Manual cleanup",
	function_path="myapp.tasks.cleanup_temp_files",
	arguments={},
	queue_name="short",
)
```

To run it later instead of now, use [Run Later](run-later.md).

## Email

The **Email** tab lists who gets an email about this Task's runs. Each row has four checkboxes:
**On Start**, **On Success**, **On Error**, and **On Timeout**. See [Email](email.md).

## Samples

The app ships sample functions you can point a Task at. They're in
[`btu/samples/`](https://github.com/Datahenge/btu/tree/version-16/btu/samples). The weather sample is
the one [Your first task](../get-started/first-task.md) uses.
