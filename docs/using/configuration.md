# BTU Configuration

**BTU Configuration** holds BTU's site-wide settings, defaults for new Tasks, and tools for checking
the scheduler and the workers. Find it in the **Automated Tasks** workspace.

<figure class="btu-screenshot" markdown="span">
![BTU Configuration, Details tab](../assets/images/btu-configuration-1.png)
<figcaption>BTU Configuration: environment prefix, debug mode, scheduler tests, and maintenance actions</figcaption>
</figure>

## Details tab

| Field or button | What it does |
|-----------------|--------------|
| Environment Prefix | Added to the start of every BTU email subject, for example `(TEST)`. |
| Debug Mode | *Defer To Code*, *Always*, or *Never*: meant to control how much detail BTU writes to the server log. In 16.1 every option turns debug logging on. |
| Send 'ping' to Scheduler | **Direct mode:** asks the scheduler to reply. **Webserver mode:** disabled, because nothing can answer; the top of the form shows when the scheduler last polled instead, in green if it was within two minutes. |
| Create Ping Task (10 s wait) | Creates and submits a test Task that waits 10 seconds, then finishes. Run it, or give it a Schedule, to test workers and the scheduler end to end. |
| Resubmit all Task Schedules | Sends every enabled Schedule to the scheduler again. Use it if the scheduler seems out of step. |
| Reload Timezone Cache | Rebuilds BTU's list of time zones from the server's time zone data. Use it after the server's time zone data is updated. |

## Email tab

<figure class="btu-screenshot" markdown="span">
![BTU Configuration, Email tab](../assets/images/btu-configuration-2.png)
<figcaption>BTU Configuration: default email account and default recipients</figcaption>
</figure>

| Field or button | What it does |
|-----------------|--------------|
| Default Email Account | The Frappe Email Account BTU sends from. If empty, BTU sends no notification emails. |
| Send email Body as HTML | Sends the body as HTML instead of plain text. |
| Default Email Recipients | Copied into each new Task that has no recipients of its own. |
| Send Hello Email | Sends you a short test email. |

See [Email](email.md).

## Misc tab

<figure class="btu-screenshot" markdown="span">
![BTU Configuration, Misc tab](../assets/images/btu-configuration-3.png)
<figcaption>BTU Configuration: defaults for new Tasks</figcaption>
</figure>

| Field | What it does |
|-------|--------------|
| Queue Name | The queue new Tasks start with. |
| Max Task Duration (secs) | The **Max Task Duration** new Tasks start with (600 by default). |
| Repeat log in stdout | The **Repeat log in stdout** setting new Tasks start with. |
| Run Scheduled Tasks As | The User that scheduled runs run as (Administrator by default). Never the scheduler's own API User, which only needs the **BTU Scheduler** role. |
| Create 'In-Progress' Logs | Not used in 16.1: BTU always writes an In-Progress log when a run starts. |

These are *starting values*. Changing them doesn't change Tasks that already exist.

## Security tab

Restricts which Python functions Tasks may call. It is off until you add rows. See
[Restricting which functions Tasks can call](task-allow-list.md).

| Field or button | What it does |
|-----------------|--------------|
| Status panel | Says whether the list is off, set by this table, or locked by `site_config.json`, and warns when scheduled Tasks run as Administrator or when existing Tasks call risky functions. |
| Suggest from existing Tasks | Proposes prefixes from the packages your Tasks use now, and previews which Tasks a list would block. |
| Allowed Task Prefixes | The list. Empty means any function is allowed. When `site_config.json` sets `btu_allowed_task_prefixes`, a function must pass that list and this one: the table can add more restrictions, never remove one. |

## Failed RQ jobs

The **Redis Queue** menu at the top of the form has tools for jobs the workers couldn't finish:

- **List Failed RQ Jobs** shows every failed job, across all queues.
- **Describe Job** shows one job's details.
- **Delete Failed RQ Jobs** deletes failed jobs between two dates, optionally matching some text.

They need the System Manager role.
