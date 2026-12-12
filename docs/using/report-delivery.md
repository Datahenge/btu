# Report delivery

BTU can run a standard Frappe **Report** and deliver the result, on a schedule or on demand: by
email, as a file in the File Manager, or as a summary in Slack. You set it up as an ordinary BTU Task
that calls `btu.btu_core.auto_report.run_btu_report`.

The examples use Frappe's built-in **ToDo** report. It ships with Frappe Framework, needs no ERPNext,
and takes no filters, which keeps them short.

## Before you start

- BTU is installed, and workers are running.
- Report emails go out through `frappe.sendmail`, so they use the site's default outgoing
  **Email Account**, not BTU Configuration's **Default Email Account**.

## Arguments

`run_btu_report` takes three keyword arguments:

| Argument | Type | What it is |
|----------|------|------------|
| `report_key` | string | The name of the Frappe **Report**, for example `"ToDo"`. |
| `report_parameters` | dict | The report's filters. Use `{}` when it has none. |
| `delivery_targets` | list | One or more targets (below). |

Each target is a dictionary:

| Key | Values | What it is |
|-----|--------|------------|
| `target_type` | `Email`, `File`, or `Slack` | Where to send it. |
| `target_details` | string | **Email:** addresses, separated by commas. **File:** a File Manager folder, such as `Home/Reports` (blank means `Home`). **Slack:** the name of a **Slack Webhook URL** record. |
| `report_format` | `HTML`, `XLSX`, or `CSV` | **Email:** HTML goes in the body; XLSX and CSV arrive as an attachment, with a short message and a link to the report. **File:** the file's format. **Slack:** ignored. |

- **File** saves a private file named after the report and the time, for example
  `ToDo-20261212-093000.csv`. BTU checks that the folder exists before running the report.
- **Slack** posts one line (the report's name, its row count, and the time) with a button that
  links to the report. Set up the webhook first, as a **Slack Webhook URL** record in the Desk. If
  Slack rejects the message, the run fails, so the Task Log shows it.

## Schedule a report

1. Create a **BTU Task**.
2. Set **Path to Function or BTU-aware Class** to `btu.btu_core.auto_report.run_btu_report`.
3. Set **Function Arguments** to:

    ```json
    {
      "report_key": "ToDo",
      "report_parameters": {},
      "delivery_targets": [
        {
          "target_type": "Email",
          "target_details": "reports@example.com",
          "report_format": "HTML"
        }
      ]
    }
    ```

4. Submit the Task.
5. Give it a [Schedule](schedules.md), for example weekday mornings.
6. After it runs, check **BTU Task Log**.

If the report has no rows, BTU sends nothing, and says so in the log.

## Test it from a terminal

Before you schedule it:

```bash
bench --site YOUR_SITE execute btu.btu_core.auto_report.run_btu_report --kwargs '{
  "report_key": "ToDo",
  "report_parameters": {},
  "delivery_targets": [
    {
      "target_type": "Email",
      "target_details": "reports@example.com",
      "report_format": "CSV"
    }
  ]
}'
```

## Several targets

One run can deliver the same report to several places, in different formats:

```json
{
  "report_key": "ToDo",
  "report_parameters": {},
  "delivery_targets": [
    {"target_type": "Email", "target_details": "team@example.com", "report_format": "HTML"},
    {"target_type": "File", "target_details": "Home/Reports", "report_format": "CSV"},
    {"target_type": "Slack", "target_details": "Ops channel", "report_format": "HTML"}
  ]
}
```

## Reports with filters

Put the filters in `report_parameters`, using the report's own filter field names. To find them,
open the report in the Desk and look at its filters. For example:

```json
{
  "report_key": "Some Report",
  "report_parameters": {"from_date": "2026-01-01", "to_date": "2026-01-31"},
  "delivery_targets": [ ... ]
}
```

A report sees the data its User can see. Scheduled runs run as **Run Scheduled Tasks As** in
[BTU Configuration](configuration.md).

The code is in `btu/btu_core/auto_report.py`.
