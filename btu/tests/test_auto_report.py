"""Tests for auto-report delivery target validation."""

import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from schema import SchemaError

from btu.btu_core.auto_report import DeliveryTarget


class TestDeliveryTargetSchema(unittest.TestCase):
	"""Tests for DeliveryTarget dictionary validation."""

	def _minimal_content(self) -> dict:
		return {
			"type": "tabular",
			"columns": [{"fieldname": "name", "label": "Name"}],
			"rows": [{"name": "TODO-1"}],
		}

	def test_valid_email_target(self) -> None:
		target = DeliveryTarget.init_from_dictionary(
			{
				"report_key": "ToDo",
				"report_content": self._minimal_content(),
				"target_type": "Email",
				"target_details": "reports@example.com",
				"report_format": "HTML",
			}
		)
		self.assertEqual(target.target_type, "Email")

	def test_invalid_target_type_rejected(self) -> None:
		with self.assertRaises(SchemaError):
			DeliveryTarget.init_from_dictionary(
				{
					"report_key": "ToDo",
					"report_content": self._minimal_content(),
					"target_type": "Fax",
					"target_details": "x",
					"report_format": "HTML",
				}
			)


AR = "btu.btu_core.auto_report"


def _target(target_type: str, target_details: str, report_format: str = "CSV", rows=None) -> DeliveryTarget:
	content = {
		"type": "tabular",
		"columns": [{"fieldname": "name", "label": "Name"}],
		"rows": [{"name": "TODO-1"}] if rows is None else rows,
	}
	return DeliveryTarget(
		report_key="ToDo",
		report_content=content,
		target_type=target_type,
		target_details=target_details,
		report_format=report_format,
	)


class TestFileTarget(unittest.TestCase):
	"""File targets save a private File in a File Manager folder."""

	def test_blank_folder_means_home(self) -> None:
		with patch(f"{AR}._folder_exists", return_value=True) as exists:
			target = _target("File", "")
		exists.assert_called_once_with("Home")
		self.assertEqual(target.file_folder(), "Home")

	def test_missing_folder_rejected(self) -> None:
		with patch(f"{AR}._folder_exists", return_value=False), patch(f"{AR}.frappe") as fake_frappe:
			fake_frappe.throw.side_effect = ValueError("no folder")
			with self.assertRaises(ValueError):
				_target("File", "Home/Nowhere")

	def test_save_inserts_private_file(self) -> None:
		with patch(f"{AR}._folder_exists", return_value=True):
			target = _target("File", "Home/Reports")
		with (
			patch.object(DeliveryTarget, "generate_output", return_value="Name\nTODO-1\n"),
			patch(f"{AR}.now_datetime", return_value=datetime(2026, 12, 12, 9, 30, 0)),
			patch(f"{AR}.frappe") as fake_frappe,
		):
			file_doc = MagicMock(file_url="/private/files/ToDo.csv")
			fake_frappe.get_doc.return_value = file_doc
			target.send()
		values = fake_frappe.get_doc.call_args.args[0]
		self.assertEqual(values["doctype"], "File")
		self.assertEqual(values["folder"], "Home/Reports")
		self.assertEqual(values["is_private"], 1)
		self.assertEqual(values["file_name"], "ToDo-20261212-093000.csv")
		file_doc.insert.assert_called_once()

	def test_empty_report_saves_nothing(self) -> None:
		with patch(f"{AR}._folder_exists", return_value=True):
			target = _target("File", "Home", rows=[])
		with patch(f"{AR}.frappe") as fake_frappe:
			target.send()
		fake_frappe.get_doc.assert_not_called()


class TestSlackTarget(unittest.TestCase):
	"""Slack targets post a summary through a Slack Webhook URL record."""

	SEND = "frappe.integrations.doctype.slack_webhook_url.slack_webhook_url.send_slack_message"

	def test_unknown_webhook_rejected(self) -> None:
		with patch(f"{AR}._slack_webhook_exists", return_value=False), patch(f"{AR}.frappe") as fake_frappe:
			fake_frappe.throw.side_effect = ValueError("no webhook")
			with self.assertRaises(ValueError):
				_target("Slack", "Ops channel")

	def _slack_target(self) -> DeliveryTarget:
		with patch(f"{AR}._slack_webhook_exists", return_value=True):
			return _target("Slack", "Ops channel", report_format="HTML")

	def test_posts_summary(self) -> None:
		target = self._slack_target()
		with (
			patch.object(DeliveryTarget, "generate_output", return_value="<table/>"),
			patch(self.SEND, return_value="success") as send,
			patch(f"{AR}.format_time", return_value="09:00"),
			patch(f"{AR}.global_date_format", return_value="12-12-2026"),
			patch(f"{AR}.now", return_value="2026-12-12 09:00:00"),
		):
			target.send()
		kwargs = send.call_args.kwargs
		self.assertEqual(kwargs["webhook_url"], "Ops channel")
		self.assertIn("1 row,", kwargs["message"])
		self.assertEqual((kwargs["reference_doctype"], kwargs["reference_name"]), ("Report", "ToDo"))

	def test_slack_error_raises(self) -> None:
		target = self._slack_target()
		with (
			patch.object(DeliveryTarget, "generate_output", return_value="<table/>"),
			patch(self.SEND, return_value="error"),
			patch(f"{AR}.format_time", return_value="09:00"),
			patch(f"{AR}.global_date_format", return_value="12-12-2026"),
			patch(f"{AR}.now", return_value="2026-12-12 09:00:00"),
			patch(f"{AR}.frappe") as fake_frappe,
		):
			fake_frappe.throw.side_effect = RuntimeError("slack failed")
			with self.assertRaises(RuntimeError):
				target.send()


class TestEmailAttachmentBody(unittest.TestCase):
	"""CSV and XLSX emails attach the report; the body must not be built from the attachment."""

	def test_csv_body_has_no_table_data(self) -> None:
		target = _target("Email", "reports@example.com", report_format="CSV")
		with (
			patch.object(DeliveryTarget, "generate_output", return_value="Name\nTODO-1\n"),
			patch(f"{AR}.get_html_table", return_value="<p>body</p>") as html,
			patch(f"{AR}.frappe") as fake_frappe,
		):
			target.send()
		html.assert_called_once_with("ToDo")
		sent = fake_frappe.sendmail.call_args.kwargs
		self.assertEqual(sent["attachments"][0]["fname"], "ToDo.csv")
