# Email on failure

Configure tasks to email recipients when execution fails.

## Prerequisites

- **BTU Configuration → Default Email Account** set (Frappe Email Account)
- Valid recipients on the task or schedule

## Steps

1. Open **BTU Task** (or schedule-linked task).
2. On the **Email** tab, add a row for each recipient, and tick **On Error**. (Each row also has **On Start**, **On Success**, and **On Timeout**.) A BTU Task Schedule has the same table, on its **Email and Overrides** tab.
3. Run a task that raises an exception intentionally.
4. Confirm email received with environment prefix from **BTU Configuration → Environment Prefix**.

See [Email integration](../integrations/email.md).
