# Restricting which functions Tasks can call

A BTU Task stores the path of a Python function, such as `myapp.tasks.nightly.run`. BTU imports that
module and calls the function. Whoever can write a Task therefore chooses what code your workers run,
and scheduled Tasks run as the **Run Scheduled Tasks As** user (Administrator by default). A Task
whose function is `os.system` is a shell.

For most sites that is fine: only trusted administrators can write Tasks. If yours is not one of them,
you can limit Tasks to the packages you list. This is called the **allow-list**.

**It is off by default.** Until you set a list, nothing changes: any importable function is allowed,
exactly as in earlier versions.

## How the list works

The list holds **module prefixes**. A prefix matches the module itself and everything below it, on
whole names:

| Prefix | Allows | Does not allow |
|--------|--------|----------------|
| `myapp.tasks` | `myapp.tasks.run`, `myapp.tasks.nightly.run` | `myapp.other.run`, `myapp.tasksx.run`, `myapp_evil.tasks.run` |
| `myapp` | everything in `myapp` | `myapp_evil.run` |

BTU's own package, `btu`, is always allowed. A trailing `.` or `.*` is ignored.

When a list is in force, BTU checks **twice**:

1. **The text of the path**, before anything is imported. A path outside the list is refused, and its
   module is never loaded.
2. **Where the function is really defined.** A path such as `myapp.tasks.os.system` starts with an
   allowed prefix, but it resolves to `os.system`, which is defined in `posix`. BTU refuses it. For the
   same reason, allowing `os` alone does not allow `os.getcwd` (it is defined in `posix`); you would
   list both.

The checks run when a Task is **saved**, when it is run from the **web server**, and every time a
**worker** runs it. A Task saved before you turned the list on is still checked when it runs. If the
check fails in a worker, the run is logged as Failed with the reason; nothing is called.

## Two places to set the list

| | `site_config.json` | BTU Configuration, Security tab |
|--|--------------------|----------------------------------|
| Key or field | `btu_allowed_task_prefixes` | **Allowed Task Prefixes** table |
| Who can change it | Whoever can edit files on the server | Any System Manager |
| Use it to | Set a limit that Desk users cannot change | Manage the list day to day |

**You can use both. A function must pass every list that is set.** The table can add more
restrictions on top of `site_config.json`, but it can never remove one that `site_config.json`
defines. A System Manager can only make the limit stricter from the Desk, never looser. For example:

| `site_config.json` | Table | A function under... | Runs? |
|--------------------|-------|---------------------|-------|
| `myapp`, `otherapp` | (empty) | `myapp.tasks` | Yes |
| `myapp`, `otherapp` | `myapp.tasks` | `myapp.tasks` | Yes |
| `myapp`, `otherapp` | `myapp.tasks` | `myapp.reports` | No: the table adds a restriction |
| `myapp`, `otherapp` | `myapp.tasks` | `otherapp.jobs` | No: the table adds a restriction |
| `myapp` | `os` | `os.system` | No: `site_config.json` does not allow `os`, and the table cannot |

A table row that `site_config.json` does not cover lets nothing through, so BTU warns you when you
save it. To set the `site_config.json` list:

```bash
bench --site your.site set-config btu_allowed_task_prefixes '["myapp.tasks", "otherapp"]' --parse
bench restart
```

**Restart after changing `site_config.json`.** The web server and the workers read it when they
start, so they keep using the old value until they are restarted. Changes to the table on BTU
Configuration take effect at once, with no restart.

If the value is set but unusable (a typo, a number, entries that are not module names), BTU does not
switch the list off. It allows only `btu`, and the Security tab shows what was wrong.

!!! note
    A System Manager can edit the table, so on its own it protects against mistakes and against roles
    you delegate to. For a limit a System Manager cannot lift, set it in `site_config.json`.

## Turning it on without breaking anything

1. Open **BTU Configuration**, **Security** tab.
2. Choose **Suggest from existing Tasks**. BTU groups your Tasks by package (`myapp.tasks`,
   `otherapp.jobs`, ...) and counts them. Entries that can run commands or change files start
   unchecked.
3. Choose **Preview** to see which Tasks the list would block. It checks the text of each path only.
4. Choose **Add to table**, review the rows, and **Save**.

The suggestion starts from what your Tasks use today, so turning the list on does not stop them.

### Getting the `site_config.json` command

**Add to table** fills the table, which a System Manager can edit. To make the limit one they cannot
change, use the **Suggest site_config.json List** button at the top of BTU Configuration instead:

1. Choose **Suggest site_config.json List**. It offers the same suggestions, with risky entries
   unchecked.
2. Tick the prefixes you want. The command below the list updates as you tick.
3. Choose **Copy command**, and run it on the server. It ends with `bench restart`, because the web
   server and workers read `site_config.json` only when they start.

If `site_config.json` already sets a list, the dialog says so: running the command replaces it.

Other apps that create Tasks through BTU's API (for example one-shot Tasks) are held to the list too,
so their packages need to be on it.

## Warnings while the list is off

With no list, BTU still tells you when something looks risky:

- Saving a Task that calls a function from `os`, `subprocess`, `shutil`, `builtins`, `sys`,
  `importlib` and similar modules shows an orange warning. The Task form shows a banner. Nothing is
  blocked.
- The Security tab lists existing Tasks like that.
- If scheduled Tasks run as **Administrator**, the Security tab suggests a dedicated, low-privilege
  user. Choose it in **Run Scheduled Tasks As** (Misc tab).

## What this does not do

- It limits **which function** a Task calls. It does not limit what an allowed function does.
- A System Manager can still change an allowed package's own code, if they can change the server.
- Task arguments are readable by anyone with read access to the Task, and by the BTU Scheduler role.
  Do not put secrets in them.
