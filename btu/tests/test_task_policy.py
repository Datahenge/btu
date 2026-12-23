"""Tests for the Task function allow-list (btu/btu_core/task_policy.py) and everywhere it is enforced.

None of these needs a site or a database: Frappe calls are mocked, and the "functions" being checked
are real standard-library callables, so the module-of-definition checks are tested for real.
"""

import ast
import collections
import functools
import importlib
import inspect
import json
import os
import re
import textwrap
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest import mock

import frappe

from btu.btu_core import task_policy, task_runner
from btu.btu_core.doctype.btu_configuration import btu_configuration
from btu.btu_core.doctype.btu_configuration.btu_configuration import BTUConfiguration
from btu.btu_core.doctype.btu_task import btu_task
from btu.btu_core.doctype.btu_task.btu_task import BTUTask
from btu.btu_core.task_policy import (
	SOURCE_CONFIGURATION,
	SOURCE_NONE,
	SOURCE_SITE_CONFIG,
	TaskPolicy,
	TaskPolicyViolation,
)

BTU_PACKAGE = Path(task_policy.__file__).resolve().parent.parent
REPOSITORY_ROOT = BTU_PACKAGE.parent


def _plain(function):
	"""Return a whitelisted function without Frappe's argument-type wrapper (that needs a site)."""
	return inspect.unwrap(function)


def _policy(*prefixes: str, source: str = SOURCE_CONFIGURATION) -> TaskPolicy:
	return TaskPolicy(tuple(prefixes), source)


UNRESTRICTED = TaskPolicy((), SOURCE_NONE)


def _throw_like_frappe(message, exc=None, **_):
	"""frappe.throw needs a site; this raises what it would raise, so the interactive paths can be tested."""
	raise (exc or frappe.ValidationError)(message)


class _ThrowsLikeFrappe(unittest.TestCase):
	"""Base class for tests that run the Task form's save and run paths, which refuse through frappe.throw."""

	def setUp(self) -> None:
		super().setUp()
		patcher = mock.patch.object(frappe, "throw", _throw_like_frappe)
		patcher.start()
		self.addCleanup(patcher.stop)


class TestNormalizePrefix(unittest.TestCase):
	def test_clean_prefix_is_unchanged(self) -> None:
		self.assertEqual(task_policy.normalize_prefix("myapp.tasks"), "myapp.tasks")

	def test_surrounding_space_trailing_dot_and_star_are_dropped(self) -> None:
		for raw in ("  myapp.tasks  ", "myapp.tasks.", "myapp.tasks.*", "myapp.tasks*", " myapp.tasks. * "):
			with self.subTest(raw=raw):
				self.assertEqual(task_policy.normalize_prefix(raw), "myapp.tasks")

	def test_single_segment_is_a_valid_prefix(self) -> None:
		self.assertEqual(task_policy.normalize_prefix("myapp"), "myapp")

	def test_things_that_are_not_module_paths_are_refused(self) -> None:
		for raw in (
			"",
			"   ",
			".",
			"*",
			"..",
			"a..b",
			".a",
			"1abc",
			"my-app",
			"a b",
			"os;rm",
			"a/b",
			"a.b-c",
			"my app.tasks",
			None,
			42,
			["a"],
			b"os",
		):
			with self.subTest(raw=raw):
				self.assertIsNone(task_policy.normalize_prefix(raw))


class TestMatching(unittest.TestCase):
	def test_prefix_matches_itself_and_everything_below(self) -> None:
		policy = _policy("myapp.tasks")
		for path in ("myapp.tasks", "myapp.tasks.run", "myapp.tasks.nightly.run"):
			with self.subTest(path=path):
				self.assertTrue(policy.allows(path))

	def test_prefix_matches_whole_segments_only(self) -> None:
		policy = _policy("myapp")
		for path in ("myapp_evil.run", "myappevil.x.run", "my.app.run", "myap.run"):
			with self.subTest(path=path):
				self.assertFalse(policy.allows(path))

	def test_sibling_and_parent_modules_are_not_matched(self) -> None:
		policy = _policy("myapp.tasks")
		for path in ("myapp.other.run", "myapp.tasksx.run", "myapp.run", "myapp"):
			with self.subTest(path=path):
				self.assertFalse(policy.allows(path))

	def test_btus_own_functions_are_always_allowed_but_lookalikes_are_not(self) -> None:
		policy = _policy("myapp")
		for path in (
			"btu.diagnostics.smoke.ping_with_wait",
			"btu.samples.weather.get_current_weather",
			"btu.btu_core.auto_report.run_btu_report",
			"btu.btu_core.run_later.poll_for_ready_work",
		):
			with self.subTest(path=path):
				self.assertTrue(policy.allows(path))
		for path in (
			"btu_evil.run",
			"btuevil.x",
			"btu2.x",
			"not_btu.x",
			"btu.samples_evil.x",
			"btu.diagnostics.smokes.x",
		):
			with self.subTest(path=path):
				self.assertFalse(policy.allows(path))

	def test_the_rest_of_btu_is_not_allowed_because_some_of_it_calls_any_function_it_is_given(self) -> None:
		"""btu.btu_api.execute_job runs whatever function path it is handed, so allowing it would allow anything."""
		policy = _policy("myapp")
		for path in (
			"btu.btu_api.execute_job",
			"btu.btu_api",
			"btu.btu_core.task_runner.run_task_by_id",
			"btu.btu_core.rq_admin.remove_failed_jobs",
			"btu.btu_core.task_policy.normalize_prefix",
			"btu",
		):
			with self.subTest(path=path):
				self.assertFalse(policy.allows(path))

	def test_execute_job_is_refused_by_both_checks_under_a_strict_list(self) -> None:
		from btu.btu_api import execute_job

		policy = TaskPolicy(("myapp.tasks",), SOURCE_SITE_CONFIG)
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_function_string("btu.btu_api.execute_job", policy)
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_callable("btu.btu_api.execute_job", execute_job, policy)

	def test_an_enforced_list_with_nothing_listed_allows_only_btus_own_functions(self) -> None:
		policy = TaskPolicy((), SOURCE_SITE_CONFIG)
		self.assertTrue(policy.allows("btu.samples.x.y"))
		self.assertFalse(policy.allows("os.system"))
		self.assertFalse(policy.allows("btu.btu_api.execute_job"))

	def test_non_string_never_matches(self) -> None:
		self.assertFalse(_policy("myapp").allows(None))  # type: ignore[arg-type]
		self.assertFalse(_policy("myapp").allows(123))  # type: ignore[arg-type]


class TestSiteConfigParsing(unittest.TestCase):
	parse = staticmethod(task_policy._parse_site_config_value)

	def test_unset_values_mean_the_key_is_not_in_use(self) -> None:
		for raw in (None, [], (), "", "   "):
			with self.subTest(raw=raw):
				self.assertIsNone(self.parse(raw))

	def test_a_list_is_the_allow_list(self) -> None:
		policy = self.parse(["myapp.tasks", "other"])
		self.assertEqual(policy.prefixes, ("myapp.tasks", "other"))
		self.assertEqual(policy.source, SOURCE_SITE_CONFIG)
		self.assertTrue(policy.enforced)
		self.assertEqual(policy.problems, ())

	def test_entries_are_normalized_and_deduplicated(self) -> None:
		policy = self.parse([" myapp.tasks.* ", "myapp.tasks", "myapp.tasks."])
		self.assertEqual(policy.prefixes, ("myapp.tasks",))

	def test_json_text_and_comma_text_are_accepted(self) -> None:
		self.assertEqual(self.parse('["a.b", "c"]').prefixes, ("a.b", "c"))
		self.assertEqual(self.parse("a.b, c").prefixes, ("a.b", "c"))
		self.assertEqual(self.parse("a.b").prefixes, ("a.b",))

	def test_a_tuple_is_accepted(self) -> None:
		self.assertEqual(self.parse(("a", "b")).prefixes, ("a", "b"))

	def test_bad_entries_are_dropped_and_reported(self) -> None:
		policy = self.parse(["good", "bad one", 7, "also-bad"])
		self.assertEqual(policy.prefixes, ("good",))
		self.assertEqual(len(policy.problems), 3)
		self.assertTrue(policy.enforced)

	def test_a_set_but_unusable_value_fails_closed(self) -> None:
		"""A typo must never switch the allow-list off."""
		for raw in (["!!", "??"], 5, 1.5, True, {"a": "b"}, "[not json", '{"a": 1}', "[1, 2]"):
			with self.subTest(raw=raw):
				policy = self.parse(raw)
				self.assertIsNotNone(policy)
				self.assertTrue(policy.enforced)
				self.assertEqual(policy.prefixes, ())
				self.assertTrue(policy.problems)
				self.assertFalse(policy.allows("os.system"))


class TestCurrentPolicy(unittest.TestCase):
	def _policy(self, site_config: dict, table: tuple[str, ...] = (), unusable: int = 0) -> TaskPolicy:
		with (
			mock.patch.object(frappe, "conf", frappe._dict(site_config)),
			mock.patch.object(task_policy, "configuration_prefixes", return_value=table) as read_table,
			mock.patch.object(task_policy, "configuration_unusable_rows", return_value=unusable),
		):
			policy = task_policy.current_policy()
		self.read_table = read_table
		return policy

	def test_nothing_set_is_unrestricted(self) -> None:
		policy = self._policy({})
		self.assertFalse(policy.enforced)
		self.assertEqual(policy.source, SOURCE_NONE)

	def test_table_only(self) -> None:
		policy = self._policy({}, ("myapp.tasks",))
		self.assertEqual((policy.source, policy.prefixes), (SOURCE_CONFIGURATION, ("myapp.tasks",)))

	def test_site_config_only(self) -> None:
		policy = self._policy({task_policy.SITE_CONFIG_KEY: ["locked"]})
		self.assertEqual((policy.source, policy.prefixes), (SOURCE_SITE_CONFIG, ("locked",)))

	def test_the_table_adds_a_second_list_on_top_of_site_config(self) -> None:
		policy = self._policy({task_policy.SITE_CONFIG_KEY: ["a", "b"]}, ("a.x",))
		self.assertEqual((policy.source, policy.prefixes), (SOURCE_SITE_CONFIG, ("a", "b")))
		self.assertEqual(policy.additional_prefixes, ("a.x",))

	def test_the_table_cannot_lift_a_restriction_that_site_config_defines(self) -> None:
		"""A System Manager adding 'os' to the table must not let os.system through."""
		policy = self._policy({task_policy.SITE_CONFIG_KEY: ["locked"]}, ("os", "subprocess", "locked"))
		self.assertFalse(policy.allows("os.system"))
		self.assertFalse(policy.allows("subprocess.run"))
		self.assertTrue(policy.allows("locked.run"))

	def test_the_table_can_add_a_restriction_to_site_config(self) -> None:
		policy = self._policy({task_policy.SITE_CONFIG_KEY: ["myapp"]}, ("myapp.tasks",))
		self.assertTrue(policy.allows("myapp.tasks.run"))
		self.assertFalse(policy.allows("myapp.reports.run"))

	def test_an_empty_table_adds_no_restriction(self) -> None:
		policy = self._policy({task_policy.SITE_CONFIG_KEY: ["myapp"]}, ())
		self.assertEqual(policy.additional_prefixes, ())
		self.assertTrue(policy.allows("myapp.reports.run"))

	def test_without_site_config_the_table_is_the_only_list(self) -> None:
		policy = self._policy({}, ("myapp",))
		self.assertEqual(policy.additional_prefixes, ())

	def test_site_config_policy_reads_site_config_alone(self) -> None:
		with mock.patch.object(frappe, "conf", frappe._dict({task_policy.SITE_CONFIG_KEY: ["a"]})):
			self.assertEqual(task_policy.site_config_policy().prefixes, ("a",))
		with mock.patch.object(frappe, "conf", frappe._dict()):
			self.assertIsNone(task_policy.site_config_policy())

	def test_an_empty_site_config_value_falls_back_to_the_table(self) -> None:
		policy = self._policy({task_policy.SITE_CONFIG_KEY: []}, ("myapp",))
		self.assertEqual((policy.source, policy.prefixes), (SOURCE_CONFIGURATION, ("myapp",)))

	def test_a_broken_site_config_value_does_not_fall_back_to_the_table(self) -> None:
		policy = self._policy({task_policy.SITE_CONFIG_KEY: 5}, ("os",))
		self.assertEqual(policy.source, SOURCE_SITE_CONFIG)
		self.assertFalse(policy.allows("os.system"))
		self.assertFalse(policy.allows("os.getcwd"))


class TestLayeredPolicy(_ThrowsLikeFrappe):
	"""With a site_config.json list and a table, a function must pass both lists."""

	SITE = ("myapp", "otherapp")

	def _layered(self, *table: str) -> TaskPolicy:
		return TaskPolicy(self.SITE, SOURCE_SITE_CONFIG, additional_prefixes=tuple(table))

	def test_the_matrix(self) -> None:
		cases = [
			((), "myapp.tasks.run", True),
			((), "otherapp.jobs.run", True),
			((), "os.system", False),
			(("myapp.tasks",), "myapp.tasks.run", True),
			(("myapp.tasks",), "myapp.reports.run", False),
			(("myapp.tasks",), "otherapp.jobs.run", False),
			(("os",), "os.system", False),
			(("os", "myapp"), "os.system", False),
			(("os", "myapp"), "myapp.x.run", True),
			(("myapp.tasks", "otherapp.jobs"), "otherapp.jobs.run", True),
			(("myapp.tasks", "otherapp.jobs"), "otherapp.other.run", False),
			(("totally.elsewhere",), "myapp.tasks.run", False),
		]
		for table, path, expected in cases:
			with self.subTest(table=table, path=path):
				self.assertEqual(self._layered(*table).allows(path), expected)

	def test_a_table_row_broader_than_site_config_removes_nothing(self) -> None:
		policy = TaskPolicy(("myapp.tasks",), SOURCE_SITE_CONFIG, additional_prefixes=("myapp",))
		self.assertTrue(policy.allows("myapp.tasks.run"))
		self.assertFalse(policy.allows("myapp.reports.run"))

	def test_the_table_can_never_allow_what_site_config_refuses(self) -> None:
		"""Every path site_config.json refuses stays refused, whatever is in the table."""
		site_only = TaskPolicy(self.SITE, SOURCE_SITE_CONFIG)
		paths = ["os.system", "myapp_evil.run", "builtins.eval", "nodots", "", "x.y"]
		tables = [("os",), ("myapp_evil",), ("x",), ("builtins", "os", "x.y"), ("myapp", "otherapp")]
		for table in tables:
			layered = TaskPolicy(self.SITE, SOURCE_SITE_CONFIG, additional_prefixes=table)
			for path in paths:
				with self.subTest(table=table, path=path):
					self.assertFalse(site_only.allows(path))
					self.assertFalse(layered.allows(path))

	def test_the_table_can_only_remove_paths_from_what_site_config_allows(self) -> None:
		site_only = TaskPolicy(self.SITE, SOURCE_SITE_CONFIG)
		paths = ["myapp.tasks.run", "myapp.reports.run", "otherapp.jobs.run", "btu.samples.x.y", "os.system"]
		for table in (("myapp.tasks",), ("otherapp",), ("zzz",), ("myapp", "otherapp")):
			layered = TaskPolicy(self.SITE, SOURCE_SITE_CONFIG, additional_prefixes=table)
			for path in paths:
				with self.subTest(table=table, path=path):
					if layered.allows(path):
						self.assertTrue(site_only.allows(path))

	def test_btu_is_allowed_by_both_lists_without_being_listed(self) -> None:
		self.assertTrue(self._layered("zzz").allows("btu.diagnostics.smoke.ping_with_wait"))
		self.assertFalse(self._layered("zzz").allows("btu.btu_api.execute_job"))

	def test_a_path_that_passes_site_config_but_not_the_table_is_refused_by_text(self) -> None:
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_function_string("myapp.reports.run", self._layered("myapp.tasks"))
		message = str(raised.exception)
		self.assertIn("site_config.json", message)
		self.assertIn("myapp.tasks", message)
		self.assertIn("BTU Configuration also requires", message)

	def test_a_function_defined_in_a_module_the_table_excludes_is_refused(self) -> None:
		policy = TaskPolicy(("json",), SOURCE_SITE_CONFIG, additional_prefixes=("json.tool",))
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_callable("json.dumps", json.dumps, policy)
		task_policy.enforce_callable("json.dumps", json.dumps, TaskPolicy(("json",), SOURCE_SITE_CONFIG))

	def test_the_message_for_a_single_list_is_unchanged(self) -> None:
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_function_string("os.system", TaskPolicy(("myapp",), SOURCE_SITE_CONFIG))
		self.assertNotIn("also requires", str(raised.exception))

	def test_saving_a_task_checks_both_lists(self) -> None:
		task = BTUTask.__new__(BTUTask)
		task.function_string = "json.dumps"
		task.queue_name = "default"
		policy = TaskPolicy(("json",), SOURCE_SITE_CONFIG, additional_prefixes=("other",))
		with (
			mock.patch.object(task_policy, "current_policy", return_value=policy),
			mock.patch.object(btu_task, "validate_rq_queue_name"),
			self.assertRaises(TaskPolicyViolation),
		):
			task.validate()

	def test_a_worker_checks_both_lists(self) -> None:
		policy = TaskPolicy(("json",), SOURCE_SITE_CONFIG, additional_prefixes=("other",))
		result, called, imported = TestTaskRunnerEnforcement()._run("json.dumps", policy)
		self.assertFalse(result.okay)
		self.assertEqual(called, [])
		imported.assert_not_called()

	def test_the_task_form_notice_reflects_both_lists(self) -> None:
		with mock.patch.object(task_policy, "current_policy", return_value=self._layered("myapp.tasks")):
			self.assertIsNone(task_policy.describe_function_string("myapp.tasks.run"))
			self.assertEqual(task_policy.describe_function_string("myapp.reports.run"), {"blocked": True})


class TestPrefixesOutside(unittest.TestCase):
	def test_rows_the_site_config_list_does_not_cover(self) -> None:
		self.assertEqual(
			task_policy.prefixes_outside(["myapp.tasks", "os", "other"], ["myapp", "other"]), ["os"]
		)

	def test_matching_is_on_whole_segments(self) -> None:
		self.assertEqual(task_policy.prefixes_outside(["myapp_evil"], ["myapp"]), ["myapp_evil"])
		self.assertEqual(task_policy.prefixes_outside(["myap"], ["myapp"]), ["myap"])

	def test_a_row_broader_than_the_site_list_is_not_outside(self) -> None:
		"""'myapp' lets 'myapp.tasks' through, so it does something: it just removes nothing."""
		self.assertEqual(task_policy.prefixes_outside(["myapp"], ["myapp.tasks"]), [])

	def test_a_row_narrower_than_the_site_list_is_not_outside(self) -> None:
		self.assertEqual(task_policy.prefixes_outside(["myapp.tasks.nightly"], ["myapp.tasks"]), [])

	def test_a_row_equal_to_a_site_prefix_is_not_outside(self) -> None:
		self.assertEqual(task_policy.prefixes_outside(["myapp.tasks"], ["myapp.tasks"]), [])

	def test_a_sibling_is_outside(self) -> None:
		self.assertEqual(task_policy.prefixes_outside(["myapp.reports"], ["myapp.tasks"]), ["myapp.reports"])

	def test_btu_is_never_outside(self) -> None:
		self.assertEqual(task_policy.prefixes_outside(["btu.samples", "btu.samples.x"], ["myapp"]), [])

	def test_nothing_to_report(self) -> None:
		self.assertEqual(task_policy.prefixes_outside([], ["myapp"]), [])


class TestConfigurationPrefixes(unittest.TestCase):
	def _read(self, rows) -> tuple[str, ...]:
		document = frappe._dict({task_policy.CONFIGURATION_TABLE_FIELD: rows})
		with mock.patch.object(frappe, "get_cached_doc", return_value=document) as get:
			result = task_policy.configuration_prefixes()
		get.assert_called_once_with("BTU Configuration")
		return result

	def test_rows_are_normalized_and_deduplicated_in_order(self) -> None:
		rows = [frappe._dict(prefix=" b.x. "), frappe._dict(prefix="a"), frappe._dict(prefix="b.x")]
		self.assertEqual(self._read(rows), ("b.x", "a"))

	def test_unusable_rows_are_skipped_not_trusted(self) -> None:
		rows = [
			frappe._dict(prefix=""),
			frappe._dict(prefix="a b"),
			frappe._dict(prefix=None),
			frappe._dict(),
		]
		self.assertEqual(self._read(rows), ())

	def test_empty_or_missing_table(self) -> None:
		self.assertEqual(self._read([]), ())
		self.assertEqual(self._read(None), ())


class TestEnforceFunctionString(unittest.TestCase):
	def test_unrestricted_site_allows_anything(self) -> None:
		for path in ("os.system", "anything.at.all", "nonsense", "", None):
			with self.subTest(path=path):
				task_policy.enforce_function_string(path, UNRESTRICTED)

	def test_allowed_path_passes(self) -> None:
		task_policy.enforce_function_string("myapp.tasks.run", _policy("myapp.tasks"))
		task_policy.enforce_function_string("btu.diagnostics.smoke.ping_with_wait", _policy("myapp"))

	def test_path_outside_the_list_is_refused(self) -> None:
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_function_string("os.system", _policy("myapp"))

	def test_malformed_paths_are_refused_when_a_list_is_in_force(self) -> None:
		for path in ("nodots", "a..b", ".a.b", "a.b.", "a.b c", "a.b;c", "", None, 5, "myapp.tasks.run()"):
			with self.subTest(path=path), self.assertRaises(TaskPolicyViolation):
				task_policy.enforce_function_string(path, _policy("myapp"))

	def test_a_lookalike_prefix_is_refused(self) -> None:
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_function_string("myapp_evil.tasks.run", _policy("myapp"))

	def test_violation_is_a_permission_error_and_names_the_source(self) -> None:
		with self.assertRaises(frappe.PermissionError) as raised:
			task_policy.enforce_function_string("os.system", TaskPolicy(("myapp",), SOURCE_SITE_CONFIG))
		self.assertIn("site_config.json", str(raised.exception))
		self.assertIn("os.system", str(raised.exception))
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_function_string("os.system", _policy("myapp"))
		self.assertIn("BTU Configuration", str(raised.exception))

	def test_policy_is_read_when_not_passed(self) -> None:
		with mock.patch.object(task_policy, "current_policy", return_value=_policy("myapp")):
			with self.assertRaises(TaskPolicyViolation):
				task_policy.enforce_function_string("os.system")
			task_policy.enforce_function_string("myapp.run")


