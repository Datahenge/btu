# ADR-0006: An optional allow-list for the functions Tasks can call

**Status:** Proposed
**Date:** 2026-12-23

> **Drafted by Claude from decisions Brian gave in conversation (2026-12-23). Not yet confirmed by
> Brian as written.** Marked Proposed until he confirms; then change it to Accepted.

## Context

A BTU Task stores a dotted function path that the workers import and call. Anyone who can write a
Task therefore chooses what code runs, with the workers' privileges. A site that wants to limit this
had no way to.

## Decision

Add an **allow-list**, **off by default** (an empty list means off, so upgrading changes nothing).

- It is an allow-list, not a reject-list: once on, only BTU's few built-in functions and the listed
  entries can run.
- It is set in `btu_allowed_task_prefixes` in `site_config.json` (which no Desk user can change) and/or
  in an **Allowed Task Prefixes** table on BTU Configuration.
- With both set, a function must pass both. The table can add more restrictions, never remove one that
  `site_config.json` defines.
- Entries are whole dotted segments. The Security tab's suggestions offer **exact functions** only,
  never a module or package; anyone who wants a module adds it by hand.
- It is checked on save, on a web-server run, and in the worker on every run, so Tasks saved before
  the list existed are covered.
- BTU's built-ins are narrow on purpose: not all of `btu`, because `btu.btu_api.execute_job` calls any
  function it is given.
- A refusal never imports the code it refused. Re-exports are followed by reading source, and a path is
  rewritten only when that reading is certain.

## Consequences

- Nothing changes until a site sets a list; sites that do must list every function their Tasks call.
- Tasks saved before the list was turned on are refused at run time if not covered, and the Security tab
  names them.
- For compiled functions (`os.getcwd` is `posix.getcwd`), source cannot give the real name, so the
  second check, on the real function, can refuse an entry that looked right. The dialog says so.
- Version 15 does not get the allow-list.
- Guide: [Task allow-list](../../docs/using/task-allow-list.md). Code: `btu/btu_core/task_policy.py`.
