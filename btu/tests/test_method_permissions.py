"""Tests that BTU's whitelisted methods check permissions before they do anything.

Frappe's ``run_doc_method`` builds a document from JSON in the request body and checks only read
permission, so every whitelisted controller method must guard itself. See
``btu.btu_core.permissions.authorize_doc_method``.

These tests use mocks and need no site: run them with the rest of the app's tests, or directly with
the bench's Python.
"""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# See license.txt

import ast
import inspect
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

import frappe

from btu.btu_core import form_options, permissions, rq_admin, task_defaults
from btu.btu_core.doctype.btu_configuration import btu_configuration
from btu.btu_core.doctype.btu_configuration.btu_configuration import BTUConfiguration
from btu.btu_core.doctype.btu_task import btu_task
from btu.btu_core.doctype.btu_task.btu_task import BTUTask
from btu.btu_core.doctype.btu_task_schedule.btu_task_schedule import BTUTaskSchedule

BTU_PACKAGE = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = BTU_PACKAGE.parent

# A whitelisted function counts as guarded when its body calls any of these.
GUARD_CALLS = frozenset(
	{
		"authorize_doc_method",  # btu.btu_core.permissions
		"_require_scheduler_role",  # btu.btu_api.endpoints
		"has_permission",
		"check_permission",
		"only_for",
	}
)

# Whitelisted functions that call no guard, each reviewed and left that way on purpose. Adding to this
# list is a security decision: say why. An entry that is no longer needed fails the audit below.
#
# NOTE: these reasons are Claude's review, pending Brian's confirmation.
REVIEWED_UNGUARDED: dict[str, str] = {
	"btu/btu_api/endpoints.py::test_ping": "Returns the constant 'pong' to any logged-in user: a connectivity check.",
	"btu/btu_core/btu_email.py::Emailer.send": (
		"Emailer is a plain class, not a Document, so run_doc_method cannot reach it; and frappe.get_attr() "
		"imports everything before the last dot as a module, so /api/method cannot either."
	),
	"btu/btu_core/doctype/btu_task_data/btu_task_data.py::BTUTaskData.button_readme_clicked": (
		"Only shows a fixed help message."
	),
	"btu/btu_core/form_options.py::get_cron_timezones": (
		"Returns the public IANA time zone list: nothing about this site."
	),
}


def _plain(function):
	"""Return a whitelisted function without Frappe's argument-type wrapper.

	Frappe 15 wraps whitelisted functions that have type hints in a validator that reads
	``frappe.local.flags``, so calling one needs a site. The guards under test are in the function itself.
	"""
	return inspect.unwrap(function)


def _is_whitelist_decorator(decorator: ast.expr) -> bool:
	"""Return True for ``@frappe.whitelist`` and ``@frappe.whitelist(...)``."""
	target = decorator.func if isinstance(decorator, ast.Call) else decorator
	return (
		isinstance(target, ast.Attribute)
		and target.attr == "whitelist"
		and isinstance(target.value, ast.Name)
		and target.value.id == "frappe"
	)


