"""Tests for check_in_progress_logs_for_timeout() (no database needed)."""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# See license.txt

import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from btu.btu_core.doctype.btu_task_log import btu_task_log

NOW = datetime(2026, 12, 12, 9, 0, 0, tzinfo=ZoneInfo("America/Los_Angeles"))
LOG = "btu.btu_core.doctype.btu_task_log.btu_task_log"


def _fake_log(name: str, task: str, created: datetime) -> MagicMock:
	log = MagicMock()
	log.name, log.task, log.creation, log.success_fail = name, task, created, "In-Progress"
	return log


class TestTimeoutCheck(unittest.TestCase):
	"""The check, with the naive datetimes Frappe actually loads."""

	def _check(self, logs: dict, durations: dict, config_default: int = 600) -> None:
		def get_doc(_doctype, name):
			value = logs[name]
			if isinstance(value, Exception):
				raise value
			return value

		with (
			patch(f"{LOG}.frappe") as fake_frappe,
			patch(f"{LOG}.get_system_datetime_now", return_value=NOW),
		):
			fake_frappe.get_list.return_value = list(logs)
			fake_frappe.get_doc.side_effect = get_doc
			fake_frappe.db.get_single_value.return_value = config_default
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

	def test_zero_duration_uses_configuration(self) -> None:
		log = _fake_log("LOG-1", "BTU-1", datetime(2026, 12, 12, 8, 55, 0))  # 300 s ago
		self._check({"LOG-1": log}, {"BTU-1": 0}, config_default=900)
		self.assertEqual(log.success_fail, "In-Progress")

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

	def test_save_failure_does_not_stop_the_others(self) -> None:
		# A log whose Task was deleted fails link validation when saved.
		broken = _fake_log("LOG-1", "BTU-GONE", datetime(2026, 12, 12, 8, 0, 0))
		broken.save.side_effect = RuntimeError("Could not find Task: BTU-GONE")
		good = _fake_log("LOG-2", "BTU-2", datetime(2026, 12, 12, 8, 0, 0))
		self._check({"LOG-1": broken, "LOG-2": good}, {"BTU-2": 600})
		good.save.assert_called_once()
		self.assertEqual(good.success_fail, "Timeout")

	def test_bad_row_does_not_stop_the_others(self) -> None:
		good = _fake_log("LOG-2", "BTU-2", datetime(2026, 12, 12, 8, 0, 0))
		self._check({"LOG-1": RuntimeError("row is broken"), "LOG-2": good}, {"BTU-2": 600})
		self.assertEqual(good.success_fail, "Timeout")


if __name__ == "__main__":
	unittest.main()
