"""Webserver-mode liveness: the daemon's last poll, and a ping that is not sent."""

import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import frappe

from btu.btu_api import scheduler


def _cache(value):
	cache = MagicMock()
	cache.get_value.return_value = value
	return cache


class TestSchedulerStatus(unittest.TestCase):
	def test_direct_mode_reports_no_poll_information(self):
		with patch.object(scheduler, "_scheduler_poll_mode", return_value=False):
			status = scheduler.scheduler_status()
		self.assertEqual((status["poll_mode"], status["polling"]), (False, None))

	def test_recent_poll_is_polling_and_an_old_one_is_not(self):
		for age, polling in ((10, True), (scheduler.POLL_STALE_AFTER_SECONDS + 60, False)):
			last = (datetime.now(UTC) - timedelta(seconds=age)).isoformat()
			with (
				self.subTest(age=age),
				patch.object(scheduler, "_scheduler_poll_mode", return_value=True),
				patch.object(frappe, "cache", _cache(last)),
			):
				status = scheduler.scheduler_status()
			self.assertEqual(status["polling"], polling)
			self.assertGreaterEqual(status["seconds_since_poll"], age)

	def test_no_recorded_poll_is_not_polling(self):
		with (
			patch.object(scheduler, "_scheduler_poll_mode", return_value=True),
			patch.object(frappe, "cache", _cache(None)),
		):
			status = scheduler.scheduler_status()
		self.assertEqual((status["polling"], status["last_poll_utc"]), (False, None))

	def test_polling_for_commands_records_the_poll(self):
		from btu.btu_api import endpoints

		redis_conn = MagicMock()
		redis_conn.lpop.return_value = None
		with (
			patch.object(frappe, "only_for"),
			patch.object(scheduler, "_get_redis_connection", return_value=redis_conn),
			patch.object(scheduler, "record_scheduler_poll") as record,
		):
			self.assertEqual(endpoints.get_pending_scheduler_commands(), [])
		record.assert_called_once()


def _status_for(last_poll):
	"""scheduler_status() in webserver mode, with ``last_poll`` as the recorded time (or None)."""
	with (
		patch.object(scheduler, "_scheduler_poll_mode", return_value=True),
		patch.object(frappe, "cache", _cache(last_poll)),
		patch.object(frappe, "_", side_effect=lambda text: text),
	):
		return scheduler.scheduler_status()


def _seconds_ago(seconds):
	return (datetime.now(UTC) - timedelta(seconds=seconds)).isoformat()


class TestSchedulerBanner(unittest.TestCase):
	"""The banner must say what is wrong, and only be red when something has failed."""

	def test_never_contacted_is_an_orange_warning_that_says_schedules_will_not_run(self):
		status = _status_for(None)
		self.assertEqual((status["state"], status["indicator"]), (scheduler.STATE_NEVER_POLLED, "orange"))
		self.assertIn("has not contacted this site yet", status["message"])
		self.assertIn("webserver mode", status["message"])
		self.assertIn("recurring Task Schedules will not run", status["message"])
		self.assertNotIn("poll", status["message"].lower())

	def test_connected_is_green(self):
		status = _status_for(_seconds_ago(10))
		self.assertEqual((status["state"], status["indicator"]), (scheduler.STATE_CONNECTED, "green"))
		self.assertIn("is connected", status["message"])
		self.assertRegex(status["message"], r"last contact \d+ seconds? ago")

	def test_went_quiet_is_red(self):
		status = _status_for(_seconds_ago(5 * 60))
		self.assertEqual((status["state"], status["indicator"]), (scheduler.STATE_STOPPED, "red"))
		self.assertIn("last contacted this site 5 minutes ago", status["message"])
		self.assertIn("may have stopped", status["message"])
		self.assertIn("not running", status["message"])

	def test_red_is_only_used_after_the_scheduler_was_seen(self):
		"""A site that has never been contacted must never show as an error."""
		self.assertNotEqual(_status_for(None)["indicator"], "red")

	def test_the_edge_of_the_two_minute_window(self):
		self.assertEqual(
			_status_for(_seconds_ago(scheduler.POLL_STALE_AFTER_SECONDS - 5))["indicator"], "green"
		)
		self.assertEqual(
			_status_for(_seconds_ago(scheduler.POLL_STALE_AFTER_SECONDS + 5))["indicator"], "red"
		)

	def test_direct_mode_has_no_banner(self):
		with patch.object(scheduler, "_scheduler_poll_mode", return_value=False):
			status = scheduler.scheduler_status()
		self.assertEqual((status["state"], status["message"], status["indicator"]), (None, None, None))

	def test_the_existing_status_fields_are_unchanged(self):
		status = _status_for(_seconds_ago(10))
		for key in ("poll_mode", "last_poll_utc", "seconds_since_poll", "polling"):
			self.assertIn(key, status)
		self.assertTrue(status["polling"])


class TestElapsedText(unittest.TestCase):
	def test_durations_read_naturally(self):
		cases = (
			(0, "0 seconds"),
			(1, "1 second"),
			(45, "45 seconds"),
			(59, "59 seconds"),
			(60, "1 minute"),
			(125, "2 minutes"),
			(3599, "59 minutes"),
			(3600, "1 hour"),
			(7300, "2 hours"),
			(86400, "1 day"),
			(3 * 86400 + 5, "3 days"),
		)
		for seconds, expected in cases:
			with self.subTest(seconds=seconds):
				self.assertEqual(scheduler.elapsed_text(seconds), expected)

	def test_a_negative_duration_is_shown_as_zero(self):
		self.assertEqual(scheduler.elapsed_text(-5), "0 seconds")


class TestPingButtonInWebserverMode(unittest.TestCase):
	def _press(self, last_poll):
		from btu.btu_core.doctype.btu_configuration import btu_configuration
		from btu.btu_core.doctype.btu_configuration.btu_configuration import BTUConfiguration

		status = _status_for(last_poll)
		with (
			patch.object(btu_configuration, "authorize_doc_method"),
			patch("btu.btu_api.scheduler.scheduler_status", return_value=status),
			patch.object(btu_configuration.SchedulerAPI, "send_ping") as send_ping,
			patch.object(frappe, "msgprint") as msgprint,
		):
			import inspect

			inspect.unwrap(BTUConfiguration.button_send_ping)(MagicMock())
		send_ping.assert_not_called()
		return msgprint

	def test_it_shows_the_same_message_and_color_as_the_banner(self):
		for last_poll, indicator in (
			(None, "orange"),
			(_seconds_ago(5), "green"),
			(_seconds_ago(600), "red"),
		):
			with self.subTest(indicator=indicator):
				msgprint = self._press(last_poll)
				self.assertEqual(msgprint.call_args.kwargs["indicator"], indicator)
				self.assertIn("BTU Scheduler", msgprint.call_args.args[0])


class TestBannerScript(unittest.TestCase):
	def test_the_form_shows_the_servers_message_and_color(self):
		from pathlib import Path

		script = (
			Path(scheduler.__file__).resolve().parent.parent
			/ "btu_core/doctype/btu_configuration/btu_configuration.js"
		).read_text(encoding="utf-8")
		self.assertIn("status.message", script)
		self.assertIn("status.indicator", script)
		self.assertNotIn("no poll recorded yet", script)
