"""BTU Run Later DocType controller."""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# For license information, please see license.txt

from datetime import datetime, timedelta

from frappe.model.document import Document

from btu.btu_core.form_options import validate_rq_queue_name
from btu.temporal import site_now_naive, to_site_naive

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
		return deadline > site_now_naive()

	def retry_deadline(self) -> datetime | None:
		"""The naive, site-local datetime after which this row is no longer retried."""
		if self.retry_until:
			return to_site_naive(self.retry_until)
		start = self.hold_until or self.creation
		if not start:
			return None
		# A Datetime field can still be a string before the document is reloaded; to_site_naive()
		# handles strings, naive, and aware values, and compares cleanly with site_now_naive().
		return to_site_naive(start) + timedelta(hours=DEFAULT_RETRY_WINDOW_HOURS)
