# Logs

Every run of a Task writes a **BTU Task Log**: when it started, how long it took, whether it worked,
what it returned, and everything it printed. You can read it in the Desk, without access to the
server.

<figure class="btu-screenshot" markdown="span">
![BTU Task Log detail](../assets/images/btu-task-log.png)
<figcaption>A completed Task Log: Result, Standard Output, Result Message, and RQ Job ID</figcaption>
</figure>

## Fields

| Field | What it holds |
|-------|---------------|
| Task | The BTU Task that ran. |
| Task Description | The Task's Short Description, copied when it ran. |
| Task Schedule | The Schedule that started the run. Blank for runs started by hand. |
| Component | The component number, when a BTU-aware class splits its work into parts. |
| Start Time | When the run started. |
| Execution Time (seconds) | How long the function took. |
| Result | **In-Progress**, **Success**, **Failed**, or **Timeout**. |
| Result Message | What the function returned, or the error if it raised one. |
| Standard Output | Everything the function printed with `print()`. |
| RQ Job ID | The worker job's ID. Blank when the Task ran outside a worker (Run on Web Server, or `bench execute`). |

## What each Result means

- **In-Progress:** the run has started and hasn't finished. BTU writes this first, before calling
  the function, so a run that crashes still leaves a trace. (You can turn this off with
  **Create 'In-Progress' Logs** in [BTU Configuration](configuration.md).)
- **Success:** the function returned normally.
- **Failed:** the function raised an error, or returned `btu.Result(False, ...)`. If the worker
  itself failed the job (for example, it hit the time limit), BTU adds the worker's traceback to
  **Standard Output**, under "RQ Worker Traceback".
- **Timeout:** the log stayed In-Progress longer than the Task's **Max Task Duration**. BTU checks
  every 5 minutes. See [Troubleshooting](../scheduler/troubleshooting.md#tasks-stuck-in-progress).

Only standard output is captured. Output written to standard error, which includes Python's
`logging` by default, goes to the worker's log instead.

## Reports

BTU includes three reports built from the logs. The **Automated Tasks** workspace links to the first two:

- **BTU Task Log Summary** and **BTU Scheduled Task Summary:** for each Schedule, when it last ran,
  how long it took, the result, and the hours since.
- **BTU Task Statistics:** the minimum, maximum, and average run time of each Task.

The two summary reports work on MariaDB and PostgreSQL.

## Cleaning up old logs

Logs add up. On the **BTU Task Log** list, **Delete Log Records by Dates** deletes every log started
between two dates. It needs delete permission on BTU Task Log.
