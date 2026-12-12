# Report delivery

BTU can run a standard Frappe **Report** and email the result, on a schedule or on demand. You set it
up as an ordinary BTU Task that calls `btu.btu_core.auto_report.run_btu_report`.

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
| `target_type` | `Email` | Where to send it. `File` and `Slack` aren't implemented yet: a report that uses either one fails. |
| `target_details` | string | Email addresses, separated by commas. |
| `report_format` | `HTML`, `XLSX`, or `CSV` | HTML goes in the email body. XLSX and CSV arrive as an attachment, with an HTML table in the body. |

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

One run can send the same report in different formats to different people:

```json
{
  "report_key": "ToDo",
  "report_parameters": {},
  "delivery_targets": [
    {"target_type": "Email", "target_details": "team@example.com", "report_format": "HTML"},
    {"target_type": "Email", "target_details": "accounting@example.com", "report_format": "CSV"}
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