def _calls_a_guard(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
	"""Return True if the function body calls one of GUARD_CALLS."""
	for node in ast.walk(function):
		if isinstance(node, ast.Call):
			callee = node.func
			name = callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", None)
			if name in GUARD_CALLS:
				return True
	return False


def _whitelisted_functions() -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
	"""Yield ``(key, node)`` for each whitelisted function in the BTU package, excluding tests.

	The key is ``<path from the repository root>::<Class.method or function>``.
	"""

	def walk(parent: ast.AST, relative: str, scope: list[str]):
		for node in ast.iter_child_nodes(parent):
			if isinstance(node, ast.ClassDef):
				yield from walk(node, relative, [*scope, node.name])
			elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
				if any(_is_whitelist_decorator(each) for each in node.decorator_list):
					yield f"{relative}::{'.'.join([*scope, node.name])}", node

	for path in sorted(BTU_PACKAGE.rglob("*.py")):
		relative = path.relative_to(REPOSITORY_ROOT).as_posix()
		if "/tests/" in relative:
			continue
		yield from walk(ast.parse(path.read_text(encoding="utf-8")), relative, [])

_CONFIGURATION_BUTTONS = (
	BTUConfiguration.button_send_hello_email,
	BTUConfiguration.button_send_ping,
	BTUConfiguration.button_resubmit_all_task_schedules,
	BTUConfiguration.button_create_ping_task,
	BTUConfiguration.button_reload_timezone_cache,
)


class TestWhitelistedMethodAudit(unittest.TestCase):
	"""A tripwire for the next gap. It sees that a guard is called, not that the guard is right."""

	def test_every_whitelisted_function_is_guarded_or_reviewed(self) -> None:
		"""A new whitelisted function must call a guard, or be added to REVIEWED_UNGUARDED."""
		unguarded = sorted(
			key
			for key, node in _whitelisted_functions()
			if not _calls_a_guard(node) and key not in REVIEWED_UNGUARDED
		)
		self.assertEqual(unguarded, [], "Whitelisted functions with no permission check.")

	def test_reviewed_list_has_no_stale_entries(self) -> None:
		"""An exemption for a function that is gone, or is now guarded, should be deleted."""
		needing_exemption = {key for key, node in _whitelisted_functions() if not _calls_a_guard(node)}
		self.assertEqual(sorted(set(REVIEWED_UNGUARDED) - needing_exemption), [])


class TestAuthorizeDocMethod(unittest.TestCase):
	"""authorize_doc_method(): reload from the database, then check the permission."""

	@staticmethod
	def _document(*, is_new: bool = False) -> mock.MagicMock:
		doc = mock.MagicMock()
		doc.is_new.return_value = is_new
		doc.doctype = "BTU Task"
		return doc

	def test_reloads_before_checking_permission(self) -> None:
		"""The permission check must see database values, not the request's."""
		doc = self._document()
		permissions.authorize_doc_method(doc)
		order = [call[0] for call in doc.method_calls if call[0] in ("reload", "check_permission")]
		self.assertEqual(order, ["reload", "check_permission"])
		doc.check_permission.assert_called_once_with("write")

	def test_permission_type_can_be_chosen(self) -> None:
		"""The caller can ask for a permission other than write."""
		doc = self._document()
		permissions.authorize_doc_method(doc, "submit")
		doc.check_permission.assert_called_once_with("submit")

	def test_unsaved_document_is_rejected_before_reload(self) -> None:
		"""A document with nothing in the database is refused, and never reloaded."""
		doc = self._document(is_new=True)
		with (
			mock.patch.object(permissions, "_", side_effect=lambda text: text),
			mock.patch.object(frappe, "throw", side_effect=frappe.ValidationError),
			self.assertRaises(frappe.ValidationError),
		):
			permissions.authorize_doc_method(doc)
		doc.reload.assert_not_called()
		doc.check_permission.assert_not_called()

	def test_missing_permission_propagates(self) -> None:
		"""Lacking the permission raises PermissionError."""
		doc = self._document()
		doc.check_permission.side_effect = frappe.PermissionError
		with self.assertRaises(frappe.PermissionError):
			permissions.authorize_doc_method(doc)


class TestGuardedMethods(unittest.TestCase):
	"""Each method that used to check nothing now refuses first, and does no work."""

	def test_run_on_webserver_button_refuses_without_permission(self) -> None:
		"""A caller without write permission must not run anything."""
		task = mock.MagicMock()
		with (
			mock.patch.object(btu_task, "authorize_doc_method", side_effect=frappe.PermissionError),
			self.assertRaises(frappe.PermissionError),
		):
			_plain(BTUTask.btn_run_on_webserver)(task)
		task.run_task_on_webserver.assert_not_called()

	def test_run_on_webserver_button_honors_run_only_as_worker(self) -> None:
		"""The server, not only the form, enforces 'Run only from Workers'."""
		task = mock.MagicMock()
		task.run_only_as_worker = 1
		with (
			mock.patch.object(btu_task, "authorize_doc_method"),
			mock.patch.object(btu_task, "_", side_effect=lambda text: text),
			mock.patch.object(frappe, "throw", side_effect=frappe.ValidationError),
			self.assertRaises(frappe.ValidationError),
		):
			_plain(BTUTask.btn_run_on_webserver)(task)
		task.run_task_on_webserver.assert_not_called()

	def test_run_on_webserver_button_runs_an_authorized_task(self) -> None:
		"""With permission, and without the flag, the button runs the task and returns its result."""
		task = mock.MagicMock()
		task.run_only_as_worker = 0
		task.run_task_on_webserver.return_value = ("a_function", True, "LOG-1")
		with mock.patch.object(btu_task, "authorize_doc_method") as authorize:
			result = _plain(BTUTask.btn_run_on_webserver)(task)
		authorize.assert_called_once_with(task)
		self.assertEqual(result, ("a_function", True, "LOG-1"))

	def test_run_task_on_webserver_is_not_whitelisted(self) -> None:
		"""The unguarded method must not be reachable over HTTP."""
		self.assertNotIn(BTUTask.run_task_on_webserver, frappe.whitelisted)

	def test_state_changing_buttons_accept_post_only(self) -> None:
		"""A GET request carries no CSRF token check, so these actions must be POST-only."""
		for method in (
			BTUTask.revert_to_draft,
			BTUTask.btn_run_on_webserver,
			BTUTask.btn_push_into_queue,
			BTUTaskSchedule.button_test_email_via_log,
			*_CONFIGURATION_BUTTONS,
		):
			with self.subTest(method=method.__qualname__):
				self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[method], ["POST"])

	def test_revert_to_draft_refuses_without_permission(self) -> None:
		"""Unlocking a task writes with db.set_value, which skips permissions: guard it first."""
		task = mock.MagicMock()
		with (
			mock.patch.object(btu_task, "authorize_doc_method", side_effect=frappe.PermissionError),
			mock.patch.object(frappe, "db", new=mock.MagicMock()) as database,
			self.assertRaises(frappe.PermissionError),
		):
			_plain(BTUTask.revert_to_draft)(task)
		database.set_value.assert_not_called()

	def test_push_into_queue_refuses_without_permission(self) -> None:
		"""A caller without write permission must not enqueue a task."""
		task = mock.MagicMock()
		with (
			mock.patch.object(btu_task, "authorize_doc_method", side_effect=frappe.PermissionError),
			self.assertRaises(frappe.PermissionError),
		):
			_plain(BTUTask.btn_push_into_queue)(task)
		task.submit_to_queue.assert_not_called()

	def test_schedule_test_email_refuses_without_permission(self) -> None:
		"""A caller without write permission must not write logs or send email."""
		schedule = mock.MagicMock()
		with (
			mock.patch(
				"btu.btu_core.doctype.btu_task_schedule.btu_task_schedule.authorize_doc_method",
				side_effect=frappe.PermissionError,
			),
			mock.patch.object(frappe, "db", new=mock.MagicMock()) as database,
			self.assertRaises(frappe.PermissionError),
		):
			_plain(BTUTaskSchedule.button_test_email_via_log)(schedule)
		database.commit.assert_not_called()


