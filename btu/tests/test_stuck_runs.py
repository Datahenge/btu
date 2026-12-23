"""Tests for stuck-run handling: the duration fallback, the timeout check, and skipped runs.

No database needed: Frappe is mocked where the code touches it.
"""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# See license.txt

import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch
from zoneinfo import ZoneInfo

from btu.btu_core import task_defaults
from btu.btu_core.doctype.btu_task.btu_task import BTUTask
from btu.btu_core.doctype.btu_task_log import btu_task_log

NOW = datetime(2026, 12, 12, 9, 0, 0, tzinfo=ZoneInfo("America/Los_Angeles"))
LOG = "btu.btu_core.doctype.btu_task_log.btu_task_log"


class TestEffectiveMaxTaskDuration(unittest.TestCase):
	"""One fallback for Max Task Duration, used everywhere."""

	def _effective(self, task_value, config_value):
		with patch.object(task_defaults, "frappe") as fake_frappe:
			fake_frappe.db.get_single_value.return_value = config_value
			return task_defaults.effective_max_task_duration(task_value)

	def test_task_value_wins(self) -> None:
		self.assertEqual(self._effective(120, 900), 120)

	def test_zero_falls_back_to_configuration(self) -> None:
		# A blank Int field is stored as 0.
		self.assertEqual(self._effective(0, 900), 900)

	def test_none_and_negative_fall_back(self) -> None:
		self.assertEqual(self._effective(None, 900), 900)
		self.assertEqual(self._effective(-5, 900), 900)

	def test_no_configuration_means_600(self) -> None:
		self.assertEqual(self._effective(0, 0), 600)


def _fake_log(name: str, task: str, created: datetime) -> MagicMock:
	log = MagicMock()
	log.name, log.task, log.creation, log.success_fail = name, task, created, "In-Progress"
	return log


class TestTimeoutCheck(unittest.TestCase):
	"""check_in_progress_logs_for_timeout() with the naive datetimes Frappe actually loads."""

	def _check(self, logs: dict, durations: dict) -> None:
		def get_doc(_doctype, name):
			value = logs[name]
			if isinstance(value, Exception):
				raise value
			return value

		with (
			patch(f"{LOG}.frappe") as fake_frappe,
			patch(f"{LOG}.site_now_naive", return_value=NOW.replace(tzinfo=None)),
			patch("btu.temporal.site_timezone", return_value=NOW.tzinfo),
			patch(f"{LOG}.effective_max_task_duration", side_effect=lambda v: v or 600),
		):
			fake_frappe.get_list.return_value = list(logs)
			fake_frappe.get_doc.side_effect = get_doc
			fake_frappe.db.get_value.side_effect = lambda _dt, task, _field: durations.get(task)
			btu_task_log.check_in_progress_logs_for_timeout()

	def test_overdue_log_marked_timeout(self) -> None:
		log = _fake_log("LOG-1", "BTU-1", datetime(2026, 12, 12, 8, 0, 0))  # 3600 s ago, naive
		self._check({"LOG-1": log}, {"BTU-1": 600})
		self.assertEqual(log.success_fail, "Timeout")
		log.save.assert_called_once()

	def test_recent_log_left_alone(self) -> None:
		log = _fake_log("LOG-1", "BTU-1", datetime(2026, 12, 12, 8, 55, 0))  # 300 s ago
		self._check({"LOG-1": log}, {"BTU-1": 600})
		self.assertEqual(log.success_fail, "In-Progress")
		log.save.assert_not_called()

	def test_aware_creation_in_another_zone_is_converted(self) -> None:
		# 16:00 UTC is 08:00 in Los Angeles: 3600 s before NOW, so overdue at 600 s.
		log = _fake_log("LOG-1", "BTU-1", datetime(2026, 12, 12, 16, 0, 0, tzinfo=ZoneInfo("UTC")))
		self._check({"LOG-1": log}, {"BTU-1": 600})
		self.assertEqual(log.success_fail, "Timeout")

	def test_aware_creation_recent_in_another_zone_is_left_alone(self) -> None:
		# 06:55 in Honolulu is 08:55 in Los Angeles: 300 s before NOW, so not overdue. Stripping the
		# zone without converting would read it as 06:55 local, 7500 s ago, and wrongly mark Timeout.
		log = _fake_log(
			"LOG-1", "BTU-1", datetime(2026, 12, 12, 6, 55, 0, tzinfo=ZoneInfo("Pacific/Honolulu"))
		)
		self._check({"LOG-1": log}, {"BTU-1": 600})
		self.assertEqual(log.success_fail, "In-Progress")

	def test_bad_row_does_not_stop_the_others(self) -> None:
		good = _fake_log("LOG-2", "BTU-2", datetime(2026, 12, 12, 8, 0, 0))
		self._check({"LOG-1": RuntimeError("row is broken"), "LOG-2": good}, {"BTU-2": 600})
		self.assertEqual(good.success_fail, "Timeout")

	def test_save_failure_does_not_stop_the_others(self) -> None:
		# A log whose Task was deleted fails link validation when saved.
		broken = _fake_log("LOG-1", "BTU-GONE", datetime(2026, 12, 12, 8, 0, 0))
		broken.save.side_effect = RuntimeError("Could not find Task: BTU-GONE")
		good = _fake_log("LOG-2", "BTU-2", datetime(2026, 12, 12, 8, 0, 0))
		self._check({"LOG-1": broken, "LOG-2": good}, {"BTU-2": 600})
		good.save.assert_called_once()
		self.assertEqual(good.success_fail, "Timeout")


class TestTaskFormShowsActiveRun(unittest.TestCase):
	"""BTUTask.onload() must exist on BTUTask itself, and pass the blocking run to the form."""

	def test_onload_is_a_btutask_method(self) -> None:
		self.assertIn("onload", BTUTask.__dict__)

	def test_onload_sets_active_run(self) -> None:
		task = SimpleNamespace(
			name="BTU-1", max_task_duration=600, function_string="myapp.tasks.run", set_onload=MagicMock()
		)
		info = {"log": "LOG-1", "started": "2026-12-12 08:00:00", "max_task_duration": 600}
		with (
			patch("btu.btu_core.doctype.btu_task.btu_task.active_run_info", return_value=info),
			patch("btu.btu_core.task_policy.describe_function_string", return_value=None),
		):
			BTUTask.onload(task)
		# Exactly these two, in this order: a change to what onload sets must show up here.
		self.assertEqual(
			task.set_onload.call_args_list,
			[call("btu_active_run", info), call("btu_task_policy_notice", None)],
		)


class TestSkippedRunIsReported(unittest.TestCase):
	"""Run via RQ Worker must not say 'submitted' when the run was skipped."""

	def _submit(self, blocking_log):
		task = SimpleNamespace(name="BTU-1", reload=lambda: None, _can_run_on_webserver=lambda: True)
		task.push_task_into_queue = lambda: blocking_log
		with patch("btu.btu_core.doctype.btu_task.btu_task.frappe") as fake_frappe:
			BTUTask.submit_to_queue(task, quiet=False)
		return fake_frappe.msgprint.call_args

	def test_skipped_run_says_not_queued(self) -> None:
		call = self._submit("LOG-7")
		self.assertIn("Not queued", call.args[0])
		self.assertIn("LOG-7", call.args[0])

	def test_queued_run_says_submitted(self) -> None:
		call = self._submit(None)
		self.assertIn("has been submitted", call.args[0])


if __name__ == "__main__":
	unittest.main()
