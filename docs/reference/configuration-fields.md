# BTU Configuration fields

For what each field does in the Desk, see [BTU Configuration](../using/configuration.md).

DocType: `BTU Configuration` (single). Key fields:

| Fieldname | Type | Description |
|-----------|------|-------------|
| `environment_name` | Data | **Environment Prefix**: added to email subjects |
| `force_debug_mode` | Select | **Debug Mode**: *Defer To Code*, *Always*, or *Never* (in 16.1, every option turns debug logging on) |
| `default_email_account` | Link | Email Account for notifications. Optional: without it BTU skips its emails and logs a warning |
| `email_body_is_html` | Check | HTML notification bodies |
| `queue_name` | Autocomplete | Default RQ queue for new Tasks |
| `max_task_duration` | Int | Default **Max Task Duration** for new Tasks (600) |
| `scheduled_task_user` | Link | **Run Scheduled Tasks As**: the User scheduled Tasks run as (default Administrator), never the scheduler daemon's API user |
| `allowed_task_prefixes` | Table | **Allowed Task Prefixes** (child DocType `BTU Allowed Task Prefix`): module prefixes Tasks may call. Empty means unrestricted. When `site_config.json` sets `btu_allowed_task_prefixes`, a function must pass both lists: the table can add more restrictions, never remove one |

Site config key: `btu_allowed_task_prefixes` (a list of module prefixes). See [Restricting which functions Tasks can call](../using/task-allow-list.md).

Full schema: `btu/btu_core/doctype/btu_configuration/btu_configuration.json`.
