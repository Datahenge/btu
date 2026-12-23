"""BTU Configuration DocType controller."""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.model.document import Document

from btu.btu_api.scheduler import SchedulerAPI
from btu.btu_core import task_policy
from btu.btu_core.btu_email import send_hello_email_to_current_user
from btu.btu_core.form_options import validate_rq_queue_name
from btu.btu_core.permissions import authorize_doc_method
from btu.diagnostics.task_runner import PING_WITH_WAIT_PATH

PING_TASK_WAIT_SECONDS = 10


class BTUConfiguration(Document):
	"""Site-wide BTU settings including email and scheduler configuration."""

	def onload(self) -> None:
		"""Give the form the scheduler's status and the warnings that apply to the current configuration."""
		from btu.btu_api.scheduler import scheduler_status

		self.set_onload("btu_scheduler_status", scheduler_status())
		self.set_onload("frappe_scheduler_inactive", _frappe_scheduler_inactive())
		status = task_policy.policy_status()
		status["warnings"] = [*status["warnings"], *_email_warnings(self)]
		status["warning_count"] = len(status["warnings"])
		self.set_onload("btu_task_policy", status)

	def validate(self) -> None:
		"""Check the queue name, tidy the allow-list table, and say what *this* save has just changed.

		A pop-up is for the change being saved: clearing the Default Email Account, or adding a risky
		prefix. Whatever is wrong with the configuration as a whole is a warning on the form instead, so
		an unrelated save is not interrupted by it.
		"""
		validate_rq_queue_name(self.queue_name)
		self._validate_allowed_task_prefixes()
		self._announce_what_this_save_changed()

	def _announce_what_this_save_changed(self) -> None:
		"""Pop up only about the data this save adds or clears, never about what was already there."""
		before = self.get_doc_before_save()
		if before is not None and before.get("default_email_account") and not self.default_email_account:
			frappe.msgprint(
				_("You cleared the Default Email Account, so BTU will not send its notification emails."),
				title=_("Email Not Configured"),
				indicator="orange",
			)

		previous = {
			task_policy.normalize_prefix(row.get("prefix"))
			for row in (before.get(task_policy.CONFIGURATION_TABLE_FIELD) if before is not None else None)
			or []
		}
		added = [
			row.prefix
			for row in self.get(task_policy.CONFIGURATION_TABLE_FIELD) or []
			if row.prefix not in previous
		]
		risky = [each for each in added if task_policy.is_risky_entry(each)]
		if risky:
			# Two whole sentences, not one assembled from translated words: that translates correctly.
			if len(risky) == 1:
				message = _(
					"'{0}' is now on the allow-list. Tasks may run operating-system, file and import "
					"functions such as os.system. Keep it only if you intend that."
				).format(risky[0])
			else:
				message = _(
					"{0} are now on the allow-list. Tasks may run operating-system, file and import "
					"functions such as os.system. Keep them only if you intend that."
				).format(", ".join(f"'{each}'" for each in risky))
			frappe.msgprint(
				message,
				title=_("Risky Prefix"),
				indicator="orange",
			)
		site_config = task_policy.site_config_policy()
		if site_config is not None:
			for prefix in task_policy.prefixes_outside(added, site_config.prefixes):
				frappe.msgprint(
					_(
						"'{0}' is not covered by {1} in site_config.json, so no Task function under it can run. "
						"This table can only add restrictions to that list, never lift one."
					).format(prefix, task_policy.SITE_CONFIG_KEY),
					title=_("Row Outside site_config.json"),
					indicator="orange",
				)

	def _validate_allowed_task_prefixes(self) -> None:
		"""Tidy the allow-list table, refuse rows that are not module paths, and warn about risky ones."""
		cleaned: list[dict] = []
		seen: set[str] = set()
		for row in self.get(task_policy.CONFIGURATION_TABLE_FIELD) or []:
			if not str(row.prefix or "").strip() and not str(row.notes or "").strip():
				continue  # an empty row someone added and left: nothing to keep, nothing to refuse
			prefix = task_policy.normalize_prefix(row.prefix)
			if prefix is None:
				frappe.throw(
					_("Row {0}: '{1}' is not a module path. Use dotted names such as myapp.tasks.").format(
						row.idx, row.prefix or _("(empty)")
					)
				)
			if prefix not in seen:
				seen.add(prefix)
				cleaned.append(
					{"prefix": prefix, "notes": row.notes, "kind": task_policy.classify_entry(prefix)}
				)
		self.set(task_policy.CONFIGURATION_TABLE_FIELD, cleaned)

	@frappe.whitelist(methods=["POST"])
	def button_send_hello_email(self) -> None:
		"""Send a short hello email to the current session user."""
		authorize_doc_method(self)
		send_hello_email_to_current_user()

	@frappe.whitelist(methods=["POST"])
	def button_send_ping(self) -> None:
		"""Send a ping to the BTU Scheduler daemon via Redis RPC (direct mode only)."""
		authorize_doc_method(self)
		from btu.btu_api.scheduler import scheduler_status

		status = scheduler_status()
		if status["poll_mode"]:
			# Nothing answers a ping in webserver mode; report the daemon's last poll instead.
			if status["last_poll_utc"]:
				message = _(
					"Webserver mode: the BTU Scheduler last polled {0} seconds ago ({1} UTC)."
				).format(status["seconds_since_poll"], status["last_poll_utc"])
			else:
				message = _("Webserver mode: no poll from the BTU Scheduler has been recorded.")
			frappe.msgprint(message, indicator="green" if status["polling"] else "red")
			return
		response = SchedulerAPI.send_ping()
		frappe.msgprint(f"Response from BTU Scheduler daemon:<br>{response}")

	@frappe.whitelist(methods=["POST"])
	def button_resubmit_all_task_schedules(self) -> None:
		"""Resubmit all enabled Task Schedules to the BTU Scheduler daemon."""
		authorize_doc_method(self)
		from btu.btu_core.doctype.btu_task_schedule.btu_task_schedule import resubmit_all_task_schedules

		resubmit_all_task_schedules()

	@frappe.whitelist(methods=["POST"])
	def button_create_ping_task(self) -> str:
		"""Create and submit a BTU Task that runs ``ping_with_wait`` with a 10-second wait."""
		authorize_doc_method(self)
		task = frappe.get_doc(
			{
				"doctype": "BTU Task",
				"desc_short": _("Ping with wait (10 seconds)"),
				"function_string": PING_WITH_WAIT_PATH,
				"arguments": json.dumps({"seconds_to_wait": PING_TASK_WAIT_SECONDS}),
				"task_type": "Persistent",
				"queue_name": self.queue_name or "default",
			}
		)
		task.insert()  # the BTU Task naming series sets the name
		task.submit()
		frappe.msgprint(
			_("Created BTU Task {0}.").format(frappe.utils.get_link_to_form("BTU Task", task.name))
		)
		return task.name

	@frappe.whitelist(methods=["POST"])
	def button_reload_timezone_cache(self) -> None:
		"""Rebuild the Redis IANA timezone cache from the OS zoneinfo database."""
		authorize_doc_method(self)
		from btu.btu_core.form_options import reload_timezone_cache

		message = reload_timezone_cache()
		frappe.msgprint(message)


def _email_warnings(document: Document) -> list[dict]:
	"""The warning for a missing Default Email Account, in the same shape as the allow-list warnings."""
	if document.default_email_account:
		return []
	text = "<b>No Default Email Account is set</b>, so BTU will not send its notification emails."
	return [
		{
			"code": "no_email_account",
			"severity": "orange",
			"field": "default_email_account_warning_html",
			"goto": "default_email_account",
			"short": f"{text} Choose one on the Email tab.",
			"html": f"{text} Choose one here.",
		}
	]


def _frappe_scheduler_inactive() -> bool:
	"""True when Frappe's own scheduler isn't running on this site.

	BTU's timeout check (check_in_progress_logs_for_timeout) runs from Frappe's scheduler. Without
	it, a crashed run stays In-Progress forever, and blocks every later run of its Task.
	"""
	from frappe.utils.scheduler import is_scheduler_inactive

	return bool(is_scheduler_inactive(verbose=False))