class TestReadOnlyHelpers(unittest.TestCase):
	"""The helpers that fill form dropdowns check read permission on what they read."""

	def test_new_task_defaults_need_read_on_btu_configuration(self) -> None:
		"""get_single() skips permissions, so the function must check them."""
		with (
			mock.patch.object(frappe, "has_permission", side_effect=frappe.PermissionError) as check,
			mock.patch.object(task_defaults, "get_task_defaults_from_configuration") as read,
			self.assertRaises(frappe.PermissionError),
		):
			_plain(task_defaults.get_new_task_defaults)()
		check.assert_called_once_with("BTU Configuration", "read", throw=True)
		read.assert_not_called()

	def test_new_task_defaults_returned_when_permitted(self) -> None:
		"""A permitted caller gets the configured defaults."""
		with (
			mock.patch.object(frappe, "has_permission", return_value=True),
			mock.patch.object(task_defaults, "get_task_defaults_from_configuration", return_value={"x": 1}),
		):
			self.assertEqual(_plain(task_defaults.get_new_task_defaults)(), {"x": 1})

	def test_queue_names_need_read_on_btu_task(self) -> None:
		"""Queue names come from bench config; BTU Task's form is what lists them."""
		with (
			mock.patch.object(frappe, "has_permission", side_effect=frappe.PermissionError) as check,
			mock.patch.object(form_options, "get_queues_timeout") as read,
			self.assertRaises(frappe.PermissionError),
		):
			_plain(form_options.get_rq_queue_names)()
		check.assert_called_once_with("BTU Task", "read", throw=True)
		read.assert_not_called()

	def test_queue_names_returned_sorted_when_permitted(self) -> None:
		"""A permitted caller gets the queue names, sorted."""
		with (
			mock.patch.object(frappe, "has_permission", return_value=True),
			mock.patch.object(form_options, "get_queues_timeout", return_value={"short": 1, "default": 1}),
		):
			self.assertEqual(_plain(form_options.get_rq_queue_names)(), ["default", "short"])


