"""A missing Default Email Account warns and skips email instead of failing."""

import unittest
from unittest.mock import patch

import frappe

from btu.btu_core import btu_email


class _Config(frappe._dict):
	pass


def _config(**values):
	return _Config(default_email_account=None, environment_name=None, email_body_is_html=0, **values)


class TestOptionalEmailAccount(unittest.TestCase):
	def test_emailer_skips_with_a_warning_and_sends_nothing(self):
		with (
			patch.object(frappe, "get_single", return_value=_config()),
			patch.object(frappe, "sendmail") as sendmail,
			patch.object(frappe, "logger") as logger,
			patch.object(btu_email, "print_both"),
		):
			sent = btu_email.Emailer(subject="Hi", body="Body", emailto_list="a@example.com").send()
		self.assertFalse(sent)
		sendmail.assert_not_called()
		logger.return_value.warning.assert_called_once()

	def test_saving_with_no_email_account_that_was_never_set_says_nothing(self):
		"""The missing-account warning is on the form (banner and beside the field); only *clearing* the account pops up."""
		from btu.btu_core.doctype.btu_configuration.btu_configuration import BTUConfiguration

		doc = BTUConfiguration.__new__(BTUConfiguration)
		doc.default_email_account = None
		doc.queue_name = "default"
		with (
			patch.object(frappe, "msgprint") as msgprint,
			patch.object(frappe, "throw") as throw,
			patch("btu.btu_core.doctype.btu_configuration.btu_configuration.validate_rq_queue_name"),
			patch.object(BTUConfiguration, "_validate_allowed_task_prefixes"),  # covered in test_task_policy
			patch("btu.btu_core.task_policy.site_config_policy", return_value=None),
			patch(
				"btu.btu_core.doctype.btu_configuration.btu_configuration._", side_effect=lambda text: text
			),
		):
			doc.validate()
		msgprint.assert_not_called()
		throw.assert_not_called()

	def test_the_missing_account_is_a_warning_with_a_banner_line_and_a_field_to_go_to(self):
		from btu.btu_core.doctype.btu_configuration.btu_configuration import _email_warnings

		doc = _config()
		warnings = _email_warnings(doc)
		self.assertEqual(len(warnings), 1)
		warning = warnings[0]
		self.assertEqual(warning["code"], "no_email_account")
		self.assertEqual(warning["severity"], "orange")
		self.assertEqual(warning["field"], "default_email_account_warning_html")
		self.assertEqual(warning["goto"], "default_email_account")
		self.assertIn("No Default Email Account is set", warning["short"])
		self.assertIn("will not send its notification emails", warning["short"])
		self.assertIn("Email tab", warning["short"])
		self.assertIn("here", warning["html"])

	def test_no_warning_when_there_is_an_account(self):
		from btu.btu_core.doctype.btu_configuration.btu_configuration import _email_warnings

		self.assertEqual(_email_warnings(_Config(default_email_account="Outgoing")), [])
