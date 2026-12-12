"""Tests for btu.temporal (no database needed; the site time zone is mocked)."""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# See license.txt

import unittest
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from btu import temporal

LA = ZoneInfo("America/Los_Angeles")


class SiteTimeZoneCase(unittest.TestCase):
	"""Every test runs with the site's time zone set to America/Los_Angeles."""

	site_zone_name = "America/Los_Angeles"

	def setUp(self) -> None:
		patcher = patch.object(temporal, "frappe")
		fake_frappe = patcher.start()
		fake_frappe.db.get_system_setting.return_value = self.site_zone_name
		self.addCleanup(patcher.stop)


class TestSiteTimeZone(SiteTimeZoneCase):
	def test_returns_zoneinfo(self) -> None:
		zone = temporal.site_timezone()
		self.assertIsInstance(zone, ZoneInfo)
		self.assertEqual(zone.key, "America/Los_Angeles")

	def test_now_is_aware_in_site_zone(self) -> None:
		now = temporal.get_system_datetime_now()
		self.assertEqual(now.tzinfo.key, "America/Los_Angeles")
		self.assertLess(abs(now - datetime.now(UTC)), timedelta(seconds=5))

	def test_site_now_naive_matches_site_wall_clock(self) -> None:
		naive = temporal.site_now_naive()
		self.assertIsNone(naive.tzinfo)
		expected = datetime.now(UTC).astimezone(LA).replace(tzinfo=None)
		self.assertLess(abs(naive - expected), timedelta(seconds=5))


class TestNoTimeZoneConfigured(SiteTimeZoneCase):
	site_zone_name = None

	def test_missing_zone_raises_instead_of_defaulting(self) -> None:
		# Frappe's get_system_timezone() would quietly return "Asia/Kolkata" here.
		with self.assertRaises(ValueError):
			temporal.site_timezone()


class TestMakeDatetimeNaive(SiteTimeZoneCase):
	def test_aware_in_site_zone(self) -> None:
		aware = datetime(2026, 12, 12, 9, 30, tzinfo=LA)
		self.assertEqual(temporal.make_datetime_naive(aware), datetime(2026, 12, 12, 9, 30))

	def test_refuses_naive(self) -> None:
		with self.assertRaises(TypeError):
			temporal.make_datetime_naive(datetime(2026, 12, 12, 9, 30))

	def test_refuses_non_datetime(self) -> None:
		for value in (None, date(2026, 12, 12), "2026-12-12 09:30:00"):
			with self.subTest(value=value), self.assertRaises(TypeError):
				temporal.make_datetime_naive(value)

	def test_refuses_other_zone_instead_of_moving_the_instant(self) -> None:
		# 17:30 UTC is 09:30 in Los Angeles. Stripping the zone would give 17:30: eight hours off.
		with self.assertRaises(ValueError):
			temporal.make_datetime_naive(datetime(2026, 12, 12, 17, 30, tzinfo=UTC))

	def test_accepts_other_zone_with_same_offset(self) -> None:
		# Tijuana follows US Pacific time, so its wall-clock time is the same as Los Angeles'.
		# (Not Vancouver: British Columbia stops changing its clocks in 2026, and current time zone
		# data puts it at UTC-7 all year. make_datetime_naive() rightly refuses it in winter.)
		aware = datetime(2026, 12, 12, 9, 30, tzinfo=ZoneInfo("America/Tijuana"))
		self.assertEqual(temporal.make_datetime_naive(aware), datetime(2026, 12, 12, 9, 30))

	def test_both_sides_of_the_repeated_autumn_hour(self) -> None:
		# 2026-11-01: 01:30 happens twice in Los Angeles (PDT, then PST). Both are in the site zone.
		first = datetime(2026, 11, 1, 1, 30, tzinfo=LA, fold=0)
		second = datetime(2026, 11, 1, 1, 30, tzinfo=LA, fold=1)
		self.assertNotEqual(first.utcoffset(), second.utcoffset())
		self.assertEqual(temporal.make_datetime_naive(first), datetime(2026, 11, 1, 1, 30))
		self.assertEqual(temporal.make_datetime_naive(second).replace(fold=0), datetime(2026, 11, 1, 1, 30))