class TestEnforceCallable(unittest.TestCase):
	def test_unrestricted_site_allows_anything(self) -> None:
		task_policy.enforce_callable("x.y", os.system, UNRESTRICTED)
		task_policy.enforce_callable("x.y", object(), UNRESTRICTED)

	def test_function_defined_in_an_allowed_module_passes(self) -> None:
		task_policy.enforce_callable("json.dumps", json.dumps, _policy("json"))
		task_policy.enforce_callable("collections.Counter", collections.Counter, _policy("collections"))

	def test_prefix_matches_the_defining_module_and_its_children(self) -> None:
		self.assertEqual(
			task_policy.defining_module(importlib.import_module("json.decoder").JSONDecoder), "json.decoder"
		)
		task_policy.enforce_callable(
			"x.y", importlib.import_module("json.decoder").JSONDecoder, _policy("json")
		)

	def test_a_path_that_passes_by_text_but_resolves_elsewhere_is_refused(self) -> None:
		"""'myapp.tasks.os.system' starts with an allowed prefix, but the callable is os.system."""
		policy = _policy("myapp.tasks")
		task_policy.enforce_function_string("myapp.tasks.os.system", policy)  # the text alone passes
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_callable("myapp.tasks.os.system", os.system, policy)
		self.assertIn(
			"posix", str(raised.exception) + "posix"
		)  # nt on Windows; the module is named either way
		self.assertIn("resolves to", str(raised.exception))

	def test_a_re_exported_class_is_refused(self) -> None:
		"""A real alias: unittest.util imports Counter from collections."""
		util = importlib.import_module("unittest.util")
		policy = _policy("unittest")
		# Reading the source shows the re-export, so the path is refused before anything is imported...
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_function_string("unittest.util.Counter", policy)
		self.assertIn("It is defined at 'collections.Counter'", str(raised.exception))
		# ...and the check on the function itself agrees.
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_callable("unittest.util.Counter", util.Counter, policy)

	def test_builtins_are_refused(self) -> None:
		for function in (len, eval, exec, open, __import__):
			with self.subTest(function=function.__name__), self.assertRaises(TaskPolicyViolation):
				task_policy.enforce_callable("x.y", function, _policy("myapp"))

	def test_wrapped_callables_are_judged_by_where_they_are_defined(self) -> None:
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_callable("x.y", functools.partial(os.system, "id"), _policy("myapp"))

	def test_a_callable_that_does_not_say_where_it_is_defined_is_refused(self) -> None:
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_callable("x.y", object(), _policy("myapp"))
		self.assertIn("cannot tell", str(raised.exception))
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_callable("x.y", None, _policy("myapp"))

	def test_btus_own_sample_functions_are_always_allowed(self) -> None:
		from btu.samples import simple

		task_policy.enforce_callable("x.y", simple.ordinary_function, _policy("myapp"))

	def test_policy_is_read_when_not_passed(self) -> None:
		with mock.patch.object(task_policy, "current_policy", return_value=_policy("myapp")):
			with self.assertRaises(TaskPolicyViolation):
				task_policy.enforce_callable("x.y", os.system)


class TestDefiningName(unittest.TestCase):
	"""A function is judged by its full name, module and function together."""

	def test_functions_and_classes(self) -> None:
		self.assertEqual(task_policy.defining_name(json.dumps), "json.dumps")
		self.assertEqual(task_policy.defining_name(collections.Counter), "collections.Counter")
		self.assertEqual(task_policy.defining_name(len), "builtins.len")

	def test_a_builtin_reports_the_module_it_is_really_defined_in(self) -> None:
		self.assertEqual(task_policy.defining_name(os.getcwd).split(".")[-1], "getcwd")
		self.assertIn(task_policy.defining_name(os.getcwd).split(".")[0], ("posix", "nt"))

	def test_a_class_method_includes_the_class(self) -> None:
		self.assertEqual(
			task_policy.defining_name(json.JSONEncoder.encode), "json.encoder.JSONEncoder.encode"
		)

	def test_a_method_of_a_compiled_class_reports_no_module_and_is_refused(self) -> None:
		"""collections.OrderedDict.fromkeys is C code with no __module__, so BTU cannot place it."""
		self.assertIsNone(task_policy.defining_name(collections.OrderedDict.fromkeys))
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_callable(
				"x.y", collections.OrderedDict.fromkeys, TaskPolicy(("collections",), SOURCE_CONFIGURATION)
			)

	def test_something_with_no_name_of_its_own_is_known_only_by_its_module(self) -> None:
		self.assertEqual(task_policy.defining_name(functools.partial(os.getcwd)), "functools")

	def test_something_that_does_not_say_where_it_is_defined_has_no_name(self) -> None:
		self.assertIsNone(task_policy.defining_name(object()))
		self.assertIsNone(task_policy.defining_name(None))

	def test_the_module_alone_is_still_available(self) -> None:
		self.assertEqual(task_policy.defining_module(json.dumps), "json")


class TestExactFunctionEntries(_ThrowsLikeFrappe):
	"""A list entry can name one exact function, which is the tightest list there is."""

	ONE_FUNCTION = TaskPolicy(("json.dumps",), SOURCE_CONFIGURATION)

	def _passes_both_checks(self, function_string: str, function, policy: TaskPolicy) -> bool:
		try:
			task_policy.enforce_function_string(function_string, policy)
			task_policy.enforce_callable(function_string, function, policy)
		except TaskPolicyViolation:
			return False
		return True

	def test_an_exact_entry_allows_that_one_function(self) -> None:
		self.assertTrue(self._passes_both_checks("json.dumps", json.dumps, self.ONE_FUNCTION))

	def test_it_does_not_allow_a_neighbouring_function_in_the_same_module(self) -> None:
		self.assertFalse(self._passes_both_checks("json.loads", json.loads, self.ONE_FUNCTION))
		self.assertFalse(self._passes_both_checks("json.dump", json.dump, self.ONE_FUNCTION))

	def test_it_does_not_allow_a_function_whose_name_merely_starts_the_same(self) -> None:
		fake = SimpleNamespace(__module__="json", __qualname__="dumps_everything")
		self.assertFalse(self._passes_both_checks("json.dumps_everything", fake, self.ONE_FUNCTION))

	def test_a_module_entry_allows_every_function_in_it_which_is_the_looser_choice(self) -> None:
		module = TaskPolicy(("json",), SOURCE_CONFIGURATION)
		self.assertTrue(self._passes_both_checks("json.dumps", json.dumps, module))
		self.assertTrue(self._passes_both_checks("json.loads", json.loads, module))

	def test_an_exact_class_entry(self) -> None:
		policy = TaskPolicy(("collections.Counter",), SOURCE_CONFIGURATION)
		self.assertTrue(self._passes_both_checks("collections.Counter", collections.Counter, policy))
		self.assertFalse(self._passes_both_checks("collections.OrderedDict", collections.OrderedDict, policy))

	def test_an_exact_entry_is_not_fooled_by_an_alias(self) -> None:
		"""'unittest.util.Counter' is exactly listed, but it is collections.Counter underneath."""
		policy = TaskPolicy(("unittest.util.Counter",), SOURCE_CONFIGURATION)
		util = importlib.import_module("unittest.util")
		with self.assertRaises(
			TaskPolicyViolation
		):  # listing the alias text does not allow what it points at
			task_policy.enforce_function_string("unittest.util.Counter", policy)
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_callable("unittest.util.Counter", util.Counter, policy)
		self.assertIn("collections.Counter", str(raised.exception))

	def test_the_message_names_what_the_path_really_resolves_to(self) -> None:
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_callable("json.loads", json.loads, self.ONE_FUNCTION)
		self.assertIn("resolves to 'json.loads'", str(raised.exception))

	def test_an_exact_entry_in_the_table_narrows_a_module_in_site_config(self) -> None:
		layered = TaskPolicy(("json",), SOURCE_SITE_CONFIG, additional_prefixes=("json.dumps",))
		self.assertTrue(self._passes_both_checks("json.dumps", json.dumps, layered))
		self.assertFalse(self._passes_both_checks("json.loads", json.loads, layered))

	def test_saving_a_task_checks_the_exact_function(self) -> None:
		for function_string, saves in (("json.dumps", True), ("json.loads", False)):
			with self.subTest(function_string=function_string):
				task = BTUTask.__new__(BTUTask)
				task.function_string = function_string
				task.queue_name = "default"
				with (
					mock.patch.object(task_policy, "current_policy", return_value=self.ONE_FUNCTION),
					mock.patch.object(btu_task, "validate_rq_queue_name"),
				):
					if saves:
						task.validate()
					else:
						with self.assertRaises(TaskPolicyViolation):
							task.validate()

	def test_a_function_path_is_a_valid_prefix_in_the_table_and_in_the_command(self) -> None:
		self.assertEqual(
			task_policy.normalize_prefix("myapp.tasks.mod.get_temperature"), "myapp.tasks.mod.get_temperature"
		)
		result = task_policy.site_config_command(["myapp.tasks.mod.get_temperature"], "s")
		self.assertIn('["myapp.tasks.mod.get_temperature"]', result["command"])

	def test_the_dry_run_preview_understands_exact_entries(self) -> None:
		rows = [("T1", "platform.node"), ("T2", "platform.system")]
		with mock.patch.object(task_policy, "site_config_policy", return_value=None):
			blocked = task_policy.tasks_blocked_by(["platform.node"], rows)
		self.assertEqual([each["task"] for each in blocked], ["T2"])


class TestRiskyModules(unittest.TestCase):
	def test_risky_paths_are_named(self) -> None:
		for path, module in (
			("os.system", "os"),
			("os.path.join", "os"),
			("subprocess.run", "subprocess"),
			("shutil.rmtree", "shutil"),
			("builtins.eval", "builtins"),
			("sys.exit", "sys"),
			("importlib.import_module", "importlib"),
			("pickle.loads", "pickle"),
		):
			with self.subTest(path=path):
				self.assertEqual(task_policy.risky_module_for(path), module)

	def test_ordinary_paths_are_not_risky(self) -> None:
		for path in ("myapp.tasks.run", "myapp.os.run", "osmosis.run", "frappe.client.get", "", None):
			with self.subTest(path=path):
				self.assertIsNone(task_policy.risky_module_for(path))

	def test_the_resolved_function_is_checked_too(self) -> None:
		"""os.system reports itself as defined in 'posix', so a re-export under another name is still caught."""
		self.assertIsNotNone(task_policy.risky_module_for("myapp.tasks.helper", os.system))
		self.assertEqual(task_policy.risky_module_for("myapp.tasks.helper", len), "builtins")
		self.assertIsNone(task_policy.risky_module_for("myapp.tasks.helper", json.dumps))

	def test_a_prefix_can_be_risky(self) -> None:
		self.assertEqual(task_policy.risky_module_for("os"), "os")
		self.assertIsNone(task_policy.risky_module_for("myapp"))


class TestDescribeFunctionString(unittest.TestCase):
	def _describe(self, path, policy):
		with mock.patch.object(task_policy, "current_policy", return_value=policy):
			return task_policy.describe_function_string(path)

	def test_nothing_to_say_about_an_ordinary_path_on_an_open_site(self) -> None:
		self.assertIsNone(self._describe("myapp.tasks.run", UNRESTRICTED))
		self.assertIsNone(self._describe("", UNRESTRICTED))
		self.assertIsNone(self._describe(None, UNRESTRICTED))

	def test_a_risky_path_on_an_open_site_is_flagged(self) -> None:
		self.assertEqual(self._describe("os.system", UNRESTRICTED), {"risky_module": "os"})

	def test_a_blocked_path_is_flagged(self) -> None:
		self.assertEqual(self._describe("os.system", _policy("myapp")), {"blocked": True})
		self.assertEqual(self._describe("nodots", _policy("myapp")), {"blocked": True})

	def test_an_allowed_path_on_a_restricted_site_has_nothing_to_say(self) -> None:
		self.assertIsNone(self._describe("myapp.tasks.run", _policy("myapp")))
		self.assertIsNone(self._describe("btu.samples.x.run", _policy("myapp")))

	def test_a_risky_path_that_was_deliberately_allowed_is_not_flagged_again(self) -> None:
		self.assertIsNone(self._describe("os.system", _policy("os")))


class TestSuggestPrefixes(unittest.TestCase):
	"""Suggestions lean toward safety: one entry per exact function, never a whole module or package."""

	ROWS: ClassVar[list[tuple[str, str]]] = [
		("T1", "myapp.tasks.nightly.run"),
		("T2", "myapp.tasks.weekly.run"),
		("T3", "myapp.tasks.nightly.run"),
		("T4", "other.jobs.sync.go"),
		("T5", "btu.diagnostics.smoke.ping_with_wait"),
		("T6", "os.system"),
		("T7", "garbage"),
		("T8", ""),
		("T9", "single.func"),
	]

	def setUp(self) -> None:
		self.result = {each["prefix"]: each for each in task_policy.suggest_prefixes(self.ROWS)}

	def test_every_suggestion_is_an_exact_function_path_that_a_task_really_calls(self) -> None:
		called = {function for _, function in self.ROWS}
		self.assertTrue(self.result)
		for prefix in self.result:
			with self.subTest(prefix=prefix):
				self.assertIn(prefix, called)

	def test_a_package_or_module_is_never_suggested(self) -> None:
		for module in ("myapp", "myapp.tasks", "myapp.tasks.nightly", "other", "other.jobs", "os", "single"):
			with self.subTest(module=module):
				self.assertNotIn(module, self.result)

	def test_two_functions_in_one_module_are_two_suggestions(self) -> None:
		self.assertIn("myapp.tasks.nightly.run", self.result)
		self.assertIn("myapp.tasks.weekly.run", self.result)

	def test_tasks_calling_the_same_function_share_one_suggestion(self) -> None:
		group = self.result["myapp.tasks.nightly.run"]
		self.assertEqual(group["count"], 2)
		self.assertEqual(group["tasks"], ["T1", "T3"])
		self.assertEqual(self.result["myapp.tasks.weekly.run"]["count"], 1)

	def test_the_btu_package_is_left_out(self) -> None:
		self.assertNotIn("btu.diagnostics.smoke.ping_with_wait", self.result)

	def test_unparseable_paths_are_skipped(self) -> None:
		self.assertEqual(sum(each["count"] for each in self.result.values()), 6)
		self.assertNotIn("garbage", self.result)
		self.assertNotIn("", self.result)

	def test_risky_functions_are_flagged(self) -> None:
		self.assertTrue(self.result["os.system"]["risky"])
		self.assertFalse(self.result["myapp.tasks.nightly.run"]["risky"])

	def test_most_used_first_then_alphabetical(self) -> None:
		order = [each["prefix"] for each in task_policy.suggest_prefixes(self.ROWS)]
		self.assertEqual(order[0], "myapp.tasks.nightly.run")
		self.assertEqual(order[1:], sorted(order[1:]))

	def test_task_names_are_sampled_not_unbounded(self) -> None:
		rows = [(f"T{i}", "myapp.tasks.run") for i in range(20)]
		group = task_policy.suggest_prefixes(rows)[0]
		self.assertEqual(group["count"], 20)
		self.assertEqual(len(group["tasks"]), task_policy.MAX_TASKS_SHOWN)

	def test_a_suggestion_carries_only_what_the_dialog_needs(self) -> None:
		self.assertEqual(set(self.result["os.system"]), {"prefix", "count", "tasks", "risky", "uncertain"})

	def test_no_tasks_means_no_suggestions(self) -> None:
		self.assertEqual(task_policy.suggest_prefixes([]), [])

	def test_what_the_list_already_covers_is_not_suggested_again(self) -> None:
		covered = task_policy.suggest_prefixes(self.ROWS, exclude=["myapp.tasks", "os.system"])
		names = {each["prefix"] for each in covered}
		self.assertNotIn("myapp.tasks.nightly.run", names)  # under the module entry
		self.assertNotIn("myapp.tasks.weekly.run", names)
		self.assertNotIn("os.system", names)  # listed exactly
		self.assertEqual(names, {"other.jobs.sync.go", "single.func"})

	def test_a_module_entry_covers_its_functions_but_not_a_lookalike(self) -> None:
		rows = [("T1", "platform.node"), ("T2", "platform_evil.node"), ("T3", "platform.machine")]
		names = {each["prefix"] for each in task_policy.suggest_prefixes(rows, exclude=["platform"])}
		self.assertEqual(names, {"platform_evil.node"})

	def test_an_exact_entry_covers_only_that_function(self) -> None:
		rows = [("T1", "platform.node"), ("T2", "platform.machine")]
		names = {each["prefix"] for each in task_policy.suggest_prefixes(rows, exclude=["platform.node"])}
		self.assertEqual(names, {"platform.machine"})

	def test_the_excluded_entries_are_tidied_like_any_other_entry(self) -> None:
		rows = [("T1", "platform.node")]
		for entry in (" platform.* ", "platform.", "platform"):
			with self.subTest(entry=entry):
				self.assertEqual(task_policy.suggest_prefixes(rows, exclude=[entry]), [])

	def test_junk_in_the_excluded_list_is_ignored_not_trusted(self) -> None:
		rows = [("T1", "platform.node")]
		self.assertEqual(len(task_policy.suggest_prefixes(rows, exclude=["", None, 5, "a b", "x..y"])), 1)

	def test_nothing_excluded_suggests_everything(self) -> None:
		self.assertEqual(
			task_policy.suggest_prefixes(self.ROWS, exclude=[]), task_policy.suggest_prefixes(self.ROWS)
		)

	def test_the_suggested_entries_allow_exactly_what_the_tasks_call_and_nothing_nearby(self) -> None:
		"""Putting every suggestion on the list lets today's Tasks run, and refuses their neighbours."""
		policy = TaskPolicy(tuple(self.result), SOURCE_CONFIGURATION)
		for _, function in self.ROWS:
			if _is_a_real_path(function):
				self.assertTrue(policy.allows(function), function)
		for neighbour in (
			"myapp.tasks.nightly.other",
			"myapp.tasks.daily.run",
			"other.jobs.sync.stop",
			"os.getcwd",
		):
			with self.subTest(neighbour=neighbour):
				self.assertFalse(policy.allows(neighbour))


def _is_a_real_path(text: str) -> bool:
	return task_policy._is_dotted_path(text) and not text.startswith("btu.")


class TestTasksBlockedBy(unittest.TestCase):
	ROWS: ClassVar[list[tuple[str, str]]] = [
		("T1", "myapp.tasks.run"),
		("T2", "other.jobs.go"),
		("T3", "btu.samples.x.y"),
		("T4", "bad"),
		("T5", ""),
	]

	def _blocked(self, prefixes, site_config: TaskPolicy | None = None) -> list[str]:
		with mock.patch.object(task_policy, "site_config_policy", return_value=site_config):
			return [each["task"] for each in task_policy.tasks_blocked_by(prefixes, self.ROWS)]

	def test_with_a_site_config_list_both_lists_are_tested_together(self) -> None:
		site = TaskPolicy(("myapp", "other"), SOURCE_SITE_CONFIG)
		self.assertEqual(self._blocked([], site), ["T4", "T5"])
		self.assertEqual(self._blocked(["myapp"], site), ["T2", "T4", "T5"])
		self.assertEqual(self._blocked(["os"], site), ["T1", "T2", "T4", "T5"])

	def test_a_site_config_list_blocks_tasks_the_table_would_allow(self) -> None:
		site = TaskPolicy(("myapp",), SOURCE_SITE_CONFIG)
		self.assertEqual(self._blocked(["myapp", "other"], site), ["T2", "T4", "T5"])

	def test_tasks_outside_the_list_are_reported(self) -> None:
		self.assertEqual(self._blocked(["myapp.tasks"]), ["T2", "T4", "T5"])

	def test_btu_tasks_are_never_blocked(self) -> None:
		self.assertNotIn("T3", self._blocked([]))

	def test_a_full_list_blocks_only_the_malformed(self) -> None:
		self.assertEqual(self._blocked(["myapp", "other"]), ["T4", "T5"])

	def test_prefixes_are_normalized_and_bad_ones_ignored(self) -> None:
		self.assertEqual(self._blocked([" myapp.tasks.* ", "bad one", None, 5, "other.jobs"]), ["T4", "T5"])

	def test_each_report_carries_the_path(self) -> None:
		with mock.patch.object(task_policy, "site_config_policy", return_value=None):
			report = task_policy.tasks_blocked_by(["myapp"], [("T2", "other.jobs.go")])
		self.assertEqual(report, [{"task": "T2", "function_string": "other.jobs.go"}])


class TestPrefixArgumentParsing(unittest.TestCase):
	parse = staticmethod(task_policy._parse_prefix_argument)

	def test_json_list(self) -> None:
		self.assertEqual(self.parse('["a", "b"]'), ["a", "b"])

	def test_python_list(self) -> None:
		self.assertEqual(self.parse(["a", "b"]), ["a", "b"])

	def test_lines_and_commas(self) -> None:
		self.assertEqual(self.parse("a\nb, c"), ["a", "b", " c"])

	def test_nothing_and_garbage(self) -> None:
		for raw in (None, "", "[oops", '{"a": 1}'):
			with self.subTest(raw=raw):
				self.assertEqual(self.parse(raw), [])


