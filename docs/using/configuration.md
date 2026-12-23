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
| Send 'ping' to Scheduler | **Direct mode:** asks the scheduler to reply. **Webserver mode:** disabled, because nothing can answer; the top of the form says whether the scheduler is connected instead: green within two minutes of its last contact, orange if it has not contacted the site yet, red if it did and then went quiet. |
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
| Default Email Account | The Frappe Email Account BTU sends from. If empty, BTU sends no notification emails, and the form warns you at the top and beside this field. |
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

**By default, a Task can call any Python function on the server. This tab lets you limit Tasks to the
functions you list, and blocks everything else.** It is off until you add a list. See
[Restricting which functions Tasks can call](task-allow-list.md).

| Part of the tab | What it does |
|-----------------|--------------|
| Summary table | Is a list set in each place (**On/Off**: *On* or *Off*), where it is set (`site_config.json` or the table below), its current value, and a **Suggestions** column with a button for each. A few of BTU's own functions are always allowed (see [the allow-list page](task-allow-list.md#how-the-list-works)). |
| Warnings | Shown above the **Allowed Task Prefixes** table, and at the top of the form, with the other warnings: the list is off, Tasks that call risky functions, existing Tasks the list blocks (in red), a risky module on the list, a bad `site_config.json` value, table rows outside the `site_config.json` list. The Administrator warning is next to **Run Scheduled Tasks As** on the Misc tab. |
| Suggest from existing Tasks (Suggestions column, table row) | Lists each exact function your Tasks call, with which Tasks call it, and shows at the top, in red and always, which Tasks a list would block. **Add and save** adds the ticked functions as rows and saves (unless the form had other unsaved changes). It never suggests a module or package. |
| Suggest site_config.json List (Suggestions column, `site_config.json` row) | Offers the same suggestions and builds the `bench set-config` command that puts the list in `site_config.json`, where a System Manager cannot change it. |
| Allowed Task Prefixes | The list a System Manager can edit. Each row is an **Allowed Path** (a module, or one exact function), optional notes, and a **Module/Function** column that BTU fills in when you save. Empty means any function is allowed. When `site_config.json` also sets a list, a function must pass **both**: the table can add more restrictions, never remove one. |

Each warning also appears at the top of the form, with a link to what it is about.

Click the **(i)** next to a field, such as **Run Scheduled Tasks As** on the Misc tab, for more
detail and a link to this documentation.

## Failed RQ jobs

The **Redis Queue** menu at the top of the form has tools for jobs the workers couldn't finish:

- **List Failed RQ Jobs** shows every failed job, across all queues.
- **Describe Job** shows one job's details.
- **Delete Failed RQ Jobs** deletes failed jobs between two dates, optionally matching some text.

They need the System Manager role.
