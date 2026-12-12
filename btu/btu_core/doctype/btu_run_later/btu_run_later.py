"""BTU Run Later DocType controller."""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import get_datetime

from btu import get_system_datetime_now
from btu.utils.datetime import make_datetime_naive
from btu.btu_core.form_options import validate_rq_queue_name


class BTURunLater(Document):
	"""Deferred task execution record with optional retry limits."""

	def validate(self) -> None:
		"""Validate deferred task configuration."""
		validate_rq_queue_name(self.redis_queue_name)

	def can_retry(self) -> bool:
		"""Return whether this deferred task may be attempted again."""
		if self.do_not_retry:
			return False
		if not self.retry_until:
			return True
		# Frappe stores Datetime fields as naive values in the site's time zone (and the field can
		# still be a string before a reload), while get_system_datetime_now() is timezone-aware.
		# Compare both as naive site-local datetimes; comparing naive with aware raises TypeError.
		retry_until = get_datetime(self.retry_until)
		if retry_until.tzinfo is not None:
			retry_until = make_datetime_naive(retry_until.astimezone(get_system_datetime_now().tzinfo))
		return retry_until > make_datetime_naive(get_system_datetime_now())
