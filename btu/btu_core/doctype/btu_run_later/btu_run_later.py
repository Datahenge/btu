"""BTU Run Later DocType controller."""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# For license information, please see license.txt

from datetime import datetime, timedelta

from frappe.model.document import Document
from frappe.utils import get_datetime

from btu import get_system_datetime_now
from btu.btu_core.form_options import validate_rq_queue_name
from btu.utils.datetime import make_datetime_naive

# When Retry Until is blank, retry for this long after Hold Until, then give up (Abandoned).
DEFAULT_RETRY_WINDOW_HOURS = 24


class BTURunLater(Document):
	"""Deferred task execution record with optional retry limits."""

	def validate(self) -> None:
		"""Validate deferred task configuration."""
		validate_rq_queue_name(self.redis_queue_name)

	def can_retry(self) -> bool:
		"""Return whether this deferred task may be attempted again.

		Do not retry wins. Otherwise retry until Retry Until, or, when that's blank, until
		DEFAULT_RETRY_WINDOW_HOURS after Hold Until (or after the row was created).
		"""
		if self.do_not_retry:
			return False
		deadline = self.retry_deadline()
		if deadline is None:
			return True
		return deadline > make_datetime_naive(get_system_datetime_now())

	def retry_deadline(self) -> datetime | None:
		"""The naive, site-local datetime after which this row is no longer retried."""
		if self.retry_until:
			return _as_site_naive(self.retry_until)
		start = self.hold_until or self.creation
		if not start:
			return None
		return _as_site_naive(start) + timedelta(hours=DEFAULT_RETRY_WINDOW_HOURS)


def _as_site_naive(value: object) -> datetime:
	"""Convert a Frappe Datetime value (string, naive, or aware) to a naive site-local datetime.

	Frappe stores Datetime fields as naive values in the site's time zone, and a field can still be
	a string before the document is reloaded. get_system_datetime_now() is timezone-aware, and
	comparing naive with aware datetimes raises TypeError, so everything is compared naive.
	"""
	result = get_datetime(value)
	if result.tzinfo is not None:
		result = make_datetime_naive(result.astimezone(get_system_datetime_now().tzinfo))
	return result
