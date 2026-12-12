"""Date and time functions for BTU.

The functions BTU needs from Brian Pond's `temporal-lib` (0.1.2), copied here so BTU no longer depends
on that package and its six dependencies, then reviewed and tightened.

Rules for this module:

* **Inside BTU, datetimes are naive and site-local.** That's how Frappe stores and loads Datetime
  fields: a naive value, meaning wall-clock time in the time zone set in System Settings. Compare
  and subtract only naive site-local values. Comparing naive with aware raises TypeError, and that
  mistake caused several BTU bugs.
* **Change zones with `astimezone()`, never `replace(tzinfo=...)`.** `astimezone()` keeps the
  instant and changes the wall-clock time. `replace(tzinfo=...)` keeps the wall-clock time and
  *moves the instant*; with a pytz zone it even attaches the zone's historical LMT offset (about
  -7:53 for Los Angeles). This module uses `zoneinfo`, not pytz.
* **No silent defaults.** Missing or invalid input raises. Frappe's `get_datetime(None)` returns
  "now", its `getdate(None)` returns today, and its `get_system_timezone()` falls back to
  "Asia/Kolkata"; none of them are used here.
"""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# For license information, please see license.txt

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import frappe

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ----------------
# Site time zone and "now"
# ----------------


def site_timezone() -> ZoneInfo:
	"""Return the site's time zone, from System Settings.

	Raises ValueError if System Settings has no time zone. (Frappe's own get_system_timezone()
	silently falls back to "Asia/Kolkata" instead.)
	"""
	name = frappe.db.get_system_setting("time_zone")
	if not name:
		raise ValueError("Please configure a Time Zone under 'System Settings'.")
	return ZoneInfo(name)


def get_system_datetime_now() -> datetime:
	"""Return the current time as a timezone-*aware* datetime in the site's time zone.

	From temporal-lib's core.get_system_datetime_now(). Use it for display (it carries the zone
	abbreviation) and for converting to other zones. To compare with database values, use
	site_now_naive() instead.
	"""
	return datetime.now(UTC).astimezone(site_timezone())


def site_now_naive() -> datetime:
	"""Return the current time as a naive site-local datetime, the same form as Frappe's Datetime fields."""
	return make_datetime_naive(get_system_datetime_now())


# ----------------
# Naive and aware
# ----------------


def make_datetime_naive(any_datetime: datetime) -> datetime:
	"""Drop the time zone from an aware datetime that is already in the site's time zone.

	From temporal-lib's core.make_datetime_naive(), which was `replace(tzinfo=None)` with no checks.
	Dropping the zone keeps the wall-clock time, so it's only correct when the value is already in
	the site's zone. This version raises instead of quietly returning a wrong time:

	* TypeError if the value isn't a datetime, or is naive.
	* ValueError if its UTC offset differs from the site's at that instant. Use to_site_naive(),
	  which converts first.
	"""
	_require_datetime("any_datetime", any_datetime)
	if any_datetime.tzinfo is None:
		raise TypeError("make_datetime_naive() needs a timezone-aware datetime; this one is already naive.")
	site_offset = any_datetime.astimezone(site_timezone()).utcoffset()
	if any_datetime.utcoffset() != site_offset:
		raise ValueError(
			f"make_datetime_naive(): {any_datetime.isoformat()} isn't in the site's time zone "
			f"({site_timezone().key}). Use to_site_naive(), which converts it first."
		)
	return any_datetime.replace(tzinfo=None)


def to_site_naive(value: datetime | str) -> datetime:
	"""Return value as a naive site-local datetime, the form to compare with Frappe Datetime fields.

	* A naive datetime is taken to be site-local already (that's what Frappe stores), and returned.
	* An aware datetime is converted to the site's zone with astimezone() (same instant), then the
	  zone is dropped.
	* A string must be ISO 8601, as Frappe writes it ("2026-12-12 09:30:00", with or without
	  microseconds or an offset), and is then handled as above.

	Raises TypeError for any other type (including None and dates), and ValueError for an empty or
	invalid string. Frappe's get_datetime() would turn None into "now" and an invalid string into
	None.
	"""
	if isinstance(value, str):
		if not value.strip():
			raise ValueError("to_site_naive() was given an empty string.")
		try:
			value = datetime.fromisoformat(value.strip())
		except ValueError as ex:
			raise ValueError(f"'{value}' is not an ISO 8601 datetime string.") from ex
	_require_datetime("value", value)
	if value.tzinfo is None:
		return value
	return value.astimezone(site_timezone()).replace(tzinfo=None)