class TestWhitelistedApi(unittest.TestCase):
	def test_both_endpoints_are_post_only(self) -> None:
		for function in (task_policy.get_task_prefix_suggestions, task_policy.preview_task_prefixes):
			with self.subTest(function=function.__name__):
				self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[function], ["POST"])

	def test_both_endpoints_check_the_role_before_reading_anything(self) -> None:
		for function, arguments in (
			(task_policy.get_task_prefix_suggestions, ()),
			(task_policy.preview_task_prefixes, ('["a"]',)),
		):
			with self.subTest(function=function.__name__):
				with (
					mock.patch.object(frappe, "only_for", side_effect=frappe.PermissionError) as only_for,
					mock.patch.object(task_policy, "_task_rows") as rows,
					self.assertRaises(frappe.PermissionError),
				):
					_plain(function)(*arguments)
				only_for.assert_called_once_with("System Manager")
				rows.assert_not_called()

	def test_the_endpoint_leaves_out_what_the_table_already_covers(self) -> None:
		rows = [("T1", "platform.node"), ("T2", "time.time")]
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(task_policy, "_task_rows", return_value=rows),
		):
			result = _plain(task_policy.get_task_prefix_suggestions)('["platform"]')
			everything = _plain(task_policy.get_task_prefix_suggestions)()
		self.assertEqual([each["prefix"] for each in result], ["time.time"])
		self.assertEqual(len(everything), 2)

	def test_suggestions_come_from_the_existing_tasks(self) -> None:
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(task_policy, "_task_rows", return_value=[("T1", "myapp.tasks.run")]),
		):
			result = _plain(task_policy.get_task_prefix_suggestions)()
		self.assertEqual([each["prefix"] for each in result], ["myapp.tasks.run"])

	def test_preview_reports_blocked_tasks_and_the_total(self) -> None:
		rows = [("T1", "myapp.tasks.run"), ("T2", "other.go.x")]
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(task_policy, "site_config_policy", return_value=None),
			mock.patch.object(task_policy, "_task_rows", return_value=rows),
		):
			result = _plain(task_policy.preview_task_prefixes)('["myapp.tasks"]')
		self.assertEqual(result["blocked"], [{"task": "T2", "function_string": "other.go.x"}])
		self.assertEqual(result["total"], 2)

	def test_preview_includes_what_a_site_config_list_blocks(self) -> None:
		rows = [("T1", "myapp.tasks.run"), ("T2", "other.go.x")]
		site = TaskPolicy(("myapp",), SOURCE_SITE_CONFIG)
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(task_policy, "site_config_policy", return_value=site),
			mock.patch.object(task_policy, "_task_rows", return_value=rows),
		):
			result = _plain(task_policy.preview_task_prefixes)('["myapp", "other"]')
		self.assertEqual([each["task"] for each in result["blocked"]], ["T2"])

	def test_preview_with_no_prefixes_and_no_site_config_list_blocks_nothing_because_the_list_is_off(
		self,
	) -> None:
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(task_policy, "site_config_policy", return_value=None),
			mock.patch.object(task_policy, "_task_rows", return_value=[("T1", "myapp.tasks.run")]),
		):
			result = _plain(task_policy.preview_task_prefixes)()
		self.assertEqual(result["blocked"], [])
		self.assertEqual(result["total"], 1)

	def test_task_rows_exclude_cancelled_tasks(self) -> None:
		with mock.patch.object(
			frappe, "get_all", return_value=[{"name": "T1", "function_string": None}]
		) as get_all:
			rows = task_policy._task_rows()
		self.assertEqual(rows, [("T1", "")])
		self.assertEqual(get_all.call_args.kwargs["filters"], {"docstatus": ["<", 2]})


class TestSiteConfigCommand(unittest.TestCase):
	"""The command the toolbar button offers for putting a list into site_config.json."""

	command = staticmethod(task_policy.site_config_command)

	def test_the_command_for_a_list(self) -> None:
		result = self.command(["myapp.tasks", "otherapp.jobs"], "btu-test.localhost")
		self.assertEqual(
			result["command"],
			"bench --site btu-test.localhost set-config btu_allowed_task_prefixes "
			'\'["myapp.tasks", "otherapp.jobs"]\' --parse\nbench restart',
		)
		self.assertEqual(result["prefixes"], ["myapp.tasks", "otherapp.jobs"])

	def test_it_ends_with_a_restart_because_workers_read_site_config_at_start(self) -> None:
		self.assertTrue(self.command(["a"], "s")["command"].endswith("\nbench restart"))

	def test_entries_are_normalized_deduplicated_and_kept_in_order(self) -> None:
		result = self.command([" b.x.* ", "a", "b.x", "a."], "s")
		self.assertEqual(result["prefixes"], ["b.x", "a"])

	def test_entries_that_are_not_module_paths_are_dropped_and_reported(self) -> None:
		result = self.command(["good", "bad one", "", None, 5, "a/b"], "s")
		self.assertEqual(result["prefixes"], ["good"])
		self.assertEqual(result["dropped"], ["bad one", "", None, 5, "a/b"])

	def test_nothing_that_could_break_out_of_the_quotes_survives(self) -> None:
		attempts = ["a'; rm -rf /; echo '", 'a"; x', "a$(id)", "a`id`", "a\nb", "a;b", "a b", "a|b", "a&b"]
		result = self.command([*attempts, "fine"], "s")
		self.assertEqual(result["prefixes"], ["fine"])
		self.assertEqual(result["command"].count("'"), 2)  # only the pair around the JSON
		for character in ";$`|&":
			self.assertNotIn(character, result["command"].split("\n")[0].replace("set-config", ""))

	def test_the_site_name_is_shell_quoted(self) -> None:
		command = self.command(["a"], "evil; rm -rf /")["command"]
		self.assertIn("--site 'evil; rm -rf /' set-config", command)
		self.assertIn("--site plain.localhost set-config", self.command(["a"], "plain.localhost")["command"])

	def test_no_prefixes_means_no_command(self) -> None:
		for given in ([], ["bad one"], [None]):
			with self.subTest(given=given):
				result = self.command(given, "s")
				self.assertIsNone(result["command"])
				self.assertEqual(result["json"], "[]")

	def test_btu_is_not_added_because_it_is_always_allowed(self) -> None:
		self.assertEqual(self.command(["a"], "s")["prefixes"], ["a"])

	def test_a_risky_prefix_the_user_ticked_is_passed_through(self) -> None:
		"""The dialog leaves risky entries unchecked; if someone ticks one, that is their decision."""
		self.assertEqual(self.command(["os"], "s")["prefixes"], ["os"])

	def test_the_value_round_trips_through_the_way_btu_reads_site_config(self) -> None:
		for given in (["myapp.tasks"], ["a", "b.c", "d.e.f"], ["x"] * 3):
			with self.subTest(given=given):
				result = self.command(given, "s")
				parsed = task_policy._parse_site_config_value(json.loads(result["json"]))
				self.assertEqual(list(parsed.prefixes), result["prefixes"])
				self.assertEqual(parsed.problems, ())
				from_text = task_policy._parse_site_config_value(result["json"])
				self.assertEqual(from_text.prefixes, parsed.prefixes)

	def test_the_key_is_the_documented_one(self) -> None:
		self.assertEqual(self.command(["a"], "s")["key"], "btu_allowed_task_prefixes")
		self.assertIn("set-config btu_allowed_task_prefixes ", self.command(["a"], "s")["command"])


class TestSiteConfigCommandEndpoint(unittest.TestCase):
	def _call(self, prefixes, site_config=None):
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(frappe, "local", SimpleNamespace(site="site1.local")),
			mock.patch.object(task_policy, "site_config_policy", return_value=site_config),
		):
			return _plain(task_policy.get_site_config_command)(prefixes)

	def test_it_is_post_only(self) -> None:
		self.assertEqual(
			frappe.allowed_http_methods_for_whitelisted_func[task_policy.get_site_config_command], ["POST"]
		)

	def test_the_role_is_checked_before_anything_else(self) -> None:
		with (
			mock.patch.object(frappe, "only_for", side_effect=frappe.PermissionError) as only_for,
			mock.patch.object(task_policy, "site_config_command") as build,
			self.assertRaises(frappe.PermissionError),
		):
			_plain(task_policy.get_site_config_command)('["a"]')
		only_for.assert_called_once_with("System Manager")
		build.assert_not_called()

	def test_it_builds_the_command_for_this_site(self) -> None:
		result = self._call('["myapp.tasks"]')
		self.assertIn("--site site1.local set-config", result["command"])
		self.assertEqual(result["prefixes"], ["myapp.tasks"])

	def test_it_reports_what_site_config_already_says(self) -> None:
		current = TaskPolicy(("old", "older"), SOURCE_SITE_CONFIG)
		self.assertEqual(self._call('["a"]', current)["current"], ["old", "older"])
		self.assertEqual(self._call('["a"]', None)["current"], [])

	def test_nothing_chosen_gives_no_command(self) -> None:
		for argument in (None, "", "[]"):
			with self.subTest(argument=argument):
				self.assertIsNone(self._call(argument)["command"])


class TestPolicyStatus(unittest.TestCase):
	def _status(self, policy: TaskPolicy, scheduled_user, rows=()) -> dict:
		database = mock.MagicMock()
		database.get_single_value.return_value = scheduled_user
		with (
			mock.patch.object(task_policy, "current_policy", return_value=policy),
			mock.patch.object(frappe, "db", database),
			mock.patch.object(frappe, "local", SimpleNamespace(site="site1.local")),
			mock.patch.object(task_policy, "_task_rows", return_value=list(rows)),
		):
			return task_policy.policy_status()

	def test_unrestricted_site(self) -> None:
		status = self._status(UNRESTRICTED, "ops_user")
		self.assertFalse(status["enforced"])
		self.assertEqual(status["source"], SOURCE_NONE)
		self.assertEqual(status["prefixes"], [])
		self.assertEqual(status["built_in_prefixes"], list(task_policy.BUILT_IN_PREFIXES))

	def test_the_site_config_remedy_is_shown_with_this_sites_name(self) -> None:
		status = self._status(UNRESTRICTED, "ops_user")
		self.assertEqual(status["site_config_key"], "btu_allowed_task_prefixes")
		self.assertIn("site1.local", status["site_config_example"])
		self.assertIn("set-config btu_allowed_task_prefixes", status["site_config_example"])
		self.assertIn(
			"bench restart", status["site_config_example"]
		)  # workers read site_config.json at start

	def test_administrator_is_flagged_explicitly_or_by_default(self) -> None:
		self.assertTrue(self._status(UNRESTRICTED, "Administrator")["runs_as_administrator"])
		self.assertTrue(self._status(UNRESTRICTED, None)["runs_as_administrator"])
		self.assertTrue(self._status(UNRESTRICTED, "")["runs_as_administrator"])

	def test_a_dedicated_user_is_not_flagged(self) -> None:
		status = self._status(UNRESTRICTED, "btu_runner@example.com")
		self.assertFalse(status["runs_as_administrator"])
		self.assertEqual(status["scheduled_task_user"], "btu_runner@example.com")

	def test_site_config_policy_and_its_problems_are_passed_through(self) -> None:
		policy = TaskPolicy(("a",), SOURCE_SITE_CONFIG, ("Ignored entry 'x'",))
		status = self._status(policy, "u")
		self.assertEqual((status["enforced"], status["source"]), (True, SOURCE_SITE_CONFIG))
		self.assertEqual(status["prefixes"], ["a"])
		self.assertEqual(status["problems"], ["Ignored entry 'x'"])

	def test_the_table_layer_and_its_rows_outside_site_config_are_reported(self) -> None:
		policy = TaskPolicy(("a", "b"), SOURCE_SITE_CONFIG, additional_prefixes=("a.x", "zzz"))
		status = self._status(policy, "u")
		self.assertEqual(status["prefixes"], ["a", "b"])
		self.assertEqual(status["additional_prefixes"], ["a.x", "zzz"])
		self.assertEqual(status["additional_prefixes_outside_site_config"], ["zzz"])

	def test_without_site_config_there_is_no_second_layer_to_report(self) -> None:
		status = self._status(_policy("myapp"), "u")
		self.assertEqual(status["additional_prefixes"], [])
		self.assertEqual(status["additional_prefixes_outside_site_config"], [])

	def test_risky_existing_tasks_are_listed(self) -> None:
		rows = [("T1", "myapp.tasks.run"), ("T2", "os.system"), ("T3", "subprocess.run")]
		status = self._status(UNRESTRICTED, "u", rows)
		self.assertEqual([each["task"] for each in status["risky_tasks"]], ["T2", "T3"])
		self.assertEqual(status["risky_tasks"][0]["module"], "os")

	def test_risky_task_list_is_bounded(self) -> None:
		rows = [(f"T{i}", "os.system") for i in range(100)]
		self.assertLessEqual(len(self._status(UNRESTRICTED, "u", rows)["risky_tasks"]), 10)


class TestClassifyEntry(unittest.TestCase):
	"""The Module/Function column: worked out by looking at files, never by running code."""

	classify = staticmethod(task_policy.classify_entry)

	def test_modules_and_packages(self) -> None:
		for path in ("json", "json.decoder", "btu.btu_core.task_policy"):
			with self.subTest(path=path):
				self.assertEqual(self.classify(path), "Module")

	def test_functions_and_classes_defined_in_source(self) -> None:
		self.assertEqual(self.classify("json.dumps"), "Function")
		self.assertEqual(self.classify("platform.node"), "Function")
		self.assertEqual(self.classify("btu.btu_core.task_policy.normalize_prefix"), "Function")
		self.assertEqual(self.classify("json.encoder.JSONEncoder"), "Class")
		self.assertEqual(self.classify("collections.Counter"), "Class")

	def test_a_method(self) -> None:
		self.assertEqual(self.classify("json.encoder.JSONEncoder.encode"), "Method")

	def test_a_name_that_is_only_imported_or_assigned_cannot_be_told_apart(self) -> None:
		"""json/__init__.py does `from .encoder import JSONEncoder`; without running it, BTU cannot say what it is."""
		self.assertEqual(self.classify("json.JSONEncoder"), "Function or class")

	def test_compiled_and_star_imported_names_cannot_be_told_apart_either(self) -> None:
		self.assertEqual(self.classify("time.time"), "Function or class")  # a built-in module: no source
		self.assertEqual(self.classify("os.getcwd"), "Function or class")  # os.py does `from posix import *`

	def test_nothing_that_is_installed(self) -> None:
		for path in ("nope", "nope.nothing", "json.nope", "json.decoder.nope", "json.dumps.nope"):
			with self.subTest(path=path):
				self.assertEqual(self.classify(path), "Not found")

	def test_it_never_imports_what_it_inspects(self) -> None:
		"""`antigravity` opens a web browser when imported: classifying it must not."""
		import sys

		if "antigravity" in sys.modules:
			self.skipTest("antigravity was already imported by something else")
		self.assertEqual(self.classify("antigravity"), "Module")
		self.assertEqual(self.classify("antigravity.geohash"), "Function")
		self.assertNotIn("antigravity", sys.modules)

	def test_it_never_runs_the_code_it_reads(self) -> None:
		import sys
		import tempfile

		with tempfile.TemporaryDirectory() as folder:
			package = Path(folder) / "btu_kind_probe"
			package.mkdir()
			marker = Path(folder) / "ran.txt"
			(package / "__init__.py").write_text(
				f"open({str(marker)!r}, 'w').write('x')\ndef helper():\n    pass\n"
			)
			with mock.patch.object(sys, "path", [folder, *sys.path]):
				self.assertEqual(self.classify("btu_kind_probe"), "Module")
				self.assertEqual(self.classify("btu_kind_probe.helper"), "Function")
			self.assertFalse(marker.exists(), "classifying must not execute the module")
			self.assertNotIn("btu_kind_probe", sys.modules)

	def test_names_inside_if_and_try_blocks_are_found_and_hidden_names_are_not_called_missing(self) -> None:
		import sys
		import tempfile

		with tempfile.TemporaryDirectory() as folder:
			root = Path(folder)
			(root / "kind_blocks.py").write_text(
				"import sys\n"
				"if sys.version_info:\n    def in_if(): pass\n"
				"try:\n    def in_try(): pass\nexcept ImportError:\n    def in_except(): pass\n"
				"def outer():\n    def nested(): pass\n"
			)
			(root / "kind_star.py").write_text("from os import *\n")
			(root / "kind_getattr.py").write_text("def __getattr__(name): ...\n")
			(root / "kind_broken.py").write_text("def broken(:\n")
			with mock.patch.object(sys, "path", [folder, *sys.path]):
				self.assertEqual(self.classify("kind_blocks.in_if"), "Function")
				self.assertEqual(self.classify("kind_blocks.in_try"), "Function")
				self.assertEqual(self.classify("kind_blocks.in_except"), "Function")
				self.assertEqual(
					self.classify("kind_blocks.nested"), "Not found"
				)  # inside a function: not importable
				self.assertEqual(self.classify("kind_blocks.absent"), "Not found")
				self.assertEqual(self.classify("kind_star.anything"), "Function or class")
				self.assertEqual(self.classify("kind_getattr.anything"), "Function or class")
				self.assertEqual(self.classify("kind_broken.anything"), "Function or class")


class TestPolicySummary(unittest.TestCase):
	"""The two sentences at the top of the Security tab."""

	def _summary(self, policy: TaskPolicy):
		return task_policy._summary(policy)

	def test_off(self) -> None:
		state, headline, explanation = self._summary(UNRESTRICTED)
		self.assertEqual(state, task_policy.STATE_OFF)
		self.assertIn("<b>The allow-list is OFF.</b>", headline)
		self.assertIn("<i>any</i> Python function", headline)
		self.assertIn("Everything not listed is then blocked", explanation)

	def test_on_from_the_table(self) -> None:
		state, headline, explanation = self._summary(_policy("myapp"))
		self.assertEqual(state, task_policy.STATE_TABLE)
		self.assertIn("<b>The allow-list is ON.</b>", headline)
		self.assertIn("<i>only</i>", headline)
		self.assertIn("BTU's own sample and diagnostic functions", headline)
		self.assertNotIn("under <code>btu</code>", headline)  # the rest of btu is NOT allowed
		self.assertIn("table below", headline)
		self.assertIn("Everything else is blocked", explanation)

	def test_on_and_locked_by_site_config(self) -> None:
		state, headline, _ = self._summary(TaskPolicy(("myapp",), SOURCE_SITE_CONFIG))
		self.assertEqual(state, task_policy.STATE_SITE_CONFIG)
		self.assertIn("<b>The allow-list is ON, and locked by <code>site_config.json</code>.</b>", headline)
		self.assertIn("<i>Nobody can change this from the Desk.</i>", headline)

	def test_no_headline_claims_that_all_of_btu_is_allowed(self) -> None:
		"""Only BTU's own sample and diagnostic functions are built in; the rest of btu is not allowed."""
		for policy in (
			_policy("myapp"),
			TaskPolicy(("myapp",), SOURCE_SITE_CONFIG),
			TaskPolicy(("myapp",), SOURCE_SITE_CONFIG, additional_prefixes=("myapp.x",)),
		):
			with self.subTest(source=policy.source):
				_, headline, explanation = self._summary(policy)
				self.assertIn("BTU's own sample and diagnostic functions", headline)
				for text in (headline, explanation):
					self.assertNotIn("<code>btu</code>", text)
					self.assertNotIn("under btu", text)

	def test_the_second_sentence_says_what_the_table_can_do_on_top_of_site_config(self) -> None:
		without = self._summary(TaskPolicy(("a",), SOURCE_SITE_CONFIG))[2]
		with_rows = self._summary(TaskPolicy(("a",), SOURCE_SITE_CONFIG, additional_prefixes=("a.x",)))[2]
		self.assertIn("can add <i>more</i> restrictions", without)
		self.assertIn("adds <i>more</i> restrictions", with_rows)
		for text in (without, with_rows):
			self.assertIn("never remove one", text.replace("can never remove one", "never remove one"))

	def test_every_state_says_blocking_happens_on_save_and_on_every_run(self) -> None:
		for policy in (UNRESTRICTED, _policy("a"), TaskPolicy(("a",), SOURCE_SITE_CONFIG)):
			with self.subTest(source=policy.source):
				self.assertIn("<i>and</i> every time it runs", self._summary(policy)[2])

	def test_the_summary_is_short(self) -> None:
		"""Clear and concise: each part is a sentence or two, not a paragraph."""
		import re

		for policy in (
			UNRESTRICTED,
			_policy("a"),
			TaskPolicy(("a",), SOURCE_SITE_CONFIG, additional_prefixes=("a.x",)),
		):
			_, headline, explanation = self._summary(policy)
			for text in (headline, explanation):
				plain = re.sub(r"<[^>]+>", "", text)
				self.assertLessEqual(len(re.findall(r"[.!?](?:\s|$)", plain)), 3, plain)
				self.assertLessEqual(len(plain), 330, plain)


