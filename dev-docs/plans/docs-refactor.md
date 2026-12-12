# Plan: Refactor the BTU user documentation

Status: **DRAFT. Claude's proposal (2026-12-12), not yet approved by Brian.**
Branch: `docs-refactor` (from `version-16` at `8c91c49`, Release 16.1.0).
Scope: `docs/`, `mkdocs.yml`, `.github/workflows/docs.yml`, plus stale doc links in `README.md` and `AGENTS.md`.
Out of scope: the scheduler repo's own `docs/` (btu_scheduler_py), and any code change.

## Why

Brian has never been happy with the tone or the organization of https://btu.datahenge.com/.
Claude's review (2026-12-12) found:

1. **Tone.** The Home page reads like a SaaS landing page, with invented use cases. Much of the
   rest is telegraphic tables and labels instead of sentences, and rarely explains *why*.
   There are 140 em dashes. Brian's own 2021 "why" (`btu_scheduler_daemon/docs/why_the_btu.md`)
   is missing.
2. **Accuracy.** Most pages predate webserver mode (16.1.0) and describe direct mode only:
   Redis RPC, SQL credentials, the ping button. A Docker user following them goes wrong.
   Daylight Saving Time behavior is not explained for users.
3. **Organization.** 64 pages, many under 100 words. One topic is spread across Concepts,
   Desk guides, and Recipes (Run Later has five pages). Sections hold things that don't belong
   in them. The first decision a user faces (Docker or server) is buried.

## Constraints

- **Pushing to `version-16` publishes the site** (`.github/workflows/docs.yml`). All work stays on
  `docs-refactor`. Nothing is pushed or merged without Brian's approval.
- **Don't break inbound links.** Known inbound URLs (README, BTU Configuration's documentation
  link, the datahenge.com blog) must keep working. Moved pages get redirects.
- **Every factual claim is checked against the code** (`btu` on `version-16`, `btu_scheduler_py`),
  not copied from the old docs.
- `mkdocs build --strict` must pass after every phase.

## Proposed style guide *(Claude's proposal, not confirmed)*

- Plain second person ("you"), full sentences, active voice. Explain *why*, not just *what*.
- No em dashes. No marketing language. No invented examples: use real ones or none.
- One topic, one page. A page answers: what is it, how do I do it in the Desk, how do I do it in code.
- Name buttons and fields exactly as they appear in the Desk, in **bold**.
- Every page that differs by mode says so, using tabs: **Docker (webserver mode)** and **Server (direct mode)**.

### Voice: first person *(decided by Brian, 2026-12-12)*

- **Why BTU:** entirely first person. It's Brian's story.
- **Home:** one short first-person passage (who built BTU, since when, where it runs). The rest is second person.
- **Version policy:** first person is optional, for commitments ("I support `version-15` until…").
- **Every other page:** second person. Install, how-to, and reference pages are about the reader's task.
  This also stays true if other contributors join.
- **Never "we".** BTU has one author; "we" implies a team.

## Proposed structure *(Claude's proposal, not confirmed)*

64 pages become about 31.

