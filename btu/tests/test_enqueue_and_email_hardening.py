"""Scheduled enqueue refuses disabled Schedules and unsubmitted Tasks; HTML emails escape Task output."""

import unittest
from unittest import mock

import frappe

from btu.btu_api import endpoints
from btu.btu_core import btu_email


def _plain(function):
	"""Return a whitelisted function without Frappe's argument-type wrapper (that needs a site)."""
	import inspect

	return inspect.unwrap(function)


def _enqueue(schedule_enabled: int, task_docstatus: int):
	"""Call the endpoint with mocked documents; return (response, frappe.enqueue mock)."""
	schedule = mock.MagicMock(task="TASK-1", enabled=schedule_enabled)
	schedule.name = "SCHED-1"
	task = mock.MagicMock(docstatus=task_docstatus, queue_name="default", max_task_duration=60)
	task.name = "TASK-1"
	with (
		mock.patch.object(endpoints, "_require_scheduler_role"),
		mock.patch.object(frappe, "get_doc", side_effect=[schedule, task]),
		mock.patch.object(endpoints, "_task_has_active_log", return_value=None),
		mock.patch.object(frappe, "enqueue") as enqueue,
		mock.patch.object(frappe, "logger"),
		mock.patch.object(frappe, "local", mock.MagicMock(site="site1")),
		mock.patch.object(endpoints, "scheduled_task_user", return_value="Administrator"),
		mock.patch.object(endpoints, "effective_max_task_duration", return_value=60),
	):
		response = _plain(endpoints.enqueue_for_next_available_worker)("SCHED-1")
	return response, enqueue


class TestEnqueueRefusals(unittest.TestCase):
	def test_disabled_schedule_is_not_enqueued(self) -> None:
		response, enqueue = _enqueue(schedule_enabled=0, task_docstatus=1)
		enqueue.assert_not_called()
		self.assertIn("disabled", response["skipped_because_not_runnable"])
		self.assertEqual(response["has_errors"], 0)

	def test_unsubmitted_task_is_not_enqueued(self) -> None:
		for docstatus in (0, 2):
			with self.subTest(docstatus=docstatus):
				response, enqueue = _enqueue(schedule_enabled=1, task_docstatus=docstatus)
				enqueue.assert_not_called()
				self.assertIn("not Submitted", response["skipped_because_not_runnable"])

	def test_enabled_schedule_with_submitted_task_is_enqueued(self) -> None:
		response, enqueue = _enqueue(schedule_enabled=1, task_docstatus=1)
		enqueue.assert_called_once()
		self.assertNotIn("skipped_because_not_runnable", response)


class TestHtmlEmailEscaping(unittest.TestCase):
	def _send(self, body: str, is_html: int):
		emailer = btu_email.Emailer.__new__(btu_email.Emailer)
		emailer.doc_btu_config = mock.MagicMock(default_email_account="Acct", email_body_is_html=is_html)
		emailer.emailto_list = ["a@example.com"]
		emailer.ccto_list = []
		emailer.bccto_list = []
		emailer.sender = "me@example.com"
		emailer.subject = "Subject"
		emailer.body = body
		with (
			mock.patch.object(frappe, "get_doc", return_value=mock.MagicMock(enable_outgoing=1)),
			mock.patch.object(frappe, "sendmail") as sendmail,
		):
			emailer._send_via_email_account()
		return sendmail.call_args.kwargs["message"]

	def test_task_output_is_escaped_but_line_breaks_survive(self) -> None:
		message = self._send("Outcome: ok\n<a href='http://evil'>click</a>", is_html=1)
		self.assertNotIn("<a href", message)
		self.assertIn("&lt;a href", message)
		self.assertIn("<br>", message)

	def test_plain_text_mode_is_untouched(self) -> None:
		self.assertEqual(self._send("a <b> c\nd", is_html=0), "a <b> c\nd")