if __name__ == "__main__":
	unittest.main()


class TestConfigurationButtons(unittest.TestCase):
	"""The BTU Configuration buttons reload from the database and check write permission first."""

	def test_every_button_refuses_without_permission(self) -> None:
		"""A caller who fails the guard must not reach any side effect."""
		for method in _CONFIGURATION_BUTTONS:
			with self.subTest(method=method.__name__):
				configuration = mock.MagicMock()
				with (
					mock.patch.object(
						btu_configuration, "authorize_doc_method", side_effect=frappe.PermissionError
					) as authorize,
					mock.patch.object(btu_configuration.frappe, "get_doc") as get_doc,
					mock.patch.object(btu_configuration, "send_hello_email_to_current_user") as send_email,
					self.assertRaises(frappe.PermissionError),
				):
					_plain(method)(configuration)
				authorize.assert_called_once_with(configuration)
				get_doc.assert_not_called()
				send_email.assert_not_called()


class TestRqAdminEscaping(unittest.TestCase):
	"""frappe.msgprint does not sanitize, so text from RQ jobs must be escaped first."""

	PAYLOAD = "<img src=x onerror=alert(1)>"

	def test_failed_job_list_escapes_description(self) -> None:
		"""A job description carrying markup must not reach msgprint as markup."""
		queue = mock.MagicMock()
		queue.name = "default"
		queue.failed_job_registry.get_job_ids.return_value = ["job-1"]
		queue.fetch_job.return_value = mock.MagicMock(description=self.PAYLOAD)
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(rq_admin, "get_redis_conn"),
			mock.patch.object(rq_admin.Queue, "all", return_value=[queue]),
			mock.patch.object(frappe, "msgprint") as msgprint,
		):
			_plain(rq_admin.list_failed_jobs)()
		message = msgprint.call_args.args[0]
		self.assertNotIn("<img", message)
		self.assertIn("&lt;img", message)

	def test_job_details_escape_every_field(self) -> None:
		"""The JSON dump of a job (description, result, traceback) is escaped; line breaks still work."""
		queue = mock.MagicMock()
		queue.fetch_job.return_value = object()
		details = {"description": self.PAYLOAD, "execution_info": "line one\nline two"}
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(rq_admin, "get_redis_conn"),
			mock.patch.object(rq_admin.Queue, "from_queue_key", return_value=queue),
			mock.patch.object(rq_admin, "rq_job_to_dict", return_value=details),
			mock.patch.object(frappe, "msgprint") as msgprint,
		):
			_plain(rq_admin.print_job_details)("default", "job-1")
		message = msgprint.call_args.args[0]
		self.assertNotIn("<img", message)
		self.assertIn("<br>", message)

	def test_unknown_job_message_escapes_arguments(self) -> None:
		"""The caller's own job id and queue name are echoed back escaped."""
		queue = mock.MagicMock()
		queue.fetch_job.return_value = None
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(rq_admin, "get_redis_conn"),
			mock.patch.object(rq_admin.Queue, "from_queue_key", return_value=queue),
			mock.patch.object(frappe, "msgprint") as msgprint,
		):
			_plain(rq_admin.print_job_details)(self.PAYLOAD, self.PAYLOAD)
		self.assertNotIn("<img", msgprint.call_args.args[0])