# ----------------
# ISO strings
# ----------------


def date_to_iso_string(any_date: date) -> str:
	"""Return a date as an ISO 8601 string, for example "2021-12-26".

	From temporal-lib's tlib_types.date_to_iso_string(). A datetime is refused (it is a subclass of
	date, so the original accepted it and silently dropped the time); call .date() first if that's
	what you mean.
	"""
	if isinstance(any_date, datetime) or not isinstance(any_date, date):
		raise TypeError(f"Argument should be of type 'datetime.date', not '{type(any_date).__name__}'.")
	return any_date.strftime("%Y-%m-%d")


def datetime_to_iso_string(any_datetime: datetime) -> str:
	"""Return a datetime as an ISO 8601 string with a space separator, the way Frappe writes them.

	From temporal-lib's tlib_types.datetime_to_iso_string(). An aware datetime keeps its offset in
	the string ("2026-12-12 09:30:00-08:00"); a naive one has none.
	"""
	_require_datetime("any_datetime", any_datetime)
	return any_datetime.isoformat(sep=" ")


def iso_string_to_date(value: str | date) -> date:
	"""Return a date from an ISO 8601 date string ("YYYY-MM-DD"), a date, or a datetime.

	From temporal-lib's tlib_types.datestr_to_date(), which returned None for an empty or invalid
	string, and returned a datetime unchanged when given one. This version always returns a date,
	and raises ValueError for an empty or invalid string, and TypeError for other types.
	"""
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	if not isinstance(value, str):
		raise TypeError(f"Expected a date or an ISO date string, not '{type(value).__name__}'.")
	text = value.strip()
	if not _ISO_DATE.match(text):
		raise ValueError(f"'{value}' is not an ISO 8601 date string (YYYY-MM-DD).")
	return date.fromisoformat(text)


def dict_to_dateless_dict(some_object: object) -> object:
	"""Recursively convert dates and datetimes in nested lists and dicts to ISO strings.

	Used before values are serialized (for example, into RQ job arguments).
	"""
	if isinstance(some_object, datetime):
		return datetime_to_iso_string(some_object)
	if isinstance(some_object, date):
		return date_to_iso_string(some_object)
	if isinstance(some_object, list):
		return [dict_to_dateless_dict(v) for v in some_object]
	if isinstance(some_object, dict):
		return {key: dict_to_dateless_dict(value) for key, value in some_object.items()}
	return some_object


# ----------------
# Arguments
# ----------------


def validate_datatype(
	argument_name: str,
	argument_value: object,
	expected_type: type | tuple[type, ...],
	mandatory: bool = False,
) -> object:
	"""Raise TypeError if argument_value isn't of expected_type; return it otherwise.

	From temporal-lib's tlib_types.validate_datatype(), which did nothing unless the environment
	variable TEMPORAL_TYPE_CHECKING was set. This version always checks. With mandatory=True, None
	is refused even when expected_type allows it.
	"""
	if mandatory and argument_value is None:
		raise TypeError(f"Argument '{argument_name}' is mandatory.")
	if not isinstance(argument_value, expected_type):
		names = (
			", ".join(t.__name__ for t in expected_type)
			if isinstance(expected_type, tuple)
			else expected_type.__name__
		)
		raise TypeError(
			f"Argument '{argument_name}' should be of type {names}, not '{type(argument_value).__name__}'."
		)
	return argument_value


def _require_datetime(argument_name: str, value: object) -> None:
	if not isinstance(value, datetime):
		raise TypeError(f"Argument '{argument_name}' should be a datetime, not '{type(value).__name__}'.")


__all__ = [
	"date_to_iso_string",
	"datetime_to_iso_string",
	"dict_to_dateless_dict",
	"get_system_datetime_now",
	"iso_string_to_date",
	"make_datetime_naive",
	"site_now_naive",
	"site_timezone",
	"to_site_naive",
	"validate_datatype",
]
