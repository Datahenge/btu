# Email

BTU can email people when a Task starts, succeeds, fails, or times out. It sends through a standard
Frappe **Email Account**, so there's no separate mail server to configure.

## Set it up

1. Create (or pick) a Frappe **Email Account** with outgoing mail enabled.
2. In **BTU Configuration**, on the **Email** tab, set **Default Email Account** to it.
3. Optionally, set **Environment Prefix** (for example `TEST`). BTU adds it to the start of every
   subject, as `(TEST) ...`, so nobody mistakes a test system's email for production's.
4. Click **Send Hello Email** to send yourself a test message.

If **Default Email Account** is empty, BTU sends no notification emails. Saving BTU Configuration
warns you about this.

**Send email Body as HTML** sends the body as HTML instead of plain text.

## Choose who gets what

Recipients are rows in a table. Each row is one email address, with four checkboxes:

| Checkbox | Sends an email when |
|----------|---------------------|
| On Start | the run starts |
| On Success | the run finishes with Success |
| On Error | the run finishes with Failed |
| On Timeout | BTU marks the run Timeout |

The same table appears in three places:

- **BTU Configuration → Default Email Recipients:** copied into each new Task that has no
  recipients of its own.
- **BTU Task → Email tab:** recipients for every run of this Task.
- **BTU Task Schedule → Email and Overrides tab:** a new Schedule copies its Task's recipients.
  You can change them per Schedule.

For a scheduled run, BTU combines the Task's and the Schedule's rows. If an address appears in both,
a box ticked in either one counts.

To check your setup, open a Schedule and click **Simulate Log Email**. It writes a test log marked
Success, then deletes it, so recipients with **On Success** ticked get a sample email.

## If an email fails

A failure to *send* an email doesn't change the Task's result. A Task that worked still shows
Success, and BTU records the email error in its log.

## Report emails

[Report delivery](report-delivery.md) sends its emails differently: through the site's default
outgoing Email Account, not BTU's **Default Email Account**.