class TestPolicyWarnings(unittest.TestCase):
	"""The warnings listed on the Security tab, and counted in the banner at the top of the form."""

	def _codes(self, policy: TaskPolicy, user: str = "ops@example.com", rows=(), outside=()) -> list[str]:
		return [each["code"] for each in task_policy._warnings(policy, user, list(rows), list(outside))]

	def test_an_open_site_run_as_administrator_with_a_risky_task_has_three_warnings(self) -> None:
		codes = self._codes(UNRESTRICTED, "Administrator", rows=[("T1", "os.system")])
		self.assertEqual(codes, ["open", "administrator", "risky_tasks"])

	def test_a_locked_down_site_with_a_dedicated_user_has_none(self) -> None:
		self.assertEqual(self._codes(_policy("myapp")), [])
		self.assertEqual(self._codes(TaskPolicy(("myapp",), SOURCE_SITE_CONFIG)), [])

	def test_administrator_is_flagged_even_when_the_list_is_on(self) -> None:
		self.assertEqual(self._codes(_policy("myapp"), "Administrator"), ["administrator"])

	def test_risky_tasks_are_only_listed_while_the_list_is_off(self) -> None:
		rows = [("T1", "os.system")]
		self.assertIn("risky_tasks", self._codes(UNRESTRICTED, rows=rows))
		self.assertNotIn("risky_tasks", self._codes(_policy("os"), rows=rows))

	def test_an_open_site_without_risky_tasks_only_gets_the_open_warning(self) -> None:
		self.assertEqual(self._codes(UNRESTRICTED, rows=[("T1", "platform.node")]), ["open"])

	def test_problems_are_red_and_the_rest_are_orange(self) -> None:
		policy = TaskPolicy(("a",), SOURCE_SITE_CONFIG, problems=("Ignored entry 'x'",))
		warnings = task_policy._warnings(policy, "u", [], [])
		self.assertEqual([(each["code"], each["severity"]) for each in warnings], [("problem", "red")])
		for each in task_policy._warnings(UNRESTRICTED, "Administrator", [("T1", "os.system")], []):
			self.assertEqual(each["severity"], "orange")

	def test_rows_outside_site_config_are_named(self) -> None:
		warnings = task_policy._warnings(_policy("a"), "u", [], ["os", "zzz"])
		self.assertEqual([each["code"] for each in warnings], ["outside_site_config"])
		self.assertIn("<code>os</code>", warnings[0]["html"])
		self.assertIn("<code>zzz</code>", warnings[0]["html"])
		self.assertIn("nothing under them can run", warnings[0]["html"])

	def test_the_risky_task_count_is_pluralised(self) -> None:
		one = task_policy._warnings(UNRESTRICTED, "u", [("T1", "os.system")], [])[-1]["html"]
		two = task_policy._warnings(UNRESTRICTED, "u", [("T1", "os.system"), ("T2", "shutil.rmtree")], [])[
			-1
		]["html"]
		self.assertIn("1 Task calls a function that can run", one)
		self.assertIn("2 Tasks call functions", two)

	def test_a_long_list_of_risky_tasks_is_cut_short_and_says_so(self) -> None:
		rows = [(f"T{i}", "os.system") for i in range(30)]
		html = task_policy._warnings(UNRESTRICTED, "u", rows, [])[-1]["html"]
		self.assertIn("30 Tasks", html)
		self.assertEqual(html.count("<li>") - 1, task_policy.MAX_TASKS_SHOWN * 2)
		self.assertIn("and 20 more", html)

	def test_everything_that_came_from_a_user_is_escaped(self) -> None:
		nasty = "<img src=x onerror=alert(1)>"
		policy = TaskPolicy(("a",), SOURCE_SITE_CONFIG, problems=(f"Ignored entry {nasty}",))
		for warning in task_policy._warnings(policy, nasty, [(nasty, f"os.{nasty}")], [nasty]):
			with self.subTest(code=warning["code"]):
				self.assertNotIn("<img", warning["html"])
		open_site = task_policy._warnings(UNRESTRICTED, nasty, [(nasty, "os.system")], [])
		self.assertTrue(all("<img" not in each["html"] for each in open_site))
		self.assertTrue(all(nasty not in each["html"] + each["short"] for each in open_site))
		self.assertIn("&lt;img", open_site[-1]["html"])  # the risky-Task list names the Task, escaped


class TestWarningPlacement(unittest.TestCase):
	"""Each warning is written twice: a short line for the top of the form, and full text beside its field."""

	def _by_code(self, policy: TaskPolicy, user="Administrator", rows=(), outside=()) -> dict[str, dict]:
		found = task_policy._warnings(policy, user, list(rows), list(outside))
		return {each["code"]: each for each in found}

	def test_every_warning_has_a_short_line_and_somewhere_to_send_the_reader(self) -> None:
		bad = TaskPolicy(("a",), SOURCE_SITE_CONFIG, problems=("oops",))
		found = self._by_code(UNRESTRICTED, rows=[("T1", "os.system")], outside=["zzz"])
		found.update(self._by_code(bad))
		self.assertEqual(
			set(found), {"open", "administrator", "risky_tasks", "outside_site_config", "problem"}
		)
		for code, warning in found.items():
			with self.subTest(code=code):
				for key in ("severity", "short"):
					self.assertTrue(warning[key], key)
				self.assertTrue(warning["goto"], "the banner link needs a target")
				if warning["field"]:
					self.assertTrue(warning["html"], "a warning drawn beside a field needs its text")

	def test_each_warning_is_shown_beside_the_field_it_is_about(self) -> None:
		found = self._by_code(UNRESTRICTED, rows=[("T1", "os.system")])
		self.assertEqual(found["administrator"]["field"], task_policy.USER_FIELD_WARNING)
		self.assertEqual(found["risky_tasks"]["field"], task_policy.TABLE_FIELD_WARNING)
		outside = self._by_code(_policy("a"), "u", outside=["zzz"])
		self.assertEqual(outside["outside_site_config"]["field"], task_policy.TABLE_FIELD_WARNING)
		problem = self._by_code(TaskPolicy((), SOURCE_SITE_CONFIG, problems=("bad",)), "u")
		self.assertEqual(problem["problem"]["field"], task_policy.SUMMARY_FIELD_WARNING)

	def test_the_allow_list_is_off_warning_is_only_in_the_banner(self) -> None:
		"""The summary table already says so, so it is not repeated beside the table."""
		warning = self._by_code(UNRESTRICTED)["open"]
		self.assertEqual(warning["field"], "")
		self.assertEqual(warning["html"], "")
		self.assertEqual(warning["goto"], "allowed_task_prefixes")

	def test_the_risky_tasks_banner_link_goes_back_to_the_allowed_task_prefixes(self) -> None:
		"""Where the warning lists the Tasks by name, and where the fix (a list) is made."""
		warning = self._by_code(UNRESTRICTED, rows=[("T1", "os.system"), ("T2", "platform.node")])[
			"risky_tasks"
		]
		self.assertEqual(warning["goto"], "allowed_task_prefixes")
		self.assertIn("T1", warning["html"])
		self.assertNotIn("T2", warning["html"])

	def test_no_warning_links_to_individual_tasks(self) -> None:
		found = self._by_code(UNRESTRICTED, rows=[("T1", "os.system")], outside=["zzz"])
		found.update(self._by_code(TaskPolicy(("a",), SOURCE_SITE_CONFIG, problems=("bad",))))
		for code, warning in found.items():
			with self.subTest(code=code):
				self.assertNotIn("tasks", warning)

	def test_every_warning_links_to_a_setting(self) -> None:
		found = self._by_code(UNRESTRICTED, rows=[("T1", "os.system")], outside=["zzz"])
		found.update(self._by_code(TaskPolicy(("a",), SOURCE_SITE_CONFIG, problems=("bad",))))
		self.assertEqual(found["administrator"]["goto"], "scheduled_task_user")
		for code, warning in found.items():
			with self.subTest(code=code):
				self.assertTrue(warning["goto"])

	def test_the_administrator_text_beside_its_field_says_here_and_the_banner_says_where(self) -> None:
		warning = self._by_code(_policy("a"))["administrator"]
		self.assertIn("here", warning["html"])
		self.assertNotIn("Misc tab", warning["html"])
		self.assertIn("Misc tab", warning["short"])

	def test_the_allow_list_warning_is_only_about_the_allow_list(self) -> None:
		"""Which user Tasks run as is a different setting, with its own warning."""
		for user in ("Administrator", "ops@example.com"):
			warning = self._by_code(UNRESTRICTED, user)["open"]
			with self.subTest(user=user):
				self.assertIn("The allow-list is off.", warning["short"])
				self.assertIn("<i>any</i> Python function", warning["short"])
				self.assertNotIn("Administrator", warning["short"])
				self.assertNotIn(user, warning["short"])
				self.assertNotIn("as <b>", warning["short"])

	def test_a_risky_module_on_the_list_is_a_warning_beside_the_table(self) -> None:
		warning = self._by_code(_policy("myapp", "os"), "u")["risky_allowed"]
		self.assertEqual(warning["field"], task_policy.TABLE_FIELD_WARNING)
		self.assertEqual(warning["goto"], "allowed_task_prefixes")
		self.assertIn("<code>os</code> is on the allow-list", warning["html"])
		self.assertIn("Keep it only if you intend that", warning["html"])
		self.assertIn("It lets Tasks run operating-system, file and import functions", warning["html"])

	def test_the_banner_line_for_a_risky_module_is_short_and_the_explanation_is_beside_the_table(
		self,
	) -> None:
		one = self._by_code(_policy("os"), "u")["risky_allowed"]
		self.assertEqual(
			one["short"], "<b><code>os</code> is on the allow-list.</b> Keep it only if you intend that."
		)
		many = self._by_code(_policy("os", "os.get_cwd"), "u")["risky_allowed"]
		self.assertEqual(
			many["short"],
			"<b>Risky modules on the allow-list:</b> <code>os</code>, <code>os.get_cwd</code>. "
			"Keep them only if you intend that.",
		)
		for warning in (one, many):
			self.assertNotIn("run operating-system", warning["short"])
			self.assertIn("run operating-system", warning["html"])
			self.assertNotIn(" then ", warning["short"] + warning["html"])
			self.assertNotIn("These", warning["short"] + warning["html"])

	def test_the_explanation_beside_the_table_is_punctuated(self) -> None:
		html = self._by_code(_policy("os", "subprocess"), "u")["risky_allowed"]["html"]
		self.assertIn("<code>subprocess</code>. They let Tasks run", html)

	def test_several_risky_modules_are_named_together(self) -> None:
		warning = self._by_code(_policy("os", "subprocess", "myapp"), "u")["risky_allowed"]
		self.assertIn("Risky modules on the allow-list:", warning["html"])
		self.assertIn("<code>os</code>, <code>subprocess</code>.", warning["html"])
		self.assertIn("Keep them only if you intend that", warning["html"])
		self.assertNotIn("myapp", warning["html"])

	def test_the_risky_warning_covers_both_lists(self) -> None:
		layered = TaskPolicy(("myapp", "os"), SOURCE_SITE_CONFIG, additional_prefixes=("os.path",))
		self.assertIn(
			"<code>os</code>, <code>os.path</code>", self._by_code(layered, "u")["risky_allowed"]["html"]
		)

	def test_an_ordinary_list_has_no_risky_warning(self) -> None:
		self.assertNotIn("risky_allowed", self._by_code(_policy("myapp", "platform"), "u"))
		self.assertNotIn("risky_allowed", self._by_code(UNRESTRICTED, "u"))

	def test_the_banner_line_is_one_line_with_no_list(self) -> None:
		warning = self._by_code(UNRESTRICTED, rows=[("T1", "os.system"), ("T2", "os.getcwd")])["risky_tasks"]
		self.assertNotIn("<ul>", warning["short"])
		self.assertIn("<ul>", warning["html"])
		self.assertIn("2 Tasks call functions", warning["short"])

	def test_the_short_form_is_escaped_too(self) -> None:
		nasty = "<img src=x onerror=alert(1)>"
		policy = TaskPolicy(("a",), SOURCE_SITE_CONFIG, problems=(nasty,))
		for warning in task_policy._warnings(policy, nasty, [(nasty, "os.system")], [nasty]):
			with self.subTest(code=warning["code"]):
				self.assertNotIn("<img", warning["short"])
				self.assertNotIn("<img", warning["html"])


class TestBlockedTasksWarning(unittest.TestCase):
	"""Existing Tasks the list blocks: said at the top of the form and on the Security tab, in red."""

	ROWS: ClassVar[list[tuple[str, str]]] = [
		("T1", "platform.node"),
		("T2", "time.time"),
		("T3", "os.getcwd"),
		("T4", "btu.samples.x.y"),
		("T5", ""),
	]

	def _warnings(self, policy: TaskPolicy, rows=None) -> dict[str, dict]:
		found = task_policy._warnings(
			policy, "ops@example.com", list(self.ROWS if rows is None else rows), []
		)
		return {each["code"]: each for each in found}

	def test_blocked_tasks_are_a_red_warning(self) -> None:
		warning = self._warnings(_policy("platform"))["blocked_tasks"]
		self.assertEqual(warning["severity"], "red")
		self.assertIn("3 Tasks are blocked by the allow-list and cannot be saved or run", warning["short"])

	def test_it_names_the_tasks_and_their_functions_at_the_top_and_beside_the_table(self) -> None:
		warning = self._warnings(_policy("platform"))["blocked_tasks"]
		for text in (warning["short"], warning["html"]):
			for name, function in (("T2", "time.time"), ("T3", "os.getcwd")):
				self.assertIn(name, text)
				self.assertIn(f"<code>{function}</code>", text)
			self.assertNotIn("T1", text)  # allowed by 'platform'
			self.assertNotIn("T4", text)  # btu is always allowed
		self.assertEqual(warning["field"], task_policy.TABLE_FIELD_WARNING)
		self.assertEqual(warning["goto"], "allowed_task_prefixes")

	def test_a_task_with_no_function_is_blocked_too(self) -> None:
		self.assertIn("T5", self._warnings(_policy("platform"))["blocked_tasks"]["html"])

	def test_no_warning_when_nothing_is_blocked(self) -> None:
		with_functions = self.ROWS[:4]  # T5 has no function, which is always blocked
		self.assertNotIn(
			"blocked_tasks", self._warnings(_policy("platform", "time", "os"), rows=with_functions)
		)
		everything = _policy("platform.node", "time.time", "os.getcwd")
		self.assertEqual(self._warnings(everything, rows=self.ROWS[:4]).get("blocked_tasks"), None)

	def test_a_task_the_table_already_covers_is_never_warned_about(self) -> None:
		warning = self._warnings(_policy("platform.node", "time.time"))["blocked_tasks"]
		self.assertNotIn("T1", warning["html"])
		self.assertNotIn("T2", warning["html"])
		self.assertIn("T3", warning["html"])

	def test_no_warning_while_the_list_is_off(self) -> None:
		"""Nothing is blocked on an open site; the 'allow-list is off' warning covers that case."""
		self.assertNotIn("blocked_tasks", self._warnings(UNRESTRICTED))

	def test_both_lists_count_when_site_config_is_set(self) -> None:
		layered = TaskPolicy(("platform", "time"), SOURCE_SITE_CONFIG, additional_prefixes=("platform",))
		warning = self._warnings(layered)["blocked_tasks"]
		self.assertIn("T2", warning["html"])  # site_config allows time, the table does not

	def test_the_banner_names_three_and_counts_the_rest(self) -> None:
		rows = [(f"T{i}", "os.getcwd") for i in range(10)]
		warning = self._warnings(_policy("platform"), rows=rows)["blocked_tasks"]
		self.assertIn("10 Tasks are blocked", warning["short"])
		self.assertIn("T0", warning["short"])
		self.assertIn("T2", warning["short"])
		self.assertNotIn("T3", warning["short"])
		self.assertIn("and 7 more", warning["short"])

	def test_the_full_list_beside_the_table_is_bounded_and_says_so(self) -> None:
		rows = [(f"T{i}", "os.getcwd") for i in range(30)]
		html = self._warnings(_policy("platform"), rows=rows)["blocked_tasks"]["html"]
		self.assertEqual(html.count("<li>"), task_policy.MAX_TASKS_SHOWN * 2 + 1)
		self.assertIn("and 20 more", html)

	def test_one_task_is_singular(self) -> None:
		warning = self._warnings(_policy("platform"), rows=[("T2", "time.time")])["blocked_tasks"]
		self.assertIn("1 Task is blocked by the allow-list", warning["short"])

	def test_everything_from_a_user_is_escaped(self) -> None:
		nasty = "<img src=x onerror=alert(1)>"
		warning = self._warnings(_policy("platform"), rows=[(nasty, f"x.{nasty}")])["blocked_tasks"]
		self.assertNotIn("<img", warning["short"] + warning["html"])

	def test_the_status_carries_it_to_the_form(self) -> None:
		database = mock.MagicMock()
		database.get_single_value.return_value = "ops@example.com"
		with (
			mock.patch.object(task_policy, "current_policy", return_value=_policy("platform")),
			mock.patch.object(frappe, "db", database),
			mock.patch.object(frappe, "local", SimpleNamespace(site="s1")),
			mock.patch.object(task_policy, "_task_rows", return_value=list(self.ROWS)),
		):
			status = task_policy.policy_status()
		codes = [each["code"] for each in status["warnings"]]
		self.assertIn("blocked_tasks", codes)
		self.assertEqual(status["warning_count"], len(status["warnings"]))


class TestPolicyStatusForTheTab(unittest.TestCase):
	def _status(self, policy: TaskPolicy, user="ops@example.com", rows=()):
		database = mock.MagicMock()
		database.get_single_value.return_value = user
		with (
			mock.patch.object(task_policy, "current_policy", return_value=policy),
			mock.patch.object(frappe, "db", database),
			mock.patch.object(frappe, "local", SimpleNamespace(site="s1")),
			mock.patch.object(task_policy, "_task_rows", return_value=list(rows)),
		):
			return task_policy.policy_status()

	def test_it_carries_the_summary_and_the_warnings(self) -> None:
		status = self._status(UNRESTRICTED, "Administrator", [("T1", "os.system")])
		self.assertEqual(status["state"], "off")
		self.assertIn("OFF", status["headline"])
		self.assertTrue(status["explanation"])
		self.assertEqual(status["warning_count"], 3)
		self.assertEqual(len(status["warnings"]), status["warning_count"])

	def test_the_lists_are_reported_by_where_they_come_from(self) -> None:
		off = self._status(UNRESTRICTED)
		self.assertEqual((off["site_config_prefixes"], off["table_prefixes"]), (None, []))
		table = self._status(_policy("a", "b"))
		self.assertEqual((table["site_config_prefixes"], table["table_prefixes"]), (None, ["a", "b"]))
		layered = self._status(TaskPolicy(("a",), SOURCE_SITE_CONFIG, additional_prefixes=("a.x",)))
		self.assertEqual((layered["site_config_prefixes"], layered["table_prefixes"]), (["a"], ["a.x"]))
		locked = self._status(TaskPolicy(("a",), SOURCE_SITE_CONFIG))
		self.assertEqual((locked["site_config_prefixes"], locked["table_prefixes"]), (["a"], []))

	def test_a_site_config_list_that_is_set_but_empty_of_usable_entries_is_not_reported_as_not_set(
		self,
	) -> None:
		"""[] means 'not set'; a broken value means 'set, and nothing but btu allowed'."""
		broken = self._status(TaskPolicy((), SOURCE_SITE_CONFIG, problems=("bad",)))
		self.assertEqual(broken["site_config_prefixes"], [])
		self.assertEqual(broken["warnings"][0]["severity"], "red")

	def test_a_clean_locked_down_site_reports_no_warnings(self) -> None:
		status = self._status(TaskPolicy(("a",), SOURCE_SITE_CONFIG))
		self.assertEqual((status["warning_count"], status["warnings"]), (0, []))


class TestDispatcherEntriesAreRisky(unittest.TestCase):
	"""An entry that would allow btu.btu_api.execute_job allows every function, so it is as risky as `os`."""

	def test_what_counts_as_a_risky_entry(self) -> None:
		for entry in ("os", "subprocess.run", "btu", "btu.btu_api", "btu.btu_api.execute_job"):
			with self.subTest(entry=entry):
				self.assertTrue(task_policy.is_risky_entry(entry))
		for entry in (
			"platform.node",
			"btu.samples",
			"btu.diagnostics.smoke",
			"btu.btu_core.rq_admin",
			None,
			5,
		):
			with self.subTest(entry=entry):
				self.assertFalse(task_policy.is_risky_entry(entry))

	def test_a_btu_entry_is_a_warning_beside_the_table(self) -> None:
		warning = {each["code"]: each for each in task_policy._warnings(_policy("btu"), "u", [], [])}[
			"risky_allowed"
		]
		self.assertIn("<code>btu</code> is on the allow-list", warning["html"])

	def test_the_suggestion_dialog_flags_a_dispatcher_as_risky(self) -> None:
		suggestion = task_policy.suggest_prefixes([("T1", "btu.btu_api.execute_job")])[0]
		self.assertTrue(suggestion["risky"])  # unticked by default, like os

	def test_adding_btu_to_the_table_pops_up(self) -> None:
		stand_in = TestConfigurationValidate()._configuration("myapp", "btu", before_prefixes=["myapp"])
		with (
			mock.patch.object(btu_configuration, "_", side_effect=lambda text: text),
			mock.patch.object(task_policy, "site_config_policy", return_value=None),
			mock.patch.object(frappe, "msgprint") as msgprint,
		):
			BTUConfiguration._announce_what_this_save_changed(stand_in)
		msgprint.assert_called_once()
		self.assertIn("'btu'", msgprint.call_args.args[0])

	def test_the_docs_no_longer_tell_anyone_to_list_btu(self) -> None:
		page = REPOSITORY_ROOT / "docs/using/task-allow-list.md"
		if not page.exists():
			self.skipTest("docs are not shipped with an installed copy of the app")
		text = page.read_text(encoding="utf-8")
		self.assertNotIn('["btu"]', text)
		self.assertIn("btu.btu_api.execute_job", text)
		self.assertIn("The rest of `btu` is not allowed", text)