| New section | New page | Built from (old pages) |
|---|---|---|
| Home | `index.md` | `index.md` (rewritten: what BTU is, who it's for, real examples, when not to use it) |
| Home | `get-started/why-btu.md` | `get-started/why-btu.md`, Brian's 2021 story |
| Get Started | `get-started/installation.md` (URL kept) | `installation.md`, `scheduler/install-scheduler.md` (overlap); starts with "choose a mode" |
| Get Started | `get-started/first-task.md` | `first-task.md` |
| Get Started | `get-started/first-schedule.md` (new) | `recipes/recurring-schedule-with-timezone.md` |
| Using BTU | `using/tasks.md` | `guides/desk/task.md`, `concepts/tasks.md`, `recipes/run-task-on-demand.md`, `recipes/one-shot-task.md` |
| Using BTU | `using/schedules.md` | `guides/desk/task-schedule.md`, `concepts/schedules.md`; new section on time zones and Daylight Saving Time |
| Using BTU | `using/logs.md` | `guides/desk/task-log.md`, `concepts/logs.md` |
| Using BTU | `using/run-later.md` | `guides/desk/run-later.md`, `concepts/run-later.md`, `recipes/set-up-run-later-poller.md`, `recipes/defer-with-redis.md`, `recipes/defer-with-document.md` |
| Using BTU | `using/email.md` | `integrations/email.md`, `recipes/email-on-failure.md` |
| Using BTU | `using/report-delivery.md` | `integrations/auto-report.md` |
| Using BTU | `using/configuration.md` | `guides/desk/configuration.md`, `get-started/configuration-overview.md` |
| Using BTU | `using/command-line.md` | `guides/command-line.md` |
| Writing Task Functions | `writing-task-functions.md` | `guides/writing-task-functions.md` |
| Running the Scheduler | `scheduler/index.md` (How it works) | `scheduler/index.md`, `concepts/mental-model.md`; covers both modes |
| Running the Scheduler | `scheduler/run-in-docker.md` | `scheduler/run-in-docker.md` |
| Running the Scheduler | `scheduler/run-on-server.md` | `scheduler/install-scheduler.md`, `scheduler/run-scheduler.md` |
| Running the Scheduler | `scheduler/configuration.md` | `scheduler/scheduler-config.md`, `scheduler/scheduler-env-vars.md` |
| Running the Scheduler | `scheduler/workers.md` | `scheduler/rq-workers.md`, `concepts/workers-and-rq.md` |
| Running the Scheduler | `scheduler/scheduler-buttons.md` | `scheduler/scheduler-buttons.md` |
| Running the Scheduler | `scheduler/troubleshooting.md` | `troubleshooting/faq.md`, `troubleshooting/common-errors.md`, `scheduler/failed-jobs.md`, `scheduler/timeouts-and-housekeeping.md` |
| Reference | `reference/configuration-fields.md` | same |
| Reference | `reference/schedule-cron-fields.md` | same |
| Reference | `reference/public-api.md` | same |
| Reference | `get-started/upgrade.md` (URL kept) | same |
| Reference | `get-started/version-policy.md` (URL kept) | same |
| Reference | `get-started/changelog.md` (URL kept) | same |
| Internals | `internals/technical-design.md` | same |
| Internals | `internals/redis-rpc.md` | `scheduler/redis-rpc.md` |
| Internals | `internals/redis-control-plane.md` | `scheduler/redis-control-plane.md` |
| Internals | `internals/timezone-cache.md` | same |
| Internals | `internals/legacy-rust-scheduler.md` | same (URL linked from README) |

Removed (link-list pages): `concepts/index.md`, `guides/desk/index.md`, `recipes/index.md`,
`internals/index.md`, `troubleshooting/index.md`.

Contributor-only pages, moved to `dev-docs/` if Brian agrees (open question 2):
`internals/contributing-docs.md`, `internals/screenshots.md`, `internals/gists.md`.

Pages keep their URLs where they're known to be linked: `get-started/installation`,
`get-started/why-btu`, `get-started/changelog`, `internals/legacy-rust-scheduler`.

## Phases

Each phase ends with `mkdocs build --strict`, an em-dash count, and a review by Brian
before the next phase starts.

### Phase 1: Fix what's wrong (no moves)

**Status:** done in commit `351a586` (local, not pushed), awaiting Brian's review.
Code issues found along the way (not fixed; code is out of scope):
- `auto_report.py`: `File` and `Slack` targets pass validation but deliver nothing.
- BTU Task's **Run only from Workers** checkbox isn't enforced anywhere.

Correct content in place, so this phase can be published on its own if Brian wants.

- `get-started/why-btu.md`: how the two pieces talk, for both modes.
- `scheduler/index.md`: responsibilities for both modes.
- `concepts/schedules.md`: how the scheduler learns about a saved schedule, for both modes.
- `get-started/installation.md`: present both modes; a Verify step that works in webserver mode.
- `troubleshooting/faq.md`, `troubleshooting/common-errors.md`: webserver-mode checks.
- `integrations/auto-report.md`, `integrations/email.md`: email setup after v16 removed BTU's SMTP settings; check each delivery target still exists.
- `concepts/tasks.md` vs `guides/desk/task.md`: what Max Task Duration actually does.
- `recipes/run-task-on-demand.md`, `recipes/one-shot-task.md`: name the real buttons.
- Sweep every other page for direct-mode-only claims.

### Phase 2: Restructure

**Status:** done in commits `72dca64` (link fixes) and `36ce049` (restructure), local, not pushed.
64 pages became 33 (31 planned, plus the three contributor pages still waiting on question 2,
minus one). Strict build passes; every old URL redirects.

Where Claude departed from the approved structure *(Claude's calls, for Brian to confirm)*:
- **Writing task functions** sits under Using BTU, not as its own top-level tab (a one-page tab
  looked empty).
- **Scheduler buttons** merged into Using BTU → BTU Configuration, which already described every
  button, instead of staying a separate page.
- Merged pages were written in the new tone right away, rather than moved now and rewritten in
  Phase 4. Phase 4 now covers only the pages that weren't merged.
- `get-started/first-schedule.md` is left for Phase 3.

- Add the `mkdocs-redirects` plugin (and to the workflow's `pip install`), with a redirect for every moved or removed page.
- Create the new pages by merging the old ones per the table. Light edits only: remove duplication, fix links.
- Replace `nav` in `mkdocs.yml`.
- Move contributor pages to `dev-docs/` (if approved).

### Phase 3: Rewrite the front door

**Status:** done in the Phase 3 commit (local, not pushed), awaiting Brian's review. Home and
Why BTU follow the first-person decision. Why BTU is built from Brian's 2021 `why_the_btu.md`
(btu_scheduler_daemon repo), shortened and brought up to date; it keeps his original 😬.

In the new tone, for Brian's review: Home, Why BTU, Installation, Your first Task,
Your first Schedule, and the new Daylight Saving Time section in Schedules.

### Phase 4: Tone pass on everything else

**Status:** done (local, not pushed). Zero em dashes left in `docs/`. Also, *(Claude's calls)*:
- The docs Changelog now includes the repository's `CHANGELOG.md` (pymdownx.snippets) instead of
  keeping a hand-edited second copy; the two had drifted apart.
- Redis control plane merged into Redis RPC protocol (it was a short summary of the same thing).
- 30 pages in total.

Every remaining page, to the style guide. Zero em dashes.

### Phase 5: Repository touch-ups

**Status:** done (local, not pushed). README rewritten in the docs' voice with current links and
a Contributing section; AGENTS.md describes both connectivity modes and the new docs layout; the
ADR 0005 link fixed. BTU Configuration's documentation link (`https://btu.datahenge.com/`) still
resolves.

- `README.md`: update links to moved pages.
- `AGENTS.md`: read order and the claim that scheduler-to-Frappe communication uses Redis RPC
  (true only in direct mode).
- Confirm BTU Configuration's documentation link still resolves.

## Open questions for Brian

1. ~~Should Home and Why BTU be in your first-person voice?~~ Decided 2026-12-12; see "Voice: first person".
2. Move the three contributor-only pages to `dev-docs/`?
3. ~~Publishing: one pull request per phase, or once at the end?~~ Brian left commits and PRs to
   Claude's discretion (2026-12-12). Claude's choice: one PR per phase into `version-16`, small
   commits within each. Merging publishes the site, so Brian merges.
4. ~~OK to add the `mkdocs-redirects` plugin?~~ Approved by Brian, 2026-12-12.
5. ~~Real examples: OK to describe the client without naming it?~~ Decided 2026-12-12: say
   "e-commerce food delivery" and never name the client.
6. ~~Is the proposed structure right?~~ Approved by Brian, 2026-12-12.

2. ~~Move contributor-only pages to `dev-docs/`?~~ Brian left it to Claude's judgment
   (2026-12-12). Claude's choice: move all three (`contributing-docs.md`, `screenshots.md`, and
   `gists.md` as `archived-scripts.md`) to `dev-docs/`, with redirects, and add a short
   "Want to help?" section to Why BTU pointing at GitHub.

## Improvement notes

Ideas for BTU fixes and PRs found during this work go in `dev-docs/improvement-notes.md`
(Brian's request, 2026-12-12). Keep adding to it in every phase.
