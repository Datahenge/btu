"""Compatibility layer: BTU's date and time functions now live in btu.temporal.

Kept so existing imports (`from btu.utils.datetime import ...`, `from btu import ...`) still work.
New code should import from btu.temporal.
"""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# For license information, please see license.txt

from zoneinfo import ZoneInfo

from btu.temporal import (
	date_to_iso_string,
	dict_to_dateless_dict,
	get_system_datetime_now,
	iso_string_to_date,
	make_datetime_naive,
	site_now_naive,
	site_timezone,
	to_site_naive,
)


def get_system_timezone() -> ZoneInfo:
	"""Return the site time zone from System Settings.

	Returns a zoneinfo.ZoneInfo (in BTU 16.1 and earlier it returned a pytz zone). Same as
	btu.temporal.site_timezone().
	"""
	return site_timezone()


__all__ = [
	"date_to_iso_string",
	"dict_to_dateless_dict",
	"get_system_datetime_now",
	"get_system_timezone",
	"iso_string_to_date",
	"make_datetime_naive",
	"site_now_naive",
	"site_timezone",
	"to_site_naive",
]