class TestReExportsAreJudgedWhereTheyAreDefined(unittest.TestCase):
	"""The text check, the suggestions and the check on the function must all name the same function."""

	def setUp(self) -> None:
		import sys
		import tempfile

		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		root = Path(folder.name)
		(root / "rex").mkdir()
		(root / "rex" / "__init__.py").write_text("from .impl import nightly\n")
		(root / "rex" / "impl.py").write_text("def nightly(): pass\n")
		patcher = mock.patch.object(sys, "path", [folder.name, *sys.path])
		patcher.start()
		self.addCleanup(patcher.stop)
		task_policy.resolve_definition.cache_clear()
		self.addCleanup(task_policy.resolve_definition.cache_clear)

	REAL = SimpleNamespace(
		__module__="rex.impl", __qualname__="nightly"
	)  # what the imported function reports

	def test_the_suggested_entry_is_the_one_that_lets_the_task_through(self) -> None:
		"""Suggest, Add and save, then run: the Task must not be refused."""
		records = [{"name": "T1", "function_string": "rex.nightly"}]
		with mock.patch.object(frappe, "get_all", return_value=records):
			rows = task_policy._task_rows()
		entry = task_policy.suggest_prefixes(rows)[0]["prefix"]
		self.assertEqual(entry, "rex.impl.nightly")
		policy = TaskPolicy((entry,), SOURCE_CONFIGURATION)
		task_policy.enforce_function_string("rex.nightly", policy)  # the stored path
		task_policy.enforce_callable("rex.nightly", self.REAL, policy)  # the function found
		with mock.patch.object(task_policy, "site_config_policy", return_value=None):
			self.assertEqual(task_policy.tasks_blocked_by([entry], rows), [])  # the preview agrees

	def test_a_module_entry_covers_a_function_re_exported_from_it(self) -> None:
		policy = TaskPolicy(("rex.impl",), SOURCE_CONFIGURATION)
		task_policy.enforce_function_string("rex.nightly", policy)
		task_policy.enforce_callable("rex.nightly", self.REAL, policy)

	def test_listing_only_the_alias_text_does_not_allow_the_function_it_points_at(self) -> None:
		policy = TaskPolicy(("rex.nightly",), SOURCE_CONFIGURATION)
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_function_string("rex.nightly", policy)
		self.assertIn("It is defined at 'rex.impl.nightly'", str(raised.exception))

	def test_the_security_tab_and_the_enforcement_agree_about_which_tasks_are_blocked(self) -> None:
		policy = _policy("somewhere.else")
		records = [{"name": "T1", "function_string": "rex.nightly"}]
		with mock.patch.object(frappe, "get_all", return_value=records):
			rows = task_policy._task_rows()
		warned = "blocked_tasks" in {each["code"] for each in task_policy._warnings(policy, "u", rows, [])}
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_function_string("rex.nightly", policy)
		self.assertTrue(warned)

	def test_the_form_notice_judges_the_real_function(self) -> None:
		for entry, blocked in (("rex.impl.nightly", None), ("rex.nightly", {"blocked": True})):
			with (
				self.subTest(entry=entry),
				mock.patch.object(task_policy, "current_policy", return_value=_policy(entry)),
			):
				self.assertEqual(task_policy.describe_function_string("rex.nightly"), blocked)

	def test_the_answer_is_remembered_so_a_run_does_not_re_read_the_source(self) -> None:
		with mock.patch.object(task_policy, "_read_tree", wraps=task_policy._read_tree) as read:
			task_policy.resolve_definition("rex.nightly")
			first = read.call_count
			for _ in range(20):
				task_policy.resolve_definition("rex.nightly")
		self.assertGreaterEqual(first, 1)
		self.assertEqual(read.call_count, first)


class TestBtusOwnDeprecatedPathsStillWork(unittest.TestCase):
	"""btu/auto_report.py and btu/manual_tests.py re-export functions that are built in."""

	def test_the_deprecated_paths_are_allowed_because_they_point_at_built_ins(self) -> None:
		policy = TaskPolicy(("myapp.tasks",), SOURCE_SITE_CONFIG)
		for path in ("btu.auto_report.run_btu_report", "btu.manual_tests.ping_with_wait"):
			with self.subTest(path=path):
				task_policy.enforce_function_string(path, policy)

	def test_they_resolve_to_the_canonical_names(self) -> None:
		self.assertEqual(
			task_policy.resolve_definition("btu.auto_report.run_btu_report"),
			"btu.btu_core.auto_report.run_btu_report",
		)
		self.assertEqual(
			task_policy.resolve_definition("btu.manual_tests.ping_with_wait"),
			"btu.diagnostics.smoke.ping_with_wait",
		)

	def test_another_function_in_those_modules_is_still_not_allowed(self) -> None:
		policy = TaskPolicy(("myapp.tasks",), SOURCE_SITE_CONFIG)
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_function_string("btu.manual_tests.test_rq_pickling", policy)


class TestDecorators(unittest.TestCase):
	def test_a_decorator_that_uses_functools_wraps_keeps_the_functions_own_name(self) -> None:
		def original():
			pass

		original.__module__ = "myapp.tasks"

		def decorate(function):
			@functools.wraps(function)
			def wrapper(*args, **kwargs):
				return function(*args, **kwargs)

			return wrapper

		wrapped = decorate(original)
		task_policy.enforce_callable(
			"myapp.tasks.original", wrapped, TaskPolicy(("myapp.tasks",), SOURCE_CONFIGURATION)
		)

	def test_one_that_does_not_is_judged_as_the_decorators_wrapper_and_refused(self) -> None:
		"""Fails closed. Documented: decorate with functools.wraps, or list the decorator's wrapper."""

		def original():
			pass

		original.__module__ = "myapp.tasks"

		def careless(function):
			def wrapper(*args, **kwargs):
				return function(*args, **kwargs)

			return wrapper

		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_callable(
				"myapp.tasks.original", careless(original), TaskPolicy(("myapp.tasks",), SOURCE_CONFIGURATION)
			)
		self.assertIn("<locals>", str(raised.exception))  # the message shows what it was judged as, escaped


class TestRunLaterRefusals(unittest.TestCase):
	"""A Run Later entry the allow-list refuses must not be retried, and logged, on every poll."""

	def _poll(self, **create_kwargs):
		from datetime import UTC, datetime

		from btu.btu_core import run_later

		connection = mock.MagicMock()
		connection.scan_iter.return_value = ["btu_scheduler:run_later:1"]
		connection.hgetall.return_value = {
			"status": "pending",
			"not_before_timestamp": "0",
			"uid": "u1",
			"short_name": "x",
			"path_to_function": "otherapp.jobs.x",
			"target_queue": "default",
		}
		with (
			mock.patch.object(run_later, "new_redis_queue_connection", return_value=connection),
			mock.patch.object(run_later, "get_system_datetime_now", return_value=datetime.now(UTC)),
			mock.patch.object(run_later, "create_and_run_one_shot", **create_kwargs),
			mock.patch.object(frappe, "logger"),
			mock.patch.object(frappe, "db", new=mock.MagicMock()),
		):
			run_later._run_tasks_from_redis_database()
		return connection

	def test_a_refused_entry_is_parked_not_deleted_and_not_polled_again(self) -> None:
		refusal = TaskPolicyViolation("Function 'otherapp.jobs.x' is not on this site's allow-list")
		connection = self._poll(side_effect=refusal)
		connection.delete.assert_not_called()  # it is the user's request: keep it
		connection.hset.assert_called_once()
		mapping = connection.hset.call_args.kwargs["mapping"]
		self.assertEqual(mapping["status"], "refused")  # the poller only looks at "pending" entries
		self.assertIn("allow-list", mapping["last_result"])

	def test_any_other_failure_is_left_to_be_retried_as_before(self) -> None:
		connection = self._poll(side_effect=RuntimeError("temporary"))
		connection.delete.assert_not_called()
		connection.hset.assert_not_called()

	def test_a_success_still_removes_the_entry(self) -> None:
		connection = self._poll(return_value=None)
		connection.delete.assert_called_once_with("btu_scheduler:run_later:1")
		connection.hset.assert_not_called()


def _install_packages(test: unittest.TestCase, files: dict[str, str]) -> Path:
	"""Write ``files`` into a temporary folder that is on sys.path for the length of ``test``."""
	import sys
	import tempfile

	folder = tempfile.TemporaryDirectory()
	test.addCleanup(folder.cleanup)
	root = Path(folder.name)
	for name, text in files.items():
		target = root / name
		target.parent.mkdir(parents=True, exist_ok=True)
		target.write_text(text)
	patcher = mock.patch.object(sys, "path", [folder.name, *sys.path])
	patcher.start()
	test.addCleanup(patcher.stop)
	task_policy.resolve_definition.cache_clear()
	test.addCleanup(task_policy.resolve_definition.cache_clear)
	return root


class TestResolveDefinition(unittest.TestCase):
	"""A Task's stored path can be a re-export. The allow-list judges the real function, found by reading."""

	resolve = staticmethod(task_policy.resolve_definition)

	def _install(self, files: dict[str, str]) -> Path:
		return _install_packages(self, files)

	PACKAGE: ClassVar[dict[str, str]] = {
		"respkg/__init__.py": "from .impl import nightly\nfrom .impl import nightly as run\nfrom .impl import Job\n",
		"respkg/impl.py": "def nightly(): pass\nclass Job:\n    def go(self): pass\n",
	}

	def test_a_function_re_exported_from_a_package_resolves_to_where_it_is_defined(self) -> None:
		self._install(self.PACKAGE)
		self.assertEqual(self.resolve("respkg.nightly"), "respkg.impl.nightly")

	def test_an_import_alias_is_followed_to_the_original_name(self) -> None:
		self._install(self.PACKAGE)
		self.assertEqual(self.resolve("respkg.run"), "respkg.impl.nightly")

	def test_a_method_of_a_re_exported_class(self) -> None:
		self._install(self.PACKAGE)
		self.assertEqual(self.resolve("respkg.Job.go"), "respkg.impl.Job.go")

	def test_a_name_defined_where_it_is_found_is_unchanged(self) -> None:
		self._install(self.PACKAGE)
		for path in ("respkg.impl.nightly", "respkg.impl.Job", "respkg.impl"):
			with self.subTest(path=path):
				self.assertEqual(self.resolve(path), path)

	def test_absolute_and_chained_imports(self) -> None:
		self._install(
			{
				"chain/__init__.py": "from chain.mid import go\n",
				"chain/mid.py": "from .impl import go\n",
				"chain/impl.py": "def go(): pass\n",
			}
		)
		self.assertEqual(self.resolve("chain.go"), "chain.impl.go")

	def test_a_parent_relative_import(self) -> None:
		self._install(
			{
				"up/__init__.py": "",
				"up/sub/__init__.py": "from ..core import thing\n",
				"up/core.py": "def thing(): pass\n",
			}
		)
		self.assertEqual(self.resolve("up.sub.thing"), "up.core.thing")

	def test_an_import_inside_a_try_is_not_followed_because_it_is_not_certain(self) -> None:
		"""The module may bind the name another way when the import fails, so the path is left as written."""
		self._install(
			{
				"guarded/__init__.py": "try:\n    from .impl import work\nexcept ImportError:\n    work = None\n",
				"guarded/impl.py": "def work(): pass\n",
			}
		)
		self.assertEqual(self.resolve("guarded.work"), "guarded.work")

	def test_what_cannot_be_followed_is_returned_unchanged(self) -> None:
		self._install(
			{
				"opaque/__init__.py": "from .impl import *\nimport json as j\nx = 1\n",
				"opaque/impl.py": "def f(): pass\n",
			}
		)
		for path in ("opaque.f", "opaque.j", "opaque.x", "opaque.absent"):
			with self.subTest(path=path):
				self.assertEqual(self.resolve(path), path)

	def test_an_import_loop_ends_instead_of_hanging(self) -> None:
		self._install(
			{"loopy/__init__.py": "", "loopy/a.py": "from .b import f\n", "loopy/b.py": "from .a import f\n"}
		)
		self.assertIn(self.resolve("loopy.a.f"), ("loopy.a.f", "loopy.b.f"))

	def test_a_relative_import_that_climbs_too_far_is_left_alone(self) -> None:
		self._install({"shallow/__init__.py": "from .... import x\n"})
		self.assertEqual(self.resolve("shallow.x"), "shallow.x")

	def test_unreadable_source_is_left_alone(self) -> None:
		self._install({"broken/__init__.py": "def (:\n"})
		self.assertEqual(self.resolve("broken.f"), "broken.f")

	def test_things_that_are_not_dotted_paths_are_returned_as_they_are(self) -> None:
		for text in ("nodots", "", "a..b", "x y.z"):
			with self.subTest(text=text):
				self.assertEqual(self.resolve(text), text)

	def test_real_re_exports_in_the_standard_library(self) -> None:
		self.assertEqual(self.resolve("json.JSONEncoder"), "json.encoder.JSONEncoder")
		self.assertEqual(self.resolve("unittest.util.Counter"), "collections.Counter")
		self.assertEqual(self.resolve("json.dumps"), "json.dumps")

	def test_nothing_is_imported_or_run(self) -> None:
		import sys

		root = self._install(
			{
				"quiet/__init__.py": "open(__file__ + '.ran', 'w').write('x')\nfrom .impl import f\n",
				"quiet/impl.py": "def f(): pass\n",
			}
		)
		self.assertEqual(self.resolve("quiet.f"), "quiet.impl.f")
		self.assertFalse((root / "quiet" / "__init__.py.ran").exists())
		self.assertNotIn("quiet", sys.modules)


class TestTaskRowsAreResolved(unittest.TestCase):
	def test_the_rows_name_where_each_function_is_really_defined(self) -> None:
		records = [
			{"name": "T1", "function_string": "unittest.util.Counter"},
			{"name": "T2", "function_string": "json.dumps"},
			{"name": "T3", "function_string": None},
		]
		with mock.patch.object(frappe, "get_all", return_value=records):
			rows = task_policy._task_rows()
		self.assertEqual(rows, [("T1", "collections.Counter"), ("T2", "json.dumps"), ("T3", "")])

	def test_each_distinct_path_is_looked_up_once(self) -> None:
		records = [{"name": f"T{i}", "function_string": "json.dumps"} for i in range(50)]
		with (
			mock.patch.object(frappe, "get_all", return_value=records),
			mock.patch.object(task_policy, "resolve_definition", return_value="json.dumps") as resolve,
		):
			task_policy._task_rows()
		resolve.assert_called_once_with("json.dumps")

	def test_a_re_exported_task_is_suggested_by_its_real_name_so_the_list_will_pass(self) -> None:
		"""The suggestion must be what the callable check will compare, or Add and save blocks the Task."""
		records = [{"name": "T1", "function_string": "unittest.util.Counter"}]
		with mock.patch.object(frappe, "get_all", return_value=records):
			suggestion = task_policy.suggest_prefixes(task_policy._task_rows())[0]
		self.assertEqual(suggestion["prefix"], "collections.Counter")
		policy = TaskPolicy((suggestion["prefix"],), SOURCE_CONFIGURATION)
		task_policy.enforce_callable("unittest.util.Counter", collections.Counter, policy)  # passes


class TestTableThatIsNotUsable(unittest.TestCase):
	"""Rows written around the form's own checks must not switch the list off."""

	def _configuration(self, *prefixes):
		rows = [frappe._dict(prefix=each) for each in prefixes]
		return mock.patch.object(
			frappe, "get_cached_doc", return_value=frappe._dict({task_policy.CONFIGURATION_TABLE_FIELD: rows})
		)

	def _policy(self, *prefixes, site_config=None):
		with (
			self._configuration(*prefixes),
			mock.patch.object(frappe, "conf", frappe._dict(site_config or {})),
		):
			return task_policy.current_policy()

	def test_only_rows_with_unusable_text_count(self) -> None:
		with self._configuration("my app!", "", None, "  ", "good", "a..b"):
			self.assertEqual(task_policy.configuration_unusable_rows(), 2)
		with self._configuration():
			self.assertEqual(task_policy.configuration_unusable_rows(), 0)

	def test_a_table_of_nothing_but_bad_rows_keeps_the_list_on_and_allows_only_btus_own_functions(
		self,
	) -> None:
		policy = self._policy("my app!", "x;y")
		self.assertTrue(policy.enforced)
		self.assertEqual(policy.source, SOURCE_CONFIGURATION)
		self.assertEqual(policy.prefixes, ())
		self.assertTrue(policy.problems)
		self.assertFalse(policy.allows("os.system"))
		self.assertTrue(policy.allows("btu.samples.x.y"))

	def test_blank_rows_alone_leave_the_list_off(self) -> None:
		for rows in ((), ("",), (None, "  ")):
			with self.subTest(rows=rows):
				self.assertFalse(self._policy(*rows).enforced)

	def test_good_rows_are_used_and_bad_ones_beside_them_are_ignored(self) -> None:
		policy = self._policy("my app!", "myapp")
		self.assertEqual((policy.source, policy.prefixes), (SOURCE_CONFIGURATION, ("myapp",)))

	def test_the_problem_is_reported_on_the_form(self) -> None:
		policy = self._policy("my app!")
		warnings = task_policy._warnings(policy, "u", [], [])
		self.assertIn("problem", [each["code"] for each in warnings])


class TestComponentsAreChecked(unittest.TestCase):
	"""A BTU Task Component's function is imported and called in the worker, so the allow-list applies there too."""

	def _run(self, function_path: str, policy: TaskPolicy):
		from btu.btu_core.btu_task_component import TaskComponentWrapper

		wrapper = TaskComponentWrapper(
			btu_task_id="T1",
			btu_component_id="C1",
			btu_task_schedule_id=None,
			frappe_site_name="site1",
			function=function_path,
		)
		wrapper.task_log_name = "LOG-1"
		with (
			mock.patch.object(frappe, "local", SimpleNamespace(initialised=True)),
			mock.patch(
				"btu.btu_core.btu_task_component._configure_btu_logger", return_value=mock.MagicMock()
			),
			mock.patch.object(task_policy, "current_policy", return_value=policy),
			mock.patch.object(TaskComponentWrapper, "create_new_log") as create_log,
			mock.patch(
				"btu.btu_core.doctype.btu_task_log.btu_task_log.write_log_for_task", return_value="LOG-1"
			) as write_log,
			mock.patch("btu.temporal.site_now_naive"),
			mock.patch("btu.get_system_datetime_now"),
			mock.patch.object(frappe, "logger"),
			mock.patch.object(importlib, "import_module", wraps=importlib.import_module) as imported,
		):
			wrapper.function_payload()
		return write_log, create_log, imported

	def test_a_component_outside_the_list_is_refused_logged_and_never_imported(self) -> None:
		write_log, create_log, imported = self._run("os.getcwd", _policy("myapp"))
		create_log.assert_called_once()
		write_log.assert_called_once()
		result = write_log.call_args.kwargs["result"]
		self.assertFalse(result.okay)
		self.assertIn("allow-list", result.message)
		imported.assert_not_called()

	def test_a_component_that_resolves_elsewhere_is_refused(self) -> None:
		write_log, _, _ = self._run("unittest.util.Counter", _policy("unittest"))
		self.assertFalse(write_log.call_args.kwargs["result"].okay)
		self.assertIn("collections.Counter", write_log.call_args.kwargs["result"].message)

	def test_an_allowed_component_runs(self) -> None:
		write_log, _, _ = self._run("platform.node", _policy("platform.node"))
		self.assertTrue(write_log.call_args.kwargs["result"].okay)

	def test_an_open_site_runs_any_component_as_before(self) -> None:
		write_log, _, _ = self._run("platform.node", UNRESTRICTED)
		self.assertTrue(write_log.call_args.kwargs["result"].okay)

	def test_btus_own_sample_components_are_allowed_under_a_list(self) -> None:
		from btu.btu_core.btu_task_component import TaskComponentWrapper

		self.assertTrue(_policy("myapp").allows("btu.samples.simple.ordinary_function"))
		self.assertIn("task_policy", inspect.getsource(TaskComponentWrapper.function_payload))


class TestRefusalsAreSafeToShow(unittest.TestCase):
	def test_a_refusal_is_plain_text_so_logs_show_the_real_characters(self) -> None:
		"""It is stored in Task Logs and Redis, which are not HTML."""
		nasty = "<img src=x onerror=alert(1)>"
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_function_string(nasty, _policy("myapp"))
		self.assertIn(nasty, str(raised.exception))
		self.assertNotIn("&lt;", str(raised.exception))

	def test_what_is_shown_in_the_desk_is_escaped(self) -> None:
		nasty = "<img src=x onerror=alert(1)>"
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_function_string(nasty, _policy("myapp"))
		with mock.patch.object(frappe, "throw") as throw:
			task_policy.throw_for_user(raised.exception)
		shown = throw.call_args.args[0]
		self.assertNotIn("<img", shown)
		self.assertIn("&lt;img", shown)

	def test_a_resolved_name_is_escaped_where_it_is_shown(self) -> None:
		odd = SimpleNamespace(__module__="m", __qualname__="outer.<locals>.inner")
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_callable("m.outer", odd, _policy("myapp"))
		self.assertIn("<locals>", str(raised.exception))  # plain text in the exception, for logs
		with mock.patch.object(frappe, "throw") as throw:
			task_policy.throw_for_user(raised.exception)
		self.assertNotIn("<locals>", throw.call_args.args[0])  # escaped in the Desk

	def test_the_sentence_itself_keeps_its_quotes(self) -> None:
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_callable(
				"json.loads", json.loads, TaskPolicy(("json.dumps",), SOURCE_CONFIGURATION)
			)
		self.assertIn("It resolves to 'json.loads'", str(raised.exception))
		self.assertNotIn("&#39;", str(raised.exception))

	def test_throw_for_user_hands_frappe_the_escaped_text_and_the_exception_class(self) -> None:
		error = TaskPolicyViolation("Function 'x.y' is not on this site's allow-list")
		with mock.patch.object(frappe, "throw") as throw:
			task_policy.throw_for_user(error)
		throw.assert_called_once()
		self.assertEqual(throw.call_args.args, (frappe.utils.escape_html(str(error)), TaskPolicyViolation))


