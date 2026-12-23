# Restricting which functions Tasks can call

**By default, a BTU Task can call *any* Python function on your server.** The **allow-list** is an
optional setting that changes this: once it is on, Tasks can call **only** the modules you list, and
***everything else is blocked***.

!!! abstract "In one minute"
    - **It is off by default.** Until you set a list, nothing changes. Upgrading does not turn it on.
    - **It is an *allow*-list, not a block-list.** You list what is *permitted*. BTU does not keep a
      list of "dangerous" modules to reject, so new or unknown code is blocked until you add it.
    - **When it is on, BTU Tasks can call only** BTU's own sample and diagnostic functions (always
      allowed) and the entries you list. This is checked when a Task is **saved**, and again **every time it runs**.
    - **How safe it is depends on how exact your entries are.** An entry can name *one function*, or a
      *whole module* that may grow later. [Be as exact as you can](#how-exact-should-an-entry-be).
    - **There are two places to set the list**: `site_config.json` (**no one can change it from the
      Desk**) and a table on BTU Configuration (**any System Manager can edit it**). If you use both,
      a function must pass **both**.
    - **Why bother?** Anyone who can write a BTU Task chooses what code your workers run. The
      allow-list limits that to code you have chosen. (Which *user* Tasks run as is a separate
      setting: see [Run Scheduled Tasks as a dedicated user](#run-scheduled-tasks-as-a-dedicated-user).)

## How the list works

The list holds **entries**, which are dotted names. An entry matches that name and *everything below
it*, on whole names:

| Entry | Allows | Does *not* allow |
|-------|--------|------------------|
| `myapp.reports.get_temperature` | exactly that one function | `myapp.reports.get_humidity`, `myapp.reports.get_temperature_all` |
| `myapp.tasks` | `myapp.tasks.run`, `myapp.tasks.nightly.run` | `myapp.other.run`, `myapp.tasksx.run`, `myapp_evil.tasks.run` |
| `myapp` | everything in `myapp` | `myapp_evil.run` |

### How exact should an entry be?

**As exact as you can.** The list is only as safe as its most generous entry.

| Entry | What it allows | How safe |
|-------|----------------|----------|
| `myapp.reports.weather.get_new_york_temperature` | **Exactly one function.** | **Safest.** Today's code is all you allow. |
| `myapp.reports.weather` | **Every function in that module**, including ones added later. | **Less safe.** Every function in it may be fine today. Tomorrow, one may not be. |
| `myapp` | **Everything in the app**, now and in the future. | **Loosest.** |

Allowing a module trusts everyone who will ever edit it. Allowing one function trusts only that
function. The **Module/Function** column of the table tells you which you have entered.

**BTU only ever suggests exact functions.** The suggestion buttons never offer a module or a package.
If you want to allow a whole module, you add it yourself, in the table, knowing what that means.

A few of BTU's own functions are **always allowed**, because BTU's own Tasks use them: the smoke-test
Tasks (`btu.diagnostics.smoke`), the samples (`btu.samples`), the Auto Report runner
(`btu.btu_core.auto_report.run_btu_report`) and the Run Later poller
(`btu.btu_core.run_later.poll_for_ready_work`). The summary table lists them.

**The rest of `btu` is not allowed**. That includes BTU's maintenance helper
`btu.btu_core.housekeeping.cleanup_transient_tasks`: if you schedule it, list it like any other function.
`btu` is not a safe entry to add: some of its functions call
whatever function they are handed (`btu.btu_api.execute_job`), so allowing the whole package would allow
everything. BTU warns you if you list one. A trailing `.` or `.*` on an entry is ignored.

When a list is in force, BTU checks **twice**:

1. **The path**, before anything is imported. It is judged by where its function is really defined,
   found by reading the source, never by running it: if `myapp.tasks.nightly` is just imported from
   `myapp.tasks.impl`, it is judged as `myapp.tasks.impl.nightly`. (This is also the name the
   suggestions offer.) A path outside the list is refused before anything for it is imported, and the module BTU then
   imports is the one where the function is defined, not a module that merely re-exports it.
2. **What the function really is.** `myapp.tasks.os.system` starts with an allowed prefix, but it
   resolves to `os.system`, which is really `posix.system`. BTU refuses it. This check uses the
   function's full name, so an entry for one exact function works, and for the same reason allowing
   `os` alone does not allow `os.getcwd` (it is `posix.getcwd`); you would list both.

BTU follows a re-export **only when reading the source is certain**: the name is bound exactly once, at
the top level of the module, and the module has no `import *`. If it is not certain (a decorator is applied
afterwards, an import sits in a `try`, the name is defined twice), BTU leaves the path as it was written,
imports exactly what the Task names (so the same function runs with the list on as with it off), and checks
the real function's name afterwards. The message then tells you the real name to list.

If a function is wrapped by a decorator that does not use `functools.wraps`, BTU sees the decorator's
inner function, not yours, and refuses it. Decorate with `functools.wraps`.

The checks run when a Task is **saved**, when it is run from the **web server**, and every time a
**worker** runs it. A Task saved *before* you turned the list on is still checked when it runs.

### What a blocked Task looks like

| Where | What happens |
|-------|--------------|
| Saving a Task | The save is refused, with a message naming the function and the allowed prefixes. |
| **Run via RQ Worker**, **Run on Web Server** | Refused immediately. Nothing is queued, imported or called. |
| A scheduled run | The run is logged as **Failed** in the Task Log, with the reason. Nothing is called. |
| The Task form | A red banner says the function is not allowed. |

### How to block everything except BTU

Set the list to one of BTU's own built-in entries, for example `["btu.diagnostics.smoke"]`. It is allowed
anyway, so it adds nothing, but it turns the list **on**, and everything else is blocked. (An *empty*
list means "off", so to block everything you need one entry.) Do not use `btu` for this: it would allow
every function in BTU's package.

### The Module/Function column

When you save the table, BTU works out what each entry names and shows it in the **Module/Function**
column, so you can see how exact each one is:

| It shows | Meaning |
|----------|---------|
| **Module** | A module or package: everything under it is allowed. |
| **Function**, **Class** | One exact function or class. |
| **Method** | A method of a class. |
| **Function or class** | A function or class, but BTU cannot say which without running the code (a compiled module, or a name brought in by `import *`). |
| **Not found** | Nothing installed matches. Check for a typo: an entry that matches nothing allows nothing. |

BTU works this out **without running any code**. It looks for the module on disk and reads its source;
it does not import it.

## Two places to set the list

| | `site_config.json` | BTU Configuration, Security tab |
|--|--------------------|----------------------------------|
| Key or field | `btu_allowed_task_prefixes` | **Allowed Task Prefixes** table |
| Who can change it | Whoever can edit files on the server | Any System Manager |
| Use it to | Set a limit that Desk users **cannot** change | Manage the list day to day |

**You can use both. A function must pass every list that is set.** The table can add **more
restrictions** on top of `site_config.json`, but it can **never remove** one that `site_config.json`
defines. A System Manager can therefore only make the limit stricter from the Desk, never looser. For
example:

| `site_config.json` | Table | A function under... | Runs? |
|--------------------|-------|---------------------|-------|
| `myapp`, `otherapp` | *(empty)* | `myapp.tasks` | Yes |
| `myapp`, `otherapp` | `myapp.tasks` | `myapp.tasks` | Yes |
| `myapp`, `otherapp` | `myapp.tasks` | `myapp.reports` | **No**: the table adds a restriction |
| `myapp`, `otherapp` | `myapp.tasks` | `otherapp.jobs` | **No**: the table adds a restriction |
| `myapp` | `os` | `os.system` | **No**: `site_config.json` does not allow `os`, and the table cannot |

A table row that `site_config.json` does not cover lets nothing through, so BTU warns you when you
save it. To set the `site_config.json` list:

```bash
bench --site your.site set-config btu_allowed_task_prefixes '["myapp.tasks", "otherapp"]' --parse
bench restart
```

**Restart after changing `site_config.json`.** The web server and the workers read it when they
start, so they keep using the old value until they are restarted. Changes to the table on BTU
Configuration take effect at once, with no restart.

If the value is set but unusable (a typo, a number, entries that are not module names), BTU does **not**
switch the list off. It allows only BTU's own built-in functions, and the Security tab shows what was wrong.

!!! note
    A System Manager can edit the table, so on its own it protects against mistakes and against roles
    you delegate to. For a limit a System Manager cannot lift, set it in `site_config.json`.

## Turning it on without breaking anything

1. Open **BTU Configuration**, **Security** tab.
2. In the summary table, in the **Suggestions** column of the table row, choose **Suggest from existing
   Tasks**. BTU lists **each exact function** your Tasks call, and which Tasks call it, for example
   **`os.getcwd`**, *"Used by 1 BTU Task: BTU-000000045"*. Functions that give Tasks operating-system
   access (such as `os` or `subprocess`) start **unticked**. Anything the table already covers is left
   out, so the list only offers what is new.
3. Read the line at the top of the dialog. It is always shown, and updates as you tick: **in red, which
   Tasks the list would block**, or in green that none would be. A Task the table already covers is never
   listed. It checks the text of each path only.
   **Compiled functions** such as `os.getcwd` (really `posix.getcwd`), and names BTU cannot follow, are
   marked *"its real name is only checked when it runs"*, and the line at the top counts them. BTU cannot
   see their real names without running them, so it cannot promise that nothing will be blocked. If the
   list refuses one, the message names the real function: add that.
4. Choose **Add and save**. BTU adds the ticked functions as rows, one exact function each, **and saves**.
   If the form had other unsaved changes, it adds the rows but does not save for you: review the
   changes, then **Save**.

The suggestion starts from what your Tasks use today, so turning the list on does not stop them. It is
a starting point, not a safety review: *every* function you allow can run code, so look at each one.
It proposes only exact functions; to allow a whole module, add it yourself in the table.

Other apps that create Tasks through BTU's API (for example one-shot Tasks) are held to the list too,
so their packages need to be on it.

### Getting the `site_config.json` command

**Add and save** fills the table, which a System Manager can edit. To make the limit one they cannot
change, use the **Suggest site_config.json List** button in the `site_config.json` row of the summary table instead:

1. Choose **Suggest site_config.json List**. It offers the same suggestions.
2. Tick the prefixes you want. The command below the list updates as you tick.
3. Choose **Copy command**, and run it on the server. It ends with `bench restart`, because the web
   server and workers read `site_config.json` only when they start.

If `site_config.json` already sets a list, the dialog says so: running the command *replaces* it.

## Warnings

BTU shows warnings at the **top of BTU Configuration**, with the other warnings, and again **beside
the field they are about**. The Administrator warning sits next to *Run Scheduled Tasks As*; the
others sit above the *Allowed Task Prefixes* table. ("The allow-list is off" appears only at the top,
because the summary table already shows it.) Each warning at the top has a **Go to it** link that
scrolls to the setting it is about; for risky Tasks that is the **Allowed Task Prefixes** area, where
the warning names each Task. Warnings are worked out from the current configuration and change when it
does.

| Warning | When | What to do |
|---------|------|------------|
| **The allow-list is off.** Any BTU Task can call *any* Python function on this server. | No list is set. | Turn it on. |
| **Scheduled Tasks run as Administrator** | *Run Scheduled Tasks As* is Administrator or blank. | [Use a dedicated user](#run-scheduled-tasks-as-a-dedicated-user). |
| **N Tasks call functions that can run commands or change files** | The list is off, and a Task calls `os`, `subprocess`, `shutil`, `builtins` or a similar module. Listed by name. | Review them. They are blocked once a list is on, unless you allow them. |
| *(red)* **N Tasks are blocked by the allow-list and cannot be saved or run** | A list is on, and an existing Task calls a function it does not allow. Listed by name, with the function. | Add each function to the table, or change the Task. |
| **`os` is on the allow-list** (or another risky module, or `btu`) | A listed entry gives Tasks operating-system, file or import access, or lets them name any function. | Keep it only if you intend that. |
| *(red)* **a problem with the `site_config.json` value** | The value is set but unusable. | Fix the value. BTU allows only its own built-in functions until you do. |
| **Table rows not covered by `site_config.json`** | A row sits outside the `site_config.json` list. | Remove the row. Nothing under it can run. |

A warning stays on the form until its cause is fixed. A **pop-up** appears only when *the save itself*
is what causes it, so an unrelated save is never interrupted:

- Adding `os` (or another risky module) to the table pops up once, naming it. Saving again with `os`
  already there does not.
- Adding a table row that `site_config.json` does not cover pops up about that row.
- Saving a Task whose function is new or changed to a risky one pops up. Saving other fields of that
  Task does not; its banner keeps reminding you.
- Clearing the **Default Email Account** pops up. Saving with it already empty does not.

Nothing is blocked unless a list is on.

## Run Scheduled Tasks as a dedicated user

Every scheduled Task runs **as the user you choose** in **BTU Configuration → Run Scheduled Tasks As**
(Misc tab). If it is blank, that user is **Administrator**, which can do everything.

A function can only do what that user is allowed to do, so give it a user with **only the roles your
Tasks need**:

1. Create a User, for example `btu-tasks@yourcompany.com`, and give it the roles your Task functions
   require. Do not give it System Manager unless a Task needs it.
2. Choose that User in **Run Scheduled Tasks As**, and save.
3. Run a Task by hand and check its Task Log. A permission error means the user needs one more role.

This is separate from the user the **BTU Scheduler** signs in as, which needs only the **BTU
Scheduler** role and never runs your functions. See
[Writing task functions](../writing-task-functions.md#who-the-function-runs-as).

## What this does not do

- It limits **which function** a Task calls. It does **not** limit what an allowed function does.
- It is **not** a sandbox. Code you allow runs with full access to the worker.
- Task arguments are readable by anyone with read access to the Task, and by the BTU Scheduler role.
  Do not put secrets in them.

## Questions

**Why an allow-list, and not a list of dangerous modules to block?**
A block-list can never be complete. Any installed package, Frappe included, contains functions that
delete data or run SQL, and a package added next year would not be on it. An allow-list fails
*closed*: what you did not list does not run. How *safe* that is depends on how exact your entries are.
A module entry also allows functions added to that module later, so
[list exact functions where you can](#how-exact-should-an-entry-be).

**Does turning it on stop my existing Tasks?**
Only if they call something you did not list. Open **Suggest from existing Tasks** first: it shows, in red, which Tasks a list would block.

**My Task was blocked after an upgrade. Why?**
Upgrading never turns the list on. Someone, or a `site_config.json` change, set one. Check the Security
tab: it says where the list comes from.

**How do I allow one more package?**
Add its prefix to the table (a System Manager), or to `site_config.json` (then `bench restart`) if the
limit is set there.
