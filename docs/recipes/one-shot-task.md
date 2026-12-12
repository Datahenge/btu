# One-shot task

Run a function once without creating a permanent schedule.

## Desk

There's no one-shot button. Run an existing Task on demand instead: see [Run a task on demand](run-task-on-demand.md).

## Code

```python
from btu.btu_core.doctype.btu_task.btu_task import create_and_run_one_shot

create_and_run_one_shot(
	short_description="Manual cleanup",
	function_path="myapp.tasks.cleanup_temp_files",
	arguments={},
	queue_name="short",
)
```

This creates and submits a new BTU Task with **Type** *One-Shot*, then queues it for a worker right away.
