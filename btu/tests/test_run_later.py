"""Tests for BTU Run Later retry rules and result handling (no database needed)."""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# See license.txt

import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from btu.btu_core.doctype.btu_run_later.btu_run_later import BTURunLater

# A fixed "now" in the site's time zone, timezone-aware, like get_system_datetime_now() returns.
NOW = datetime(2026, 12, 12, 9, 0, 0, tzinfo=ZoneInfo("America/Los_Angeles"))
NOW_PATH = "btu.btu_core.doctype.btu_run_later.btu_run_later.site_now_naive"
ZONE_PATH = "btu.temporal.site_timezone"  # used by to_site_naive() for aware values


def _row(**fields: object) -> SimpleNamespace:
	"""A stand-in for a BTU Run Later document, as loaded from the database."""
	defaults = {"do_not_retry": 0, "retry_until": None, "hold_until": None, "creation": None}
	row = SimpleNamespace(**(defaults | fields))
	row.retry_deadline = lambda: BTURunLater.retry_deadline(row)
	return row


class TestCanRetry(unittest.TestCase):
	"""BTURunLater.can_retry() with the value types Frappe actually loads."""

	def can_retry(self, row: SimpleNamespace) -> bool:
		with (
			patch(NOW_PATH, return_value=NOW.replace(tzinfo=None)),
			patch(ZONE_PATH, return_value=NOW.tzinfo),
		):
			return BTURunLater.can_retry(row)

	def test_no_dates_at_all_means_retry(self) -> None:
		self.assertTrue(self.can_retry(_row()))

	def test_default_window_open(self) -> None:
		# Retry Until blank: retry for 24 hours after Hold Until.
		self.assertTrue(self.can_retry(_row(hold_until=datetime(2026, 12, 11, 10, 0, 0))))

	def test_default_window_closed(self) -> None:
		self.assertFalse(self.can_retry(_row(hold_until=datetime(2026, 12, 11, 8, 0, 0))))

	def test_default_window_falls_back_to_creation(self) -> None:
		self.assertFalse(self.can_retry(_row(creation=datetime(2026, 12, 10, 9, 0, 0))))
		self.assertTrue(self.can_retry(_row(creation="2026-12-12 08:00:00")))

	def test_explicit_retry_until_beats_default_window(self) -> None:
		row = _row(hold_until=datetime(2026, 12, 1, 0, 0, 0), retry_until=datetime(2026, 12, 13, 0, 0, 0))
		self.assertTrue(self.can_retry(row))

	def test_do_not_retry(self) -> None:
		self.assertFalse(self.can_retry(_row(do_not_retry=1)))

	def test_retry_until_in_future_naive_datetime(self) -> None:
		# Frappe loads Datetime fields as naive datetimes, in the site's time zone.
		self.assertTrue(self.can_retry(_row(retry_until=datetime(2026, 12, 12, 10, 0, 0))))

	def test_retry_until_in_past_naive_datetime(self) -> None:
		self.assertFalse(self.can_retry(_row(retry_until=datetime(2026, 12, 12, 8, 0, 0))))

	def test_retry_until_as_string(self) -> None:
		# Set through the API or a form, before the document is reloaded, it can still be a string.
		self.assertTrue(self.can_retry(_row(retry_until="2026-12-12 10:00:00")))
		self.assertFalse(self.can_retry(_row(retry_until="2026-12-12 08:00:00")))

	def test_retry_until_exactly_now(self) -> None:
		self.assertFalse(self.can_retry(_row(retry_until=NOW.replace(tzinfo=None))))

	def test_retry_until_aware_datetime(self) -> None:
		later = NOW + timedelta(hours=1)
		self.assertTrue(self.can_retry(_row(retry_until=later)))


WF = "btu.btu_core.wrapped_function"


class _FakeRunLater(SimpleNamespace):
	"""A BTU Run Later row that records save() calls."""

	def save(self) -> None:
		self.saved = True


