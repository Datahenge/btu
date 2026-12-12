"""Tests for BTU Run Later retry rules and result handling (no database needed)."""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# See license.txt

import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from btu.btu_core.doctype.btu_run_later.btu_run_later import BTURunLater

# A fixed "now" in the site's time zone, timezone-aware, like get_system_datetime_now() returns.
NOW = datetime(2026, 12, 12, 9, 0, 0, tzinfo=ZoneInfo("America/Los_Angeles"))
NOW_PATH = "btu.btu_core.doctype.btu_run_later.btu_run_later.get_system_datetime_now"


def _row(**fields: object) -> SimpleNamespace:
	"""A stand-in for a BTU Run Later document, as loaded from the database."""
	defaults = {"do_not_retry": 0, "retry_until": None}
	return SimpleNamespace(**(defaults | fields))


class TestCanRetry(unittest.TestCase):
	"""BTURunLater.can_retry() with the value types Frappe actually loads."""

	def can_retry(self, row: SimpleNamespace) -> bool:
		with patch(NOW_PATH, return_value=NOW):
			return BTURunLater.can_retry(row)

	def test_no_limits_means_retry(self) -> None:
		self.assertTrue(self.can_retry(_row()))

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


if __name__ == "__main__":
	unittest.main()
