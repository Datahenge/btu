"""Unit tests for BTUTaskSchedule.validate(), which derives the description from the cron string."""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# See license.txt

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cron_descriptor.Exception import FormatError

from btu.btu_core.doctype.btu_task_schedule import btu_task_schedule as module
from btu.btu_core.doctype.btu_task_schedule.btu_task_schedule import BTUTaskSchedule


def _schedule(cron_string: str) -> SimpleNamespace:
	return SimpleNamespace(
		queue_name="default",
		cron_timezone="America/New_York",
		cron_string=cron_string,
		schedule_description=None,
	)


class TestValidate(unittest.TestCase):
	def _validate(self, cron_string: str) -> SimpleNamespace:
		doc = _schedule(cron_string)
		with (
			patch.object(module, "validate_rq_queue_name"),
			patch.object(module, "validate_cron_timezone"),
		):
			BTUTaskSchedule.validate(doc)
		return doc

	def test_a_valid_cron_string_gets_a_description(self) -> None:
		doc = self._validate("0 18 * * *")
		self.assertIn("06:00 PM", doc.schedule_description)

	def test_every_five_minutes_is_described(self) -> None:
		self.assertIn("5 minutes", self._validate("*/5 * * * *").schedule_description)

	def test_an_invalid_cron_string_is_refused(self) -> None:
		with self.assertRaises(FormatError):
			self._validate("not a cron string")


if __name__ == "__main__":
	unittest.main()