def _run(row: _FakeRunLater, *, task_result=None, new_task_result=None, raises=None, can_retry=True):
	"""Run enqueued_run_later_instance() against a fake row, with Frappe mocked out."""
	from btu.btu_core import wrapped_function

	row.can_retry = lambda: can_retry
	fake_task = SimpleNamespace(run_task_on_webserver=lambda: task_result)
	if raises:
		fake_task.run_task_on_webserver = lambda: (_ for _ in ()).throw(raises)

	def get_doc(doctype, name, **_kwargs):
		return row if doctype == "BTU Run Later" else fake_task

	# frappe.db is a context-local proxy that can't be patched outside a site, so the handler
	# module's whole `frappe` reference is replaced.
	with (
		patch(f"{WF}.frappe") as fake_frappe,
		patch(
			f"{WF}.create_one_shot_task",
			return_value=SimpleNamespace(run_task_on_webserver=lambda: new_task_result),
		) as create,
	):
		fake_frappe.get_doc.side_effect = get_doc
		wrapped_function.enqueued_run_later_instance("BTU-RL-1")
	row.create_calls = create.call_args_list
	return row


class TestEnqueuedRunLaterInstance(unittest.TestCase):
	"""The Run Later row's result must follow the task's result, not just 'no exception'."""

	def test_existing_task_success(self) -> None:
		row = _run(_FakeRunLater(name="BTU-RL-1", btu_task="BTU-1"), task_result=("f", True, "LOG-1"))
		self.assertEqual((row.last_result, row.execution_status), ("Success", "Completed"))

	def test_existing_task_failure_retries(self) -> None:
		row = _run(_FakeRunLater(name="BTU-RL-1", btu_task="BTU-1"), task_result=("f", False, "LOG-1"))
		self.assertEqual((row.last_result, row.execution_status), ("Error", "Pending Future"))

	def test_existing_task_failure_gives_up(self) -> None:
		row = _run(
			_FakeRunLater(name="BTU-RL-1", btu_task="BTU-1"),
			task_result=("f", False, "LOG-1"),
			can_retry=False,
		)
		self.assertEqual((row.last_result, row.execution_status), ("Error", "Abandoned"))

	def test_existing_task_refused_to_run(self) -> None:
		# run_task_on_webserver() returns (name, False, None) when mandatory arguments are missing.
		row = _run(_FakeRunLater(name="BTU-RL-1", btu_task="BTU-1"), task_result=("f", False, None))
		self.assertEqual(row.last_result, "Error")

	def test_start_error(self) -> None:
		row = _run(_FakeRunLater(name="BTU-RL-1", btu_task="BTU-1"), raises=RuntimeError("boom"))
		self.assertEqual((row.last_result, row.execution_status), ("Error", "Pending Future"))

	def _new_task_row(self) -> _FakeRunLater:
		return _FakeRunLater(
			name="BTU-RL-1",
			btu_task=None,
			new_task_name="Follow up",
			new_task_function_path="myapp.f",
			btu_task_arguments="{}",
		)

	def test_new_task_success(self) -> None:
		row = _run(self._new_task_row(), new_task_result=("f", True, "LOG-9"))
		self.assertEqual((row.last_result, row.execution_status), ("Success", "Completed"))

	def test_new_task_failure(self) -> None:
		row = _run(self._new_task_row(), new_task_result=("f", False, "LOG-9"))
		self.assertEqual((row.last_result, row.execution_status), ("Error", "Pending Future"))

	def test_new_task_is_created_without_a_queue(self) -> None:
		# It must run here, in this worker, not be queued for another one.
		row = _run(self._new_task_row(), new_task_result=("f", True, "LOG-9"))
		self.assertIsNone(row.create_calls[0].kwargs["queue_name"])


class TestCreateAndRunOneShot(unittest.TestCase):
	"""queue_name=None must run in-process, even though the new Task's queue gets a default."""

	BT = "btu.btu_core.doctype.btu_task.btu_task"

	def _call(self, queue_name):
		from btu.btu_core.doctype.btu_task import btu_task

		task = MagicMock()
		task.name = "BTU-1"
		task.queue_name = "default"  # filled in from BTU Configuration by before_insert()
		with patch(f"{self.BT}.create_one_shot_task", return_value=task):
			btu_task.create_and_run_one_shot("x", "myapp.f", {}, queue_name=queue_name)
		return task

	def test_no_queue_runs_in_process(self) -> None:
		task = self._call(None)
		task.run_task_on_webserver.assert_called_once()
		task.submit_to_queue.assert_not_called()

	def test_queue_is_queued(self) -> None:
		task = self._call("short")
		task.submit_to_queue.assert_called_once()
		task.run_task_on_webserver.assert_not_called()


if __name__ == "__main__":
	unittest.main()
