# Your first task

This walkthrough runs a real BTU Task from start to finish in a few minutes. It uses the built-in
weather sample,
[`btu.samples.weather.get_current_weather`](https://github.com/Datahenge/btu/blob/version-16/btu/samples/weather.py),
which needs no arguments and no setup. By the end you'll see how BTU records *both* what a Task
prints and what it returns.

!!! info "What you need"
    The BTU app installed (see [Installation](installation.md)) and RQ workers running. You don't
    need the scheduler yet: this Task runs on demand.

## 1. Create the Task

In the Desk, create a new **BTU Task**:

| Field | Value |
|-------|-------|
| Short Description | `Get current weather` |
| Type | *Persistent* |
| Path to Function or BTU-aware Class | `btu.samples.weather.get_current_weather` |
| Queue Name | `short` |
| Function Arguments | *(leave blank: the sample defaults to Vancouver, WA)* |

<figure class="btu-screenshot" markdown="span">
![Creating the weather BTU Task](../assets/images/btu-task-get_current-weather.png)
<figcaption>The BTU Task pointing at the weather sample</figcaption>
</figure>

**Save**, then **Submit**. A Task must be submitted before it can run.

!!! tip "Pick your own city"
    Enter arguments as a JSON object, for example
    `{"latitude": 40.7128, "longitude": -74.0060, "label": "New York, NY"}`.

## 2. Run it

Click **Run via RQ Worker**. BTU queues the Task, exactly as a scheduled run would, and a worker
picks it up. (**Run on Web Server** runs it right away inside your browser's request instead. Either
works here.)

## 3. Read the Task Log

Open the new **BTU Task Log** from the **Connections** area at the top of the Task:

<figure class="btu-screenshot" markdown="span">
![The resulting BTU Task Log](../assets/images/btu-task-log.png)
<figcaption>The finished run: Standard Output and Result Message side by side</figcaption>
</figure>

Two fields hold the Task's output, and the sample fills both on purpose:

| Task Log field | Comes from | In the sample |
|----------------|-----------|---------------|
| **Standard Output** | Whatever the function prints with `print()` | `Current weather for Vancouver, WA: 76.4°F, clear sky, humidity 55%, wind 4.3 mph.` |
| **Result Message** | Whatever the function returns | `{'location': 'Vancouver, WA', 'temperature_f': 76.4, ...}` |

The log also shows the **Result** (Success or Failed), the **Execution Time**, and the **RQ Job ID**.
If the function had raised an error, you'd see the error here instead.

## What you learned

- A BTU Task is a Python function path plus its arguments.
- **Submit** before running. **Run via RQ Worker** queues it the same way a Schedule would.
- The Task Log records what the Task printed *and* what it returned, plus the result and timing.

**Next:** run it on a schedule, in [Your first schedule](first-schedule.md). Or write your own
function: see [Writing task functions](../writing-task-functions.md).