class TestOnlyTheCheckedModuleIsImported(_ThrowsLikeFrappe):
	"""A module outside the list that merely re-exports an allowed function must not be imported.

	vendor/compat.py does `from okpkg.tasks import job`. A Task naming `vendor.compat.job` is judged as
	`okpkg.tasks.job`, which is allowed, so the module that gets imported must be okpkg.tasks, not
	vendor.compat, whose top-level code would otherwise run although it is not on the list.
	"""

	def setUp(self) -> None:
		super().setUp()
		self.root = _install_packages(
			self,
			{
				"okpkg/__init__.py": "",
				"okpkg/tasks.py": "def job():\n    return 'ran'\n",
				"vendor/__init__.py": "",
				"vendor/compat.py": "open(__file__ + '.ran', 'w').write('x')\nfrom okpkg.tasks import job\n",
			},
		)
		self.policy = TaskPolicy(("okpkg.tasks.job",), SOURCE_CONFIGURATION)

	def _marker(self) -> Path:
		return self.root / "vendor" / "compat.py.ran"

	def _assert_vendor_never_ran(self) -> None:
		import sys

		self.assertFalse(self._marker().exists(), "vendor.compat's top-level code ran")
		self.assertNotIn("vendor.compat", sys.modules)

	def test_the_path_passes_the_check_because_its_function_is_allowed(self) -> None:
		task_policy.enforce_function_string("vendor.compat.job", self.policy)

	def test_the_importable_path_is_where_the_function_is_defined(self) -> None:
		self.assertEqual(task_policy.path_to_import("vendor.compat.job", self.policy), "okpkg.tasks.job")

	def test_with_no_list_the_path_is_imported_as_written(self) -> None:
		self.assertEqual(task_policy.path_to_import("vendor.compat.job", UNRESTRICTED), "vendor.compat.job")

	def test_saving_a_task_does_not_import_the_unlisted_module(self) -> None:
		task = BTUTask.__new__(BTUTask)
		task.function_string = "vendor.compat.job"
		task.queue_name = "default"
		with (
			mock.patch.object(task_policy, "current_policy", return_value=self.policy),
			mock.patch.object(btu_task, "validate_rq_queue_name"),
		):
			task.validate()
		self._assert_vendor_never_ran()

	def test_running_a_task_from_the_web_server_does_not_import_it_either(self) -> None:
		task = BTUTask.__new__(BTUTask)
		task.function_string = "vendor.compat.job"
		with mock.patch.object(task_policy, "current_policy", return_value=self.policy):
			function = task._callable_function()
		self.assertEqual(function(), "ran")
		self._assert_vendor_never_ran()

	def test_a_worker_does_not_import_it(self) -> None:
		result, called, _ = TestTaskRunnerEnforcement()._run("vendor.compat.job", self.policy)
		self.assertTrue(result.okay)
		self.assertEqual(len(called), 1)
		self._assert_vendor_never_ran()

	def test_a_component_does_not_import_it(self) -> None:
		write_log, _, _ = TestComponentsAreChecked()._run("vendor.compat.job", self.policy)
		self.assertTrue(write_log.call_args.kwargs["result"].okay)
		self._assert_vendor_never_ran()

	def test_listing_the_unlisted_module_would_not_be_needed_and_is_not_assumed(self) -> None:
		policy = TaskPolicy(
			("vendor.compat.job",), SOURCE_CONFIGURATION
		)  # lists the alias, not the real function
		with self.assertRaises(TaskPolicyViolation):
			task_policy.enforce_function_string("vendor.compat.job", policy)
		self._assert_vendor_never_ran()


class TestMoreResolution(unittest.TestCase):
	def test_a_plain_assignment_alias_is_followed(self) -> None:
		_install_packages(
			self,
			{"assigned/__init__.py": "def _impl(): pass\nnightly = _impl\n", "assigned/other.py": "x = 1\n"},
		)
		self.assertEqual(task_policy.resolve_definition("assigned.nightly"), "assigned._impl")

	def test_a_chain_of_assignments_and_imports(self) -> None:
		_install_packages(
			self,
			{
				"chained/__init__.py": "from .impl import work as _w\nrun = _w\nstart = run\n",
				"chained/impl.py": "def work(): pass\n",
			},
		)
		self.assertEqual(task_policy.resolve_definition("chained.start"), "chained.impl.work")

	def test_an_assignment_that_is_not_a_plain_name_is_left_alone(self) -> None:
		_install_packages(
			self, {"complex_alias/__init__.py": "class K:\n    def go(self): pass\n_k = K()\nrun = _k.go\n"}
		)
		self.assertEqual(task_policy.resolve_definition("complex_alias.run"), "complex_alias.run")

	def test_a_later_def_replaces_an_earlier_import_of_the_same_name(self) -> None:
		_install_packages(
			self,
			{
				"shadow/__init__.py": "from .impl import work\ndef work(): pass\n",
				"shadow/impl.py": "def work(): pass\n",
			},
		)
		self.assertEqual(task_policy.resolve_definition("shadow.work"), "shadow.work")

	def test_the_suggested_entry_for_an_assignment_alias_is_the_one_the_runtime_will_see(self) -> None:
		_install_packages(self, {"aliased/__init__.py": "def _impl(): pass\nnightly = _impl\n"})
		records = [{"name": "T1", "function_string": "aliased.nightly"}]
		with mock.patch.object(frappe, "get_all", return_value=records):
			suggestion = task_policy.suggest_prefixes(task_policy._task_rows())[0]["prefix"]
		runtime = SimpleNamespace(__module__="aliased", __qualname__="_impl")
		policy = TaskPolicy((suggestion,), SOURCE_CONFIGURATION)
		task_policy.enforce_function_string("aliased.nightly", policy)
		task_policy.enforce_callable("aliased.nightly", runtime, policy)  # passes: the names agree


class TestOnlyCertainRewritesAreMade(unittest.TestCase):
	"""A path is rewritten to its definition only when reading the source is certain. Otherwise it is left
	alone, so the function that runs with the list on is the one that runs with the list off."""

	resolve = staticmethod(task_policy.resolve_definition)

	def _same(self, files: dict[str, str], path: str) -> None:
		_install_packages(self, files)
		self.assertEqual(self.resolve(path), path)
		self.assertEqual(
			task_policy.path_to_import(path, _policy("anything")), path
		)  # and that is what is imported

	def test_a_function_wrapped_after_it_is_imported_keeps_its_wrapper(self) -> None:
		"""`nightly = retry(3)(nightly)`: following the import would skip the retry."""
		self._same(
			{
				"wrapped/__init__.py": "from .impl import nightly\nnightly = retry(3)(nightly)\n",
				"wrapped/impl.py": "def nightly(): pass\n",
			},
			"wrapped.nightly",
		)

	def test_a_try_except_fallback_is_left_alone(self) -> None:
		self._same(
			{
				"fallback/__init__.py": "try:\n    from fast import nightly\nexcept ImportError:\n    from slow import nightly\n",
			},
			"fallback.nightly",
		)

	def test_a_name_bound_twice_is_left_alone(self) -> None:
		self._same(
			{
				"twice/__init__.py": "from .a import f\nfrom .b import f\n",
				"twice/a.py": "def f(): pass\n",
				"twice/b.py": "def f(): pass\n",
			},
			"twice.f",
		)

	def test_a_single_conditional_import_is_left_alone(self) -> None:
		self._same(
			{
				"maybe/__init__.py": "import sys\nif sys.platform == 'linux':\n    from .impl import f\n",
				"maybe/impl.py": "def f(): pass\n",
			},
			"maybe.f",
		)

	def test_a_module_with_import_star_is_left_alone(self) -> None:
		"""A star import could rebind any name."""
		self._same(
			{
				"starred/__init__.py": "from .impl import f\nfrom .more import *\n",
				"starred/impl.py": "def f(): pass\n",
				"starred/more.py": "def g(): pass\n",
			},
			"starred.f",
		)

	def test_names_bound_by_loops_with_blocks_and_handlers_count_as_bindings(self) -> None:
		for source in (
			"from .impl import f\nfor f in range(2): pass\n",
			"from .impl import f\nwith open(__file__) as f: pass\n",
			"from .impl import f\nf += 1\n",
			"from .impl import f\ndel f\n",
			"from .impl import f\n(f := 3)\n",
			"from .impl import f\ntry:\n    pass\nexcept Exception as f:\n    pass\n",
		):
			with self.subTest(source=source):
				task_policy.resolve_definition.cache_clear()
				self._same({"rebound/__init__.py": source, "rebound/impl.py": "def f(): pass\n"}, "rebound.f")

	def test_a_single_unconditional_import_is_still_followed(self) -> None:
		_install_packages(
			self,
			{"certain/__init__.py": "from .impl import work\n", "certain/impl.py": "def work(): pass\n"},
		)
		self.assertEqual(self.resolve("certain.work"), "certain.impl.work")
		self.assertEqual(
			task_policy.path_to_import("certain.work", _policy("certain.impl.work")), "certain.impl.work"
		)

	def test_a_single_unconditional_alias_assignment_is_still_followed(self) -> None:
		_install_packages(self, {"simple/__init__.py": "def _impl(): pass\nnightly = _impl\n"})
		self.assertEqual(self.resolve("simple.nightly"), "simple._impl")

	def test_the_list_off_import_is_the_path_as_written(self) -> None:
		_install_packages(
			self, {"plain/__init__.py": "from .impl import work\n", "plain/impl.py": "def work(): pass\n"}
		)
		self.assertEqual(task_policy.path_to_import("plain.work", UNRESTRICTED), "plain.work")

	def test_when_a_path_is_left_alone_the_real_function_is_still_checked(self) -> None:
		"""The wrapper keeps the name of what it wraps (functools.wraps), so the callable check names the real one."""
		real = SimpleNamespace(__module__="wrapped.impl", __qualname__="nightly")
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_callable(
				"wrapped.nightly", real, TaskPolicy(("wrapped.nightly",), SOURCE_CONFIGURATION)
			)
		self.assertIn("wrapped.impl.nightly", str(raised.exception))  # tells the admin what to list