class TestToSiteNaive(SiteTimeZoneCase):
	def test_naive_is_taken_as_site_local(self) -> None:
		value = datetime(2026, 12, 12, 9, 30)
		self.assertEqual(temporal.to_site_naive(value), value)

	def test_aware_utc_is_converted_not_relabelled(self) -> None:
		result = temporal.to_site_naive(datetime(2026, 12, 12, 17, 30, tzinfo=UTC))
		self.assertEqual(result, datetime(2026, 12, 12, 9, 30))

	def test_aware_site_zone_keeps_its_wall_clock(self) -> None:
		result = temporal.to_site_naive(datetime(2026, 12, 12, 9, 30, tzinfo=LA))
		self.assertEqual(result, datetime(2026, 12, 12, 9, 30))

	def test_zone_behind_the_site(self) -> None:
		# 07:30 in Honolulu is 09:30 in Los Angeles.
		result = temporal.to_site_naive(datetime(2026, 12, 12, 7, 30, tzinfo=ZoneInfo("Pacific/Honolulu")))
		self.assertEqual(result, datetime(2026, 12, 12, 9, 30))

	def test_strings_as_frappe_writes_them(self) -> None:
		self.assertEqual(temporal.to_site_naive("2026-12-12 09:30:00"), datetime(2026, 12, 12, 9, 30))
		self.assertEqual(
			temporal.to_site_naive("2026-12-12 09:30:00.123456"), datetime(2026, 12, 12, 9, 30, 0, 123456)
		)
		self.assertEqual(temporal.to_site_naive("2026-12-12T09:30:00"), datetime(2026, 12, 12, 9, 30))

	def test_string_with_offset_is_converted(self) -> None:
		self.assertEqual(temporal.to_site_naive("2026-12-12 17:30:00+00:00"), datetime(2026, 12, 12, 9, 30))

	def test_bad_input_raises(self) -> None:
		for value in ("", "   ", "Friday", "2026-13-45 09:30:00"):
			with self.subTest(value=value), self.assertRaises(ValueError):
				temporal.to_site_naive(value)
		for value in (None, date(2026, 12, 12), 1734000000):
			with self.subTest(value=value), self.assertRaises(TypeError):
				temporal.to_site_naive(value)

	def test_spring_forward(self) -> None:
		# 2026-03-08: Los Angeles jumps from 02:00 PST to 03:00 PDT (10:00 UTC).
		before = temporal.to_site_naive(datetime(2026, 3, 8, 9, 30, tzinfo=UTC))
		after = temporal.to_site_naive(datetime(2026, 3, 8, 10, 30, tzinfo=UTC))
		self.assertEqual(before, datetime(2026, 3, 8, 1, 30))
		self.assertEqual(after, datetime(2026, 3, 8, 3, 30))

	def test_fall_back(self) -> None:
		# 2026-11-01: Los Angeles goes from 02:00 PDT back to 01:00 PST (09:00 UTC). Two different
		# instants give the same naive wall-clock time. That ambiguity is inherent in naive
		# storage, which is how Frappe stores Datetime fields.
		first = temporal.to_site_naive(datetime(2026, 11, 1, 8, 30, tzinfo=UTC))
		second = temporal.to_site_naive(datetime(2026, 11, 1, 9, 30, tzinfo=UTC))
		self.assertEqual(first, datetime(2026, 11, 1, 1, 30))
		self.assertEqual(second.replace(fold=0), datetime(2026, 11, 1, 1, 30))


class TestIsoStrings(unittest.TestCase):
	def test_date_to_iso_string(self) -> None:
		self.assertEqual(temporal.date_to_iso_string(date(2021, 12, 26)), "2021-12-26")

	def test_date_to_iso_string_refuses_datetime_and_strings(self) -> None:
		for value in (datetime(2021, 12, 26, 9, 30), "2021-12-26", None):
			with self.subTest(value=value), self.assertRaises(TypeError):
				temporal.date_to_iso_string(value)

	def test_datetime_to_iso_string(self) -> None:
		self.assertEqual(
			temporal.datetime_to_iso_string(datetime(2026, 12, 12, 9, 30)), "2026-12-12 09:30:00"
		)
		aware = datetime(2026, 12, 12, 9, 30, tzinfo=LA)
		self.assertEqual(temporal.datetime_to_iso_string(aware), "2026-12-12 09:30:00-08:00")
		with self.assertRaises(TypeError):
			temporal.datetime_to_iso_string(None)

	def test_iso_string_to_date(self) -> None:
		self.assertEqual(temporal.iso_string_to_date("2026-12-12"), date(2026, 12, 12))
		self.assertEqual(temporal.iso_string_to_date(" 2026-12-12 "), date(2026, 12, 12))
		self.assertEqual(temporal.iso_string_to_date(datetime(2026, 12, 12, 9, 30)), date(2026, 12, 12))
		self.assertIs(type(temporal.iso_string_to_date(datetime(2026, 12, 12))), date)
		self.assertEqual(temporal.iso_string_to_date(date(2026, 12, 12)), date(2026, 12, 12))

	def test_iso_string_to_date_bad_input_raises(self) -> None:
		# The original returned None for these, or (for "Friday", in an older version) the next Friday.
		for value in ("", "Friday", "2026-13-01", "2026-12-12T00:00", "12/12/2026"):
			with self.subTest(value=value), self.assertRaises(ValueError):
				temporal.iso_string_to_date(value)
		with self.assertRaises(TypeError):
			temporal.iso_string_to_date(None)

	def test_dict_to_dateless_dict(self) -> None:
		value = {"when": datetime(2026, 12, 12, 9, 30), "days": [date(2026, 12, 1)], "n": 3}
		self.assertEqual(
			temporal.dict_to_dateless_dict(value),
			{"when": "2026-12-12 09:30:00", "days": ["2026-12-01"], "n": 3},
		)


class TestValidateDatatype(unittest.TestCase):
	def test_always_checks(self) -> None:
		# The original did nothing unless the TEMPORAL_TYPE_CHECKING environment variable was set.
		with self.assertRaises(TypeError):
			temporal.validate_datatype("arguments", "not a dict", dict)

	def test_passes_and_returns_value(self) -> None:
		self.assertEqual(temporal.validate_datatype("arguments", {"a": 1}, (dict, type(None))), {"a": 1})
		self.assertIsNone(temporal.validate_datatype("arguments", None, (dict, type(None))))

	def test_mandatory_refuses_none(self) -> None:
		with self.assertRaises(TypeError):
			temporal.validate_datatype("arguments", None, (dict, type(None)), mandatory=True)


if __name__ == "__main__":
	unittest.main()