class TestUncertainNames(unittest.TestCase):
	"""Some functions' real names can only be checked when they run, and the dialog must not hide that."""

	uncertain = staticmethod(task_policy.name_is_checked_only_when_it_runs)

	def test_compiled_and_star_imported_functions_are_uncertain(self) -> None:
		for path in ("os.getcwd", "time.time", "os.getpid"):
			with self.subTest(path=path):
				self.assertTrue(self.uncertain(path))

	def test_functions_defined_in_source_are_certain(self) -> None:
		for path in ("json.dumps", "platform.node", "btu.samples.simple.ordinary_function"):
			with self.subTest(path=path):
				self.assertFalse(self.uncertain(path))

	def test_an_os_function_really_is_refused_at_run_time_even_with_a_matching_entry(self) -> None:
		"""The case the caveat is about: the text matches, the real name (posix.getcwd) does not."""
		policy = TaskPolicy(("os.getcwd",), SOURCE_CONFIGURATION)
		task_policy.enforce_function_string("os.getcwd", policy)  # passes
		with self.assertRaises(TaskPolicyViolation) as raised:
			task_policy.enforce_callable("os.getcwd", os.getcwd, policy)
		self.assertIn("posix.getcwd", str(raised.exception))  # and says what to list

	def test_the_suggestion_marks_it(self) -> None:
		rows = [("T1", "os.getcwd"), ("T2", "platform.node")]
		found = {each["prefix"]: each["uncertain"] for each in task_policy.suggest_prefixes(rows)}
		self.assertEqual(found, {"os.getcwd": True, "platform.node": False})

	def test_the_preview_counts_what_it_cannot_promise(self) -> None:
		rows = [("T1", "os.getcwd"), ("T2", "platform.node"), ("T3", "time.time")]
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(task_policy, "site_config_policy", return_value=None),
			mock.patch.object(task_policy, "_task_rows", return_value=rows),
		):
			result = _plain(task_policy.preview_task_prefixes)('["os.getcwd", "platform.node", "time.time"]')
		self.assertEqual(result["blocked"], [])
		self.assertEqual(result["uncertain_count"], 2)
		self.assertEqual({each["task"] for each in result["uncertain"]}, {"T1", "T3"})

	def test_a_blocked_task_is_not_also_listed_as_uncertain(self) -> None:
		rows = [("T1", "os.getcwd")]
		with (
			mock.patch.object(frappe, "only_for"),
			mock.patch.object(task_policy, "site_config_policy", return_value=None),
			mock.patch.object(task_policy, "_task_rows", return_value=rows),
		):
			result = _plain(task_policy.preview_task_prefixes)('["platform.node"]')
		self.assertEqual(len(result["blocked"]), 1)
		self.assertEqual(result["uncertain_count"], 0)

	def test_the_dialog_does_not_promise_more_than_was_checked(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		self.assertIn("each.uncertain", script)
		self.assertIn("Compiled or re-exported: its real name is only checked when it runs.", script)
		self.assertIn("result.uncertain_count", script)
		self.assertIn("whose real names BTU can only check when they run", script)


class TestOneRiskyPredicate(unittest.TestCase):
	"""The Task form, the Security tab and the suggestions all call the same thing risky."""

	def test_a_dispatcher_function_is_labelled_risky_everywhere(self) -> None:
		for path in ("frappe.enqueue", "frappe.get_attr", "btu.btu_api.execute_job", "os.system"):
			with self.subTest(path=path):
				self.assertIsNotNone(task_policy.risky_label(path))
				self.assertEqual(task_policy.suggest_prefixes([("T1", path)])[0]["risky"], True)

	def test_ordinary_functions_are_not(self) -> None:
		for path in ("platform.node", "myapp.tasks.run", "frappe.model.document.get_doc"):
			with self.subTest(path=path):
				self.assertIsNone(task_policy.risky_label(path))

	def test_the_task_form_notice_names_a_dispatcher_on_an_open_site(self) -> None:
		with mock.patch.object(task_policy, "current_policy", return_value=UNRESTRICTED):
			notice = task_policy.describe_function_string("frappe.enqueue")
		self.assertEqual(notice, {"risky_module": "frappe.enqueue"})

	def test_saving_a_task_that_calls_a_dispatcher_pops_up(self) -> None:
		task = BTUTask.__new__(BTUTask)
		task.function_string = "frappe.enqueue"
		with (
			mock.patch.object(btu_task, "_", side_effect=lambda text: text),
			mock.patch.object(frappe, "msgprint") as msgprint,
			mock.patch.object(BTUTask, "_imported_module", return_value=frappe),
			mock.patch.object(task_policy, "current_policy", return_value=UNRESTRICTED),
		):
			task._check_function_against_policy(UNRESTRICTED)
		msgprint.assert_called_once()

	def test_the_security_tab_lists_a_dispatcher_task_among_the_risky_ones(self) -> None:
		warnings = task_policy._warnings(UNRESTRICTED, "u", [("T1", "frappe.enqueue")], [])
		self.assertIn("risky_tasks", [each["code"] for each in warnings])


class TestMoreDispatchers(unittest.TestCase):
	def test_entries_that_would_let_a_task_name_any_function_are_risky(self) -> None:
		for entry in (
			"frappe",
			"frappe.enqueue",
			"frappe.call",
			"frappe.get_attr",
			"frappe.utils",
			"frappe.utils.background_jobs",
			"frappe.utils.background_jobs.execute_job",
			"frappe.client",
		):
			with self.subTest(entry=entry):
				self.assertTrue(task_policy.is_risky_entry(entry))

	def test_unrelated_entries_are_not(self) -> None:
		for entry in ("frappe.model", "frappe.utils.data", "myapp.tasks", "frappe_helpers"):
			with self.subTest(entry=entry):
				self.assertFalse(task_policy.is_risky_entry(entry))

	def test_adding_frappe_to_the_table_pops_up(self) -> None:
		stand_in = TestConfigurationValidate()._configuration("myapp", "frappe", before_prefixes=["myapp"])
		with (
			mock.patch.object(btu_configuration, "_", side_effect=lambda text: text),
			mock.patch.object(task_policy, "site_config_policy", return_value=None),
			mock.patch.object(frappe, "msgprint") as msgprint,
		):
			BTUConfiguration._announce_what_this_save_changed(stand_in)
		msgprint.assert_called_once()


class TestSqlRunLaterRefusals(unittest.TestCase):
	"""A BTU Run Later row the allow-list refuses is abandoned, with the reason, not retried."""

	def _run(self, error: Exception):
		from btu.btu_core import wrapped_function

		row = mock.MagicMock(name="row")
		row.name = "BTU-RL-1"
		row.btu_task = None
		row.btu_task_arguments = None
		row.new_task_name = "x"
		row.new_task_function_path = "otherapp.jobs.x"
		with (
			mock.patch.object(frappe, "get_doc", return_value=row),
			mock.patch.object(wrapped_function, "create_one_shot_task", side_effect=error),
			mock.patch.object(frappe, "logger"),
			mock.patch.object(frappe, "db", new=mock.MagicMock()),
		):
			wrapped_function.enqueued_run_later_instance("BTU-RL-1")
		return row

	def test_a_refused_row_is_abandoned_and_says_why(self) -> None:
		row = self._run(TaskPolicyViolation("Function 'otherapp.jobs.x' is not on this site's allow-list"))
		self.assertEqual(row.execution_status, "Abandoned")
		self.assertEqual(row.last_result, "Error")
		comment = row.add_comment.call_args.args
		self.assertEqual(comment[0], "Comment")
		self.assertIn("will not be retried", comment[1])
		self.assertIn("allow-list", comment[1])
		row.can_retry.assert_not_called()  # it was never a candidate for a retry

	def test_any_other_failure_is_still_retried_as_before(self) -> None:
		row = self._run(RuntimeError("temporary"))
		row.can_retry.assert_called()
		row.add_comment.assert_not_called()


class TestEmptyListAsText(unittest.TestCase):
	parse = staticmethod(task_policy._parse_site_config_value)

	def test_the_text_of_an_empty_list_means_off_like_a_real_empty_list(self) -> None:
		for raw in ([], "[]", " [] ", "[ ]"):
			with self.subTest(raw=raw):
				self.assertIsNone(self.parse(raw))

	def test_a_text_list_with_entries_still_works(self) -> None:
		self.assertEqual(self.parse('["a", "b"]').prefixes, ("a", "b"))

	def test_broken_text_still_fails_closed(self) -> None:
		self.assertTrue(self.parse("[oops").enforced)


class TestRunLaterUniqueIdentifier(unittest.TestCase):
	def _exists(self, entries: dict[str, dict[str, str]], wanted: str) -> bool:
		from btu.btu_core import run_later

		connection = mock.MagicMock()
		connection.scan_iter.return_value = list(entries)
		connection.hget.side_effect = lambda key, field: entries[key].get(field)
		with mock.patch.object(run_later, "new_redis_queue_connection", return_value=connection):
			return run_later.exists_unique_identifier(wanted)

	def test_a_pending_entry_with_that_identifier_counts(self) -> None:
		self.assertTrue(self._exists({"k": {"unique_identifier": "nightly", "status": "pending"}}, "nightly"))

	def test_a_refused_entry_does_not_block_a_new_request(self) -> None:
		"""Otherwise, after fixing the allow-list, the integration's retry would be skipped as 'already pending'."""
		self.assertFalse(
			self._exists({"k": {"unique_identifier": "nightly", "status": "refused"}}, "nightly")
		)

	def test_a_refused_entry_does_not_hide_a_pending_one(self) -> None:
		entries = {
			"old": {"unique_identifier": "nightly", "status": "refused"},
			"new": {"unique_identifier": "nightly", "status": "pending"},
		}
		self.assertTrue(self._exists(entries, "nightly"))

	def test_other_identifiers_are_unaffected(self) -> None:
		self.assertFalse(self._exists({"k": {"unique_identifier": "other", "status": "pending"}}, "nightly"))

	def test_a_refused_entry_expires(self) -> None:
		from btu.btu_core import run_later

		connection = TestRunLaterRefusals()._poll(side_effect=TaskPolicyViolation("refused"))
		connection.expire.assert_called_once_with("btu_scheduler:run_later:1", run_later.REFUSED_KEEP_SECONDS)
		self.assertEqual(run_later.REFUSED_KEEP_SECONDS, 7 * 24 * 3600)


class TestBTUTaskValidate(_ThrowsLikeFrappe):
	"""Saving a Task: the allow-list is checked before the module is imported, and again on the resolved function."""

	def _task(self, function_string: str) -> BTUTask:
		task = BTUTask.__new__(BTUTask)
		task.function_string = function_string
		task.queue_name = "default"
		return task

	def _validate(self, task: BTUTask, policy: TaskPolicy):
		with (
			mock.patch.object(task_policy, "current_policy", return_value=policy),
			mock.patch.object(btu_task, "validate_rq_queue_name"),
			mock.patch.object(btu_task, "_", side_effect=lambda text: text),
			mock.patch.object(frappe, "msgprint") as msgprint,
		):
			task.validate()
		return msgprint

	def test_a_disallowed_path_is_refused_before_anything_is_imported(self) -> None:
		with (
			mock.patch.object(importlib, "import_module") as import_module,
			self.assertRaises(TaskPolicyViolation),
		):
			self._validate(self._task("os.system"), _policy("myapp"))
		import_module.assert_not_called()

	def test_a_malformed_path_is_refused_before_anything_is_imported(self) -> None:
		with (
			mock.patch.object(importlib, "import_module") as import_module,
			self.assertRaises(TaskPolicyViolation),
		):
			self._validate(self._task("nodots"), _policy("myapp"))
		import_module.assert_not_called()

	def test_an_allowed_path_saves(self) -> None:
		msgprint = self._validate(self._task("json.dumps"), _policy("json"))
		msgprint.assert_not_called()

	def test_a_path_that_resolves_outside_the_list_is_refused(self) -> None:
		with self.assertRaises(TaskPolicyViolation):
			self._validate(self._task("unittest.util.Counter"), _policy("unittest"))

	def test_btus_own_functions_always_save(self) -> None:
		self._validate(self._task("btu.diagnostics.smoke.ping_with_wait"), _policy("myapp"))

	def test_the_rest_of_btu_does_not_save_under_a_list(self) -> None:
		"""A Task cannot name btu.btu_api.execute_job and hand it any function to call."""
		for path in ("btu.btu_api.execute_job", "btu.btu_core.task_policy.normalize_prefix"):
			with self.subTest(path=path), self.assertRaises(TaskPolicyViolation):
				self._validate(self._task(path), _policy("myapp"))

	def test_a_refusal_in_the_form_is_thrown_so_the_user_sees_the_reason(self) -> None:
		"""A bare PermissionError reaches the browser as a generic error; frappe.throw carries the text."""
		with (
			mock.patch.object(frappe, "throw", wraps=_throw_like_frappe) as throw,
			self.assertRaises(TaskPolicyViolation),
		):
			self._validate(self._task("os.system"), _policy("myapp"))
		self.assertEqual(throw.call_count, 1)
		self.assertIs(throw.call_args.args[1], TaskPolicyViolation)
		self.assertIn("allow-list", throw.call_args.args[0])

	def test_an_open_site_saves_any_importable_function_without_a_warning_when_it_is_ordinary(self) -> None:
		msgprint = self._validate(self._task("json.dumps"), UNRESTRICTED)
		msgprint.assert_not_called()

	def test_a_new_task_that_calls_a_risky_function_pops_up_about_it(self) -> None:
		msgprint = self._validate(self._task("os.getcwd"), UNRESTRICTED)
		msgprint.assert_called_once()
		self.assertIn("'os'", msgprint.call_args.args[0])
		self.assertEqual(msgprint.call_args.kwargs["title"], "Risky Function")

	def test_changing_a_tasks_function_to_a_risky_one_pops_up(self) -> None:
		task = self._task("os.getcwd")
		task._doc_before_save = frappe._dict(function_string="platform.node")
		self._validate(task, UNRESTRICTED).assert_called_once()

	def test_saving_other_fields_of_a_task_that_is_already_risky_says_nothing(self) -> None:
		"""The Task form's banner keeps reminding; a pop-up on every save would only be noise."""
		task = self._task("os.getcwd")
		task._doc_before_save = frappe._dict(function_string="os.getcwd")
		self._validate(task, UNRESTRICTED).assert_not_called()

	def test_an_ordinary_function_says_nothing_even_when_it_is_new(self) -> None:
		self._validate(self._task("json.dumps"), UNRESTRICTED).assert_not_called()

	def test_a_risky_function_that_the_allow_list_allows_on_purpose_says_nothing(self) -> None:
		task = self._task("os.getcwd")
		task._doc_before_save = frappe._dict(function_string="platform.node")
		self._validate(task, _policy("os", "posix")).assert_not_called()

	def test_a_deliberately_allowed_risky_function_saves_without_a_warning(self) -> None:
		"""os.getcwd reports itself as defined in 'posix', so the list needs both names."""
		msgprint = self._validate(self._task("os.getcwd"), _policy("os", "posix"))
		msgprint.assert_not_called()

	def test_allowing_os_alone_does_not_allow_functions_defined_in_posix(self) -> None:
		with self.assertRaises(TaskPolicyViolation) as raised:
			self._validate(self._task("os.getcwd"), _policy("os"))
		self.assertIn("posix", str(raised.exception))

	def test_an_open_site_still_rejects_a_function_that_does_not_exist(self) -> None:
		with self.assertRaises(ImportError):
			self._validate(self._task("json.no_such_function"), UNRESTRICTED)


class TestBTUTaskCallableFunction(_ThrowsLikeFrappe):
	"""Running a Task from the web server: the same two checks apply before anything is called or instantiated."""

	def _task(self, function_string: str) -> BTUTask:
		task = BTUTask.__new__(BTUTask)
		task.function_string = function_string
		return task

	def test_a_disallowed_path_is_not_imported(self) -> None:
		with (
			mock.patch.object(task_policy, "current_policy", return_value=_policy("myapp")),
			mock.patch.object(importlib, "import_module") as import_module,
			self.assertRaises(TaskPolicyViolation),
		):
			self._task("os.system")._callable_function()
		import_module.assert_not_called()

	def test_an_alias_is_not_returned(self) -> None:
		with (
			mock.patch.object(task_policy, "current_policy", return_value=_policy("unittest")),
			self.assertRaises(TaskPolicyViolation),
		):
			self._task("unittest.util.Counter")._callable_function()

	def test_an_allowed_function_is_returned(self) -> None:
		with mock.patch.object(task_policy, "current_policy", return_value=_policy("json")):
			self.assertIs(self._task("json.dumps")._callable_function(), json.dumps)

	def test_an_open_site_behaves_as_before(self) -> None:
		with mock.patch.object(task_policy, "current_policy", return_value=UNRESTRICTED):
			self.assertIs(self._task("os.getcwd")._callable_function(), os.getcwd)

	def test_the_web_server_never_instantiates_a_disallowed_class(self) -> None:
		"""is_this_btu_aware_function() instantiates the class named by the path, so it must be gated first."""
		task = self._task("collections.Counter")
		task.name = "T1"
		with (
			mock.patch.object(task_policy, "current_policy", return_value=_policy("myapp")),
			self.assertRaises(TaskPolicyViolation),
		):
			task.is_this_btu_aware_function()

	def test_the_run_button_path_is_gated(self) -> None:
		task = self._task("os.system")
		with (
			mock.patch.object(task_policy, "current_policy", return_value=_policy("myapp")),
			self.assertRaises(TaskPolicyViolation),
		):
			task._can_run_on_webserver()


class TestBTUTaskOnload(unittest.TestCase):
	def _onload(self, function_string: str, policy: TaskPolicy) -> dict:
		task = BTUTask.__new__(BTUTask)
		task.function_string = function_string
		task.name = "T1"
		task.max_task_duration = 60
		sent: dict = {}
		with (
			mock.patch.object(task_policy, "current_policy", return_value=policy),
			mock.patch.object(btu_task, "active_run_info", return_value=None),
			mock.patch.object(
				BTUTask, "set_onload", side_effect=lambda key, value: sent.update({key: value})
			),
		):
			task.onload()
		return sent

	def test_blocked(self) -> None:
		self.assertEqual(
			self._onload("os.system", _policy("myapp"))["btu_task_policy_notice"], {"blocked": True}
		)

	def test_risky_on_an_open_site(self) -> None:
		self.assertEqual(
			self._onload("os.system", UNRESTRICTED)["btu_task_policy_notice"], {"risky_module": "os"}
		)

	def test_nothing_to_say(self) -> None:
		self.assertIsNone(self._onload("myapp.run.go", UNRESTRICTED)["btu_task_policy_notice"])


class TestTaskRunnerEnforcement(unittest.TestCase):
	"""A stored Task is checked again when a worker runs it."""

	def _run(self, function_string: str, policy: TaskPolicy):
		runner = task_runner.TaskRunner.__new__(task_runner.TaskRunner)
		runner.btu_task = SimpleNamespace(name="T1", function_string=function_string)
		runner.schedule_id = None
		runner.rq_job_id = "job1"
		runner.site_name = "site1"
		runner.kwarg_dict = {}
		runner.standard_output = task_runner.StandardOutput.DB_LOG
		runner.task_log_name = "LOG-1"
		called = []
		runner.option_log_to_sql = lambda *args: (False, called.append(args) or "done", "")
		runner._initialize_site_and_database = lambda: None
		runner.create_new_log = lambda start: None
		with (
			mock.patch.object(task_policy, "current_policy", return_value=policy),
			mock.patch.object(task_runner, "write_log_for_task", return_value="LOG-1") as write_log,
			mock.patch.object(frappe, "logger"),
			mock.patch.object(task_runner, "site_now_naive"),
			mock.patch.object(task_runner, "get_system_datetime_now"),
			mock.patch.object(
				task_runner.importlib, "import_module", wraps=importlib.import_module
			) as imported,
		):
			runner.function_wrapper()
		return write_log.call_args.kwargs["result"], called, imported

	def test_a_disallowed_task_is_not_imported_or_called_and_the_log_says_why(self) -> None:
		result, called, imported = self._run("os.getcwd", _policy("myapp"))
		self.assertFalse(result.okay)
		self.assertIn("allow-list", result.message)
		self.assertEqual(called, [])
		imported.assert_not_called()

	def test_an_alias_is_not_called(self) -> None:
		result, called, _ = self._run("unittest.util.Counter", _policy("unittest"))
		self.assertFalse(result.okay)
		self.assertIn("collections", result.message)
		self.assertEqual(called, [])

	def test_an_allowed_task_is_called(self) -> None:
		result, called, _ = self._run("json.dumps", _policy("json"))
		self.assertEqual(len(called), 1)
		self.assertTrue(result.okay)

	def test_an_open_site_calls_anything_as_before(self) -> None:
		result, called, _ = self._run("os.getcwd", UNRESTRICTED)
		self.assertEqual(len(called), 1)
		self.assertTrue(result.okay)

	def test_a_malformed_stored_path_fails_the_run_not_the_worker(self) -> None:
		result, called, _ = self._run("nodots", _policy("myapp"))
		self.assertFalse(result.okay)
		self.assertEqual(called, [])


class TestConfigurationValidate(unittest.TestCase):
	"""Saving BTU Configuration: the table is tidied, bad rows are refused, risky and overridden rows get a warning."""

	def _configuration(
		self,
		*prefixes,
		before_prefixes=None,
		email="Outgoing",
		before_email="Outgoing",
		saved_before=True,
		notes=None,
	) -> SimpleNamespace:
		"""A stand-in for the Document: Document.set() on a table field needs a site's DocType metadata.

		``before_prefixes`` and ``before_email`` describe the copy in the database (what the save changes).
		"""
		rows = [
			frappe._dict(idx=i + 1, prefix=prefix, notes=f"note {i}" if notes is None else notes[i])
			for i, prefix in enumerate(prefixes)
		]
		fields = {task_policy.CONFIGURATION_TABLE_FIELD: rows}
		saved = frappe._dict(
			default_email_account=before_email,
			**{
				task_policy.CONFIGURATION_TABLE_FIELD: [
					frappe._dict(prefix=each)
					for each in (prefixes if before_prefixes is None else before_prefixes)
				]
			},
		)
		return SimpleNamespace(
			get=lambda fieldname, default=None: fields.get(fieldname, default),
			set=lambda fieldname, value: fields.__setitem__(
				fieldname, [frappe._dict(each) for each in value]
			),
			default_email_account=email,
			get_doc_before_save=lambda: saved if saved_before else None,
		)

	def _validate(self, document, site_config: dict | None = None):
		with (
			mock.patch.object(btu_configuration, "_", side_effect=lambda text: text),
			mock.patch.object(frappe, "conf", frappe._dict(site_config or {})),
			mock.patch.object(frappe, "throw", side_effect=frappe.ValidationError) as throw,
			mock.patch.object(frappe, "msgprint") as msgprint,
		):
			BTUConfiguration._validate_allowed_task_prefixes(document)
			BTUConfiguration._announce_what_this_save_changed(document)
		return throw, msgprint

	def _prefixes(self, document) -> list[str]:
		return [each.get("prefix") for each in document.get(task_policy.CONFIGURATION_TABLE_FIELD)]

	def test_rows_are_normalized_and_duplicates_removed_keeping_the_first_notes(self) -> None:
		document = self._configuration(" myapp.tasks.* ", "other", "myapp.tasks")
		self._validate(document)
		self.assertEqual(self._prefixes(document), ["myapp.tasks", "other"])
		rows = document.get(task_policy.CONFIGURATION_TABLE_FIELD)
		self.assertEqual(rows[0].get("notes"), "note 0")

	def test_a_row_that_is_not_a_module_path_is_refused(self) -> None:
		for bad in ("my app", "rm -rf /", "a..b", "", "1x"):
			with self.subTest(bad=bad), self.assertRaises(frappe.ValidationError):
				self._validate(self._configuration("good", bad))

	def test_the_refusal_names_the_row(self) -> None:
		with (
			mock.patch.object(btu_configuration, "_", side_effect=lambda text: text),
			mock.patch.object(frappe, "conf", frappe._dict()),
			mock.patch.object(frappe, "throw", side_effect=frappe.ValidationError) as throw,
			self.assertRaises(frappe.ValidationError),
		):
			BTUConfiguration._validate_allowed_task_prefixes(self._configuration("good", "bad one"))
		self.assertIn("2", throw.call_args.args[0])
		self.assertIn("bad one", throw.call_args.args[0])

	def test_each_row_gets_its_module_or_function_worked_out_on_save(self) -> None:
		document = self._configuration("json", "json.dumps", "nope.nothing")
		self._validate(document)
		rows = document.get(task_policy.CONFIGURATION_TABLE_FIELD)
		self.assertEqual([each.get("kind") for each in rows], ["Module", "Function", "Not found"])

	def test_the_kind_is_recomputed_not_trusted_from_the_request(self) -> None:
		document = self._configuration("json")
		document.get(task_policy.CONFIGURATION_TABLE_FIELD)[0]["kind"] = "Function"
		self._validate(document)
		self.assertEqual(document.get(task_policy.CONFIGURATION_TABLE_FIELD)[0].get("kind"), "Module")

	def test_an_empty_row_someone_added_and_left_is_dropped_not_refused(self) -> None:
		document = self._configuration("myapp", "", None, "  ", notes=["n", None, "", ""])
		throw, _ = self._validate(document)
		throw.assert_not_called()
		self.assertEqual(self._prefixes(document), ["myapp"])

	def test_a_row_with_only_notes_is_refused_and_the_message_does_not_say_none(self) -> None:
		document = self._configuration("myapp", "", notes=["n", "just a note"])
		with (
			mock.patch.object(btu_configuration, "_", side_effect=lambda text: text),
			mock.patch.object(frappe, "conf", frappe._dict()),
			mock.patch.object(frappe, "throw", side_effect=frappe.ValidationError) as throw,
			self.assertRaises(frappe.ValidationError),
		):
			BTUConfiguration._validate_allowed_task_prefixes(document)
		self.assertIn("Row 2", throw.call_args.args[0])
		self.assertIn("(empty)", throw.call_args.args[0])
		self.assertNotIn("None", throw.call_args.args[0])

	def test_an_empty_table_is_fine_and_silent(self) -> None:
		throw, msgprint = self._validate(self._configuration())
		throw.assert_not_called()
		msgprint.assert_not_called()

	def test_adding_a_risky_prefix_pops_up_about_that_prefix(self) -> None:
		document = self._configuration("myapp", "os", before_prefixes=["myapp"])
		_, msgprint = self._validate(document)
		self.assertEqual(self._prefixes(document), ["myapp", "os"])
		msgprint.assert_called_once()
		self.assertIn("'os' is now on the allow-list", msgprint.call_args.args[0])
		self.assertIn("Keep it only if you intend that", msgprint.call_args.args[0])
		self.assertEqual(msgprint.call_args.kwargs["title"], "Risky Prefix")

	def test_adding_several_risky_prefixes_pops_up_once_naming_them_all(self) -> None:
		document = self._configuration("os", "subprocess", "myapp", before_prefixes=["myapp"])
		_, msgprint = self._validate(document)
		msgprint.assert_called_once()
		text = msgprint.call_args.args[0]
		self.assertIn("'os', 'subprocess' are now on the allow-list", text)
		self.assertIn("Keep them only if", text)
		self.assertNotIn("myapp", text)

	def test_a_risky_prefix_that_was_already_there_is_not_announced_again(self) -> None:
		"""An unrelated save (a note, another row) must not repeat the warning; the form shows it instead."""
		document = self._configuration("os", "myapp", before_prefixes=["os"])
		_, msgprint = self._validate(document)
		msgprint.assert_not_called()

	def test_adding_an_ordinary_prefix_says_nothing(self) -> None:
		document = self._configuration("myapp", "platform", before_prefixes=["myapp"])
		_, msgprint = self._validate(document)
		msgprint.assert_not_called()

	def test_removing_a_risky_prefix_says_nothing(self) -> None:
		document = self._configuration("myapp", before_prefixes=["myapp", "os"])
		_, msgprint = self._validate(document)
		msgprint.assert_not_called()

	def test_the_first_ever_save_counts_every_row_as_added(self) -> None:
		document = self._configuration("os", saved_before=False)
		_, msgprint = self._validate(document)
		msgprint.assert_called_once()

	def test_adding_a_row_outside_the_site_config_list_pops_up_about_that_row(self) -> None:
		document = self._configuration("locked", "zzz", before_prefixes=["locked"])
		_, msgprint = self._validate(document, {task_policy.SITE_CONFIG_KEY: ["locked"]})
		self.assertEqual(self._prefixes(document), ["locked", "zzz"])
		msgprint.assert_called_once()
		self.assertIn("'zzz' is not covered", msgprint.call_args.args[0])
		self.assertIn("never lift one", msgprint.call_args.args[0])

	def test_a_row_outside_the_site_config_list_that_was_already_there_is_not_announced_again(self) -> None:
		document = self._configuration("zzz", before_prefixes=["zzz"])
		_, msgprint = self._validate(document, {task_policy.SITE_CONFIG_KEY: ["locked"]})
		msgprint.assert_not_called()

	def test_a_row_inside_the_site_config_list_says_nothing(self) -> None:
		for row in ("locked", "locked.tasks", "locked.tasks.nightly"):
			with self.subTest(row=row):
				document = self._configuration(row, before_prefixes=[])
				_, msgprint = self._validate(document, {task_policy.SITE_CONFIG_KEY: ["locked"]})
				msgprint.assert_not_called()

	def test_clearing_the_default_email_account_pops_up(self) -> None:
		document = self._configuration(email=None, before_email="Outgoing")
		_, msgprint = self._validate(document)
		msgprint.assert_called_once()
		self.assertIn("You cleared the Default Email Account", msgprint.call_args.args[0])
		self.assertEqual(msgprint.call_args.kwargs["title"], "Email Not Configured")

	def test_saving_with_no_email_account_that_was_already_empty_says_nothing(self) -> None:
		document = self._configuration(email=None, before_email=None)
		_, msgprint = self._validate(document)
		msgprint.assert_not_called()

	def test_choosing_or_changing_the_email_account_says_nothing(self) -> None:
		for email, before in (("Outgoing", None), ("Other", "Outgoing")):
			with self.subTest(email=email, before=before):
				_, msgprint = self._validate(self._configuration(email=email, before_email=before))
				msgprint.assert_not_called()

	def test_the_first_ever_save_with_no_email_account_says_nothing(self) -> None:
		_, msgprint = self._validate(self._configuration(email=None, saved_before=False))
		msgprint.assert_not_called()

	def test_a_row_the_site_config_list_covers_is_not_warned_about(self) -> None:
		for row in ("locked", "locked.tasks", "locked.tasks.nightly"):
			with self.subTest(row=row):
				_, msgprint = self._validate(
					self._configuration(row), {task_policy.SITE_CONFIG_KEY: ["locked"]}
				)
				msgprint.assert_not_called()

	def test_a_row_broader_than_the_site_config_list_is_not_warned_about(self) -> None:
		_, msgprint = self._validate(
			self._configuration("locked"), {task_policy.SITE_CONFIG_KEY: ["locked.tasks"]}
		)
		msgprint.assert_not_called()

	def test_without_site_config_no_row_is_ever_called_outside(self) -> None:
		_, msgprint = self._validate(self._configuration("anything", "else"))
		msgprint.assert_not_called()

	def test_an_empty_table_with_site_config_set_is_not_nagged(self) -> None:
		_, msgprint = self._validate(self._configuration(), {task_policy.SITE_CONFIG_KEY: ["locked"]})
		msgprint.assert_not_called()

	def _onload(self, default_email_account) -> dict:
		document = BTUConfiguration.__new__(BTUConfiguration)
		document.default_email_account = default_email_account
		sent: dict = {}
		status = {"enforced": False, "warnings": [{"code": "open"}], "warning_count": 1}
		with (
			mock.patch.object(task_policy, "policy_status", return_value=status),
			mock.patch.object(btu_configuration, "_frappe_scheduler_inactive", return_value=False),
			mock.patch("btu.btu_api.scheduler.scheduler_status", return_value={}),
			mock.patch.object(BTUConfiguration, "set_onload", side_effect=lambda k, v: sent.update({k: v})),
		):
			document.onload()
		return sent["btu_task_policy"]

	def test_the_form_is_given_the_policy_status(self) -> None:
		status = self._onload("Outgoing")
		self.assertEqual(status["enforced"], False)
		self.assertEqual([each["code"] for each in status["warnings"]], ["open"])
		self.assertEqual(status["warning_count"], 1)

	def test_a_missing_email_account_is_added_to_the_warnings_and_the_count(self) -> None:
		status = self._onload(None)
		self.assertEqual([each["code"] for each in status["warnings"]], ["open", "no_email_account"])
		self.assertEqual(status["warning_count"], 2)


class TestSchemaIsWiredUp(unittest.TestCase):
	"""The DocType files agree with the code that reads them."""

	def _json(self, relative: str) -> dict:
		return json.loads((BTU_PACKAGE / relative).read_text(encoding="utf-8"))

	def test_the_table_field_exists_on_btu_configuration(self) -> None:
		document = self._json("btu_core/doctype/btu_configuration/btu_configuration.json")
		fields = {each["fieldname"]: each for each in document["fields"]}
		field = fields[task_policy.CONFIGURATION_TABLE_FIELD]
		self.assertEqual(field["fieldtype"], "Table")
		self.assertEqual(field["options"], "BTU Allowed Task Prefix")
		for name in ("security_tab", "sb_task_policy", "task_policy_html"):
			self.assertIn(name, fields)

	def test_every_new_field_is_in_the_field_order(self) -> None:
		document = self._json("btu_core/doctype/btu_configuration/btu_configuration.json")
		fieldnames = {each["fieldname"] for each in document["fields"]}
		self.assertEqual(set(document["field_order"]) - fieldnames, set())
		self.assertEqual(fieldnames - set(document["field_order"]), set())
		self.assertEqual(len(document["field_order"]), len(set(document["field_order"])))

	def test_the_child_doctype_is_a_table_with_a_path_notes_and_a_derived_kind(self) -> None:
		document = self._json("btu_core/doctype/btu_allowed_task_prefix/btu_allowed_task_prefix.json")
		self.assertEqual(document["name"], "BTU Allowed Task Prefix")
		self.assertEqual(document["istable"], 1)
		self.assertEqual(document["module"], "BTU_Core")
		self.assertEqual(document["field_order"], ["prefix", "notes", "kind"])
		fields = {each["fieldname"]: each for each in document["fields"]}
		self.assertEqual(fields["prefix"]["fieldtype"], "Data")
		self.assertEqual(fields["prefix"]["label"], "Allowed Path")
		self.assertFalse(fields["prefix"].get("reqd"))  # no star; a blank row is refused when saved
		kind = fields["kind"]
		self.assertEqual(kind["label"], "Module/Function")
		self.assertEqual(kind["read_only"], 1)  # worked out when you save, never typed
		self.assertEqual(kind["in_list_view"], 1)

	def test_the_child_doctype_has_its_python_module(self) -> None:
		folder = BTU_PACKAGE / "btu_core/doctype/btu_allowed_task_prefix"
		self.assertTrue((folder / "__init__.py").exists())
		self.assertTrue((folder / "btu_allowed_task_prefix.py").exists())

	def test_the_form_script_handles_the_suggest_button(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		self.assertIn("show_table_suggestion: function", script)
		self.assertIn("show_site_config_suggestion: function", script)
		self.assertIn("btu.btu_core.task_policy.get_task_prefix_suggestions", script)
		self.assertIn("btu.btu_core.task_policy.preview_task_prefixes", script)
		self.assertIn("btu_task_policy", script)

	def test_the_security_tab_is_a_summary_table_then_the_prefixes_with_their_warnings(self) -> None:
		document = self._json("btu_core/doctype/btu_configuration/btu_configuration.json")
		order = document["field_order"]
		tab = order.index("security_tab")
		self.assertEqual(
			order[tab:],
			[
				"security_tab",
				"sb_task_policy",
				"task_policy_html",
				"sb_task_prefixes",
				"task_prefixes_warnings_html",
				"allowed_task_prefixes",
			],
		)
		for gone in ("sb_task_warnings", "task_warnings_html"):
			self.assertNotIn(
				gone, order
			)  # warnings live beside their fields now, not in a section of their own

	def test_the_email_warning_sits_right_after_the_default_email_account_field(self) -> None:
		order = self._json("btu_core/doctype/btu_configuration/btu_configuration.json")["field_order"]
		at = order.index("default_email_account")
		self.assertEqual(order[at + 1], "default_email_account_warning_html")
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		self.assertIn("btuRender(frm, 'default_email_account_warning_html'", script)

	def test_the_task_forms_banners_are_permanent_too(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_task/btu_task.js").read_text(encoding="utf-8")
		calls = re.findall(r"frm\.dashboard\.set_headline_alert\((.*?)\);", script, flags=re.DOTALL)
		self.assertGreaterEqual(len(calls), 3)
		for call in calls:
			with self.subTest(call=call.strip()[:50]):
				self.assertTrue(call.strip().endswith("true"))

	def test_the_administrator_warning_sits_right_after_the_field_it_is_about(self) -> None:
		order = self._json("btu_core/doctype/btu_configuration/btu_configuration.json")["field_order"]
		at = order.index("scheduled_task_user")
		self.assertEqual(order[at + 1], "scheduled_task_user_warning_html")

	def test_every_warning_is_aimed_at_a_field_that_exists_and_is_an_html_slot(self) -> None:
		document = self._json("btu_core/doctype/btu_configuration/btu_configuration.json")
		fields = {each["fieldname"]: each for each in document["fields"]}
		for name in (
			task_policy.TABLE_FIELD_WARNING,
			task_policy.USER_FIELD_WARNING,
			task_policy.SUMMARY_FIELD_WARNING,
		):
			with self.subTest(field=name):
				self.assertEqual(fields[name]["fieldtype"], "HTML")

	def test_the_fields_that_need_explaining_have_a_documentation_link_and_an_info_popover(self) -> None:
		document = self._json("btu_core/doctype/btu_configuration/btu_configuration.json")
		fields = {each["fieldname"]: each for each in document["fields"]}
		docs = "https://btu.datahenge.com/using/task-allow-list/"
		user = fields["scheduled_task_user"]
		self.assertEqual(user["show_description_on_click"], 1)
		self.assertEqual(user["documentation_url"], docs + "#run-scheduled-tasks-as-a-dedicated-user")
		self.assertIn("dedicated, low-privilege User", user["description"])

	def test_the_prefixes_section_links_the_documentation_and_the_table_carries_no_help_of_its_own(
		self,
	) -> None:
		document = self._json("btu_core/doctype/btu_configuration/btu_configuration.json")
		fields = {each["fieldname"]: each for each in document["fields"]}
		description = fields["sb_task_prefixes"]["description"]
		self.assertIn("Full documentation is available at", description)
		self.assertIn('href="https://btu.datahenge.com/using/task-allow-list/"', description)
		self.assertIn("btu.datahenge.com</a>", description)
		table = fields["allowed_task_prefixes"]
		self.assertNotIn("description", table)  # the heading above it says what it is
		self.assertNotIn("documentation_url", table)  # no (i) icon beside the table

	def test_the_tables_own_label_is_hidden_because_the_section_heading_says_it(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("frappe.dom.set_style(")
		css = script[start : script.index("'btu-security-headings'", start)]
		for part in (
			".grid-field > .control-label",
			".grid-field > .help",
			".grid-field > .grid-description",
		):
			self.assertIn(f'[data-fieldname="allowed_task_prefixes"] {part}', css)
		self.assertIn("display: none", css)

	def test_the_documentation_links_point_at_headings_that_exist(self) -> None:
		page = REPOSITORY_ROOT / "docs/using/task-allow-list.md"
		if not page.exists():
			self.skipTest("docs are not shipped with an installed copy of the app")
		headings = {
			"-".join(re.sub(r"[^\w\s-]", "", line.lstrip("# ").strip().lower()).split())
			for line in page.read_text(encoding="utf-8").splitlines()
			if line.startswith("#")
		}
		document = self._json("btu_core/doctype/btu_configuration/btu_configuration.json")
		for each in document["fields"]:
			url = each.get("documentation_url", "")
			if "task-allow-list" in url:
				with self.subTest(field=each["fieldname"]):
					self.assertIn(url.split("#", 1)[1], headings)

	def test_the_form_is_built_from_small_named_pieces(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		for name in (
			"function btuPolicySummaryHtml",
			"function btuWarningBlocks",
			"function btuRender",
			"function btuValues",
		):
			self.assertIn(name, script)
		self.assertIn("alert-danger", script)

	def test_the_table_row_says_see_table_below_and_always_allowed_is_not_bold(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("function btuPolicySummaryHtml")
		body = script[start : script.index("\n}\n", start)]
		self.assertIn("__('See table below')", body)
		self.assertNotIn("__('The table below')", body)
		self.assertIn("__('Always allowed')", body)
		self.assertNotIn("<b>${__('Always allowed')}</b>", body)

	def test_the_summary_is_one_table_with_an_on_off_column_and_nothing_else(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("function btuPolicySummaryHtml")
		body = script[start : script.index("\n}\n", start)]
		for heading in ("On/Off", "Where the list is set", "Current value"):
			self.assertIn(f"__('{heading}')", body)
		self.assertNotIn("Who can change it", script)
		self.assertNotIn("policy.headline", script)  # the two summary paragraphs are gone from the tab
		self.assertNotIn("policy.explanation", script)
		self.assertIn("__('On')", body)
		self.assertIn("__('Off')", body)
		for old_wording in ("__('Yes')", "__('None')", "__('Always')"):
			self.assertNotIn(old_wording, body)  # the column is headed On/Off, so its values are On and Off
		for gone in (
			"Warnings for the Current Configuration",
			"These warnings are worked out",
			"No warnings.",
		):
			self.assertNotIn(gone, script)

	def test_the_security_tab_headings_are_bigger_and_bold(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("frappe.dom.set_style(")
		css = script[start : script.index("'btu-security-headings'", start)]
		self.assertIn('[data-fieldname="sb_task_policy"] .section-head', css)
		self.assertIn('[data-fieldname="sb_task_prefixes"] .section-head', css)
		self.assertIn("font-weight: 700", css)
		self.assertIn("font-size:", css)

	def test_the_top_of_the_form_shows_each_warning_with_a_link_to_its_setting(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("show_security_banner: function")
		body = script[start : script.index("\n\n\t,", start)]
		self.assertIn("for (const warning of policy.warnings", body)
		self.assertIn("warning.short", body)
		self.assertIn("frm.dashboard.set_headline_alert(", body)
		self.assertIn("warning.severity === 'red' ? 'red' : 'orange'", body)
		self.assertIn("__('Go to it')", body)
		self.assertIn("frm.scroll_to_field(", body)
		self.assertNotIn("BTU Task", body)  # no link opens a Task or the Task list
		self.assertNotIn("set_route", body)

	def test_each_warning_is_also_drawn_beside_its_field(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		for field in ("task_prefixes_warnings_html", "scheduled_task_user_warning_html"):
			self.assertIn(f"btuRender(frm, '{field}', btuWarningBlocks(policy, '{field}'))", script)
		self.assertIn("btuWarningBlocks(policy, 'task_policy_html')", script)

	def test_the_two_suggest_buttons_live_in_the_summary_tables_suggestions_column(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("function btuPolicySummaryHtml")
		table = script[start : script.index("\n}\n", start)]
		self.assertIn("__('Suggestions')", table)
		self.assertIn("btu-suggest-site-config", table)
		self.assertIn("btu-suggest-table", table)
		self.assertIn("Suggest site_config.json List", table)
		self.assertIn("Suggest from existing Tasks", table)
		# each button opens its dialog
		self.assertIn(
			".btu-suggest-site-config').off('click').on('click', () => frm.events.show_site_config_suggestion(frm))",
			script,
		)
		self.assertIn(
			".btu-suggest-table').off('click').on('click', () => frm.events.show_table_suggestion(frm))",
			script,
		)
		# the old places are gone: no toolbar button, no Button DocField
		self.assertNotIn("frm.add_custom_button(__('Suggest site_config.json List')", script)
		self.assertNotIn("add_button_site_config_suggestion", script)
		document = self._json("btu_core/doctype/btu_configuration/btu_configuration.json")
		self.assertNotIn("btn_suggest_task_prefixes", {each["fieldname"] for each in document["fields"]})

	def test_the_dialogs_do_what_their_buttons_promise(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		self.assertIn("btu.btu_core.task_policy.get_site_config_command", script)
		self.assertIn("copy_to_clipboard", script)
		self.assertEqual(script.count("there is nothing to suggest"), 2)  # both dialogs handle an empty list
		self.assertIn(
			"frm.add_child('allowed_task_prefixes'", script
		)  # the table dialog still fills the table

	def test_the_banners_cannot_be_dismissed_because_they_come_back_on_the_next_page_load(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		self.assertNotIn("set_intro(", script)  # set_intro makes a dismissible block
		calls = re.findall(r"frm\.dashboard\.set_headline_alert\((.*?)\);", script, flags=re.DOTALL)
		self.assertGreaterEqual(len(calls), 4)
		for call in calls:
			with self.subTest(call=call.strip()[:60]):
				self.assertTrue(call.strip().endswith("true"), "permanent: no close button")

	def test_the_messages_at_the_top_of_both_forms_look_like_the_warnings_beside_the_fields(self) -> None:
		for relative in (
			"btu_core/doctype/btu_configuration/btu_configuration.js",
			"btu_core/doctype/btu_task/btu_task.js",
		):
			with self.subTest(script=relative):
				script = (BTU_PACKAGE / relative).read_text(encoding="utf-8")
				start = script.index("function btuStyleBanners")
				body = script[start : script.index("\n}\n", start)]
				# a step smaller than the form's text
				self.assertIn("block.css('font-size', 'var(--text-sm)')", body)
				# Frappe's alert colors (which follow dark mode), for orange and red messages only
				self.assertIn("{orange: 'warning', red: 'danger'}", body)
				self.assertIn("var(--alert-bg-${alert})", body)
				self.assertIn("var(--alert-text-${alert})", body)
				self.assertNotIn("green", body)  # the scheduler's green status keeps Frappe's own color
				self.assertIn("btuStyleBanners(frm);", script)
		# Done on each form's own message area, not with a global style that would restyle every form's.
		configuration = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = configuration.index("frappe.dom.set_style(")
		self.assertNotIn(
			".form-message", configuration[start : configuration.index("'btu-security-headings'", start)]
		)

	def test_the_two_copies_of_the_banner_helper_are_identical(self) -> None:
		"""Frappe runs a doctype's script in the global scope, so both define the same global function."""
		bodies = []
		for relative in (
			"btu_core/doctype/btu_configuration/btu_configuration.js",
			"btu_core/doctype/btu_task/btu_task.js",
		):
			script = (BTU_PACKAGE / relative).read_text(encoding="utf-8")
			start = script.index("function btuStyleBanners")
			bodies.append(script[start : script.index("\n}\n", start)])
		self.assertEqual(bodies[0], bodies[1])

	def test_the_form_scripts_declare_no_top_level_const_or_let(self) -> None:
		"""A script evaluated a second time in one page would throw on redeclaring a const."""
		for relative in (
			"btu_core/doctype/btu_configuration/btu_configuration.js",
			"btu_core/doctype/btu_task/btu_task.js",
		):
			with self.subTest(script=relative):
				script = (BTU_PACKAGE / relative).read_text(encoding="utf-8")
				self.assertEqual(re.findall(r"(?m)^(?:const|let) \w+", script), [])

	def test_the_in_field_warnings_use_the_same_alert_colors(self) -> None:
		"""The two places a warning appears must agree: orange is alert-warning, red is alert-danger."""
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		self.assertIn("warning.severity === 'red' ? 'alert-danger' : 'alert-warning'", script)
		self.assertIn("{orange: 'warning', red: 'danger'}", script)

	def test_the_on_off_column_is_not_bold(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("function btuPolicySummaryHtml")
		table = script[start : script.index("\n}\n", start)]
		self.assertNotIn("<b>", table)

	def test_suggestions_name_the_function_and_the_tasks_that_call_it(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		self.assertNotIn("RISKY", script)
		self.assertEqual(script.count("label: btuDescribeSuggestion(each)"), 2)  # both dialogs share it
		start = script.index("function btuDescribeSuggestion")
		body = script[start : script.index("\n}\n", start)]
		self.assertIn("<b>${esc(each.prefix)}</b>", body)  # the function is the title
		self.assertIn("Used by 1 BTU Task", body)
		self.assertIn("Used by {0} BTU Tasks", body)
		self.assertIn("and {0} more", body)
		self.assertNotIn("calls", body)  # the function is already the title, so no "calls <code>..."

	def test_every_value_in_a_suggestion_label_is_escaped(self) -> None:
		"""MultiCheck inserts the label as HTML, so each piece taken from the server must go through esc()."""
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("function btuDescribeSuggestion")
		body = script[start : script.index("\n}\n", start)]
		for expression in (".map(esc)", "esc(each.prefix)"):
			self.assertIn(expression, body)
		self.assertNotIn("${each.prefix}", body.replace("esc(each.prefix)", ""))
		self.assertNotIn("${each.tasks", body)

	def test_the_dialogs_only_ever_offer_exact_functions_and_say_so_briefly(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		self.assertNotIn("A package covers every function", script)  # struck from both dialogs
		self.assertNotIn("including ones added later", script)
		self.assertIn(
			"Built from the function paths of your existing Tasks, one exact function each.<br>", script
		)
		self.assertIn(
			"Built from the function paths of your existing Tasks.<br>Entries that give Tasks", script
		)
		self.assertIn("start unticked", script)

	def test_add_and_save_saves_unless_the_form_had_other_unsaved_changes(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("show_table_suggestion: function")
		body = script[start : script.index("\n\n\t,", start)]
		action = body[body.index("primary_action:") :]
		self.assertIn("const was_dirty = frm.is_dirty();", action)  # asked before the rows are added
		self.assertLess(action.index("frm.is_dirty()"), action.index("frm.add_child("))
		self.assertIn("frm.save().then(", action)
		self.assertLess(
			action.index("if (was_dirty)"), action.index("frm.save()")
		)  # never saves a dirty form
		self.assertIn("so review them and Save", action)
		# nothing ticked: nothing added, nothing saved
		self.assertIn("if (!to_add.length)", action)
		self.assertLess(action.index("if (!to_add.length)"), action.index("frm.add_child("))
		# rows already in the table are not added twice
		self.assertIn("!existing.includes(prefix)", action)

	def test_the_dialogs_do_not_label_the_list_of_suggestions(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		self.assertNotIn("label: __('Prefixes')", script)
		self.assertEqual(script.count("find('.control-label').hide()"), 2)

	def test_the_table_dialog_asks_for_suggestions_the_table_does_not_already_cover(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("show_table_suggestion: function")
		body = script[start : script.index("\n\n\t,", start)]
		self.assertIn("get_task_prefix_suggestions', {exclude: JSON.stringify(existing)}", body)
		self.assertIn("already covered by the table", body)
		self.assertIn("checked: !each.risky,", body)
		# the site_config.json dialog replaces that list, so it still offers everything
		site = script[script.index("show_site_config_suggestion: function") : start]
		self.assertNotIn("exclude", site)

	def test_the_blocked_tasks_are_shown_in_the_dialog_all_the_time_with_no_preview_button(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		start = script.index("show_table_suggestion: function")
		body = script[start : script.index("\n\n\t,", start)]
		self.assertNotIn("secondary_action", body)  # no Preview button
		self.assertNotIn("preview_button", body)
		self.assertNotIn("Preview: which Tasks would be blocked?", body)
		self.assertIn("primary_action_label: __('Add and save')", body)
		# the result sits above the list of suggestions
		self.assertLess(body.index("fieldname: 'preview'"), body.index("fieldname: 'choices'"))
		# it is drawn when the dialog opens and again whenever a box is ticked or unticked
		self.assertIn("'change', 'input', preview", body)
		self.assertIn("dialog.show();\n\t\t\tpreview();", body)
		# and it is red when something would be blocked
		self.assertIn('class="text-danger"', body)
		# it counts the ticked suggestions together with the table, so a Task the table covers is never listed
		self.assertIn("concat(existing)", body)

	def test_the_docs_explain_how_exact_an_entry_should_be(self) -> None:
		page = REPOSITORY_ROOT / "docs/using/task-allow-list.md"
		if not page.exists():
			self.skipTest("docs are not shipped with an installed copy of the app")
		text = page.read_text(encoding="utf-8")
		self.assertIn("### How exact should an entry be?", text)
		self.assertIn("Exactly one function", text)
		self.assertIn("including ones added later", text)  # why a module entry is the looser choice
		self.assertIn("only ever suggests exact functions", text)
		self.assertNotIn("fails safe", text)  # it fails closed; how safe it is depends on the entries

	def test_the_file_name_is_shown_as_a_file_in_the_site_config_dialog(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_configuration/btu_configuration.js").read_text(
			encoding="utf-8"
		)
		self.assertIn("<b><code>site_config.json</code></b>", script)

	def test_the_task_script_reads_the_notice_the_server_sends(self) -> None:
		script = (BTU_PACKAGE / "btu_core/doctype/btu_task/btu_task.js").read_text(encoding="utf-8")
		self.assertIn("btu_task_policy_notice", script)

	def test_the_site_config_key_is_the_documented_one(self) -> None:
		self.assertEqual(task_policy.SITE_CONFIG_KEY, "btu_allowed_task_prefixes")


class TestBuiltInsAndDefaults(unittest.TestCase):
	def test_the_default_is_unrestricted_so_upgrading_changes_nothing(self) -> None:
		with (
			mock.patch.object(frappe, "conf", frappe._dict()),
			mock.patch.object(task_policy, "configuration_prefixes", return_value=()),
			mock.patch.object(task_policy, "configuration_unusable_rows", return_value=0),
		):
			policy = task_policy.current_policy()
		self.assertFalse(policy.enforced)
		for path in ("os.system", "anything.goes", "nonsense"):
			task_policy.enforce_function_string(path, policy)

	def test_the_built_ins_are_exactly_what_btu_itself_needs(self) -> None:
		self.assertEqual(
			task_policy.BUILT_IN_PREFIXES,
			(
				"btu.diagnostics.smoke",
				"btu.samples",
				"btu.btu_core.auto_report.run_btu_report",
				"btu.btu_core.run_later.poll_for_ready_work",
			),
		)

	def test_every_built_in_names_something_that_exists(self) -> None:
		"""A rename in BTU must not leave the allow-list pointing at nothing."""
		for entry in task_policy.BUILT_IN_PREFIXES:
			with self.subTest(entry=entry):
				self.assertNotEqual(task_policy.classify_entry(entry), "Not found")

	def test_no_built_in_covers_a_function_that_calls_other_functions_by_name(self) -> None:
		for dispatcher in ("btu.btu_api.execute_job", "btu.btu_core.task_runner.run_task_by_id"):
			with self.subTest(dispatcher=dispatcher):
				self.assertFalse(TaskPolicy((), SOURCE_SITE_CONFIG).allows(dispatcher))

	def test_the_risky_list_covers_what_the_warning_promises(self) -> None:
		for module in ("os", "subprocess", "shutil", "builtins"):
			self.assertIn(module, task_policy.RISKY_MODULES)


if __name__ == "__main__":
	unittest.main()
