"""Allow-list for the Python functions a BTU Task may call.

A BTU Task stores a dotted path such as ``myapp.tasks.nightly.run``. BTU imports that module and calls
the function, so whoever can write a Task chooses what code the workers run. This module lets a site
restrict that to a list of module prefixes.

There are two places to set the list:

1. ``btu_allowed_task_prefixes`` in ``site_config.json``. It lives on the server's disk, so no Desk
   user, System Manager included, can change it.
2. The **Allowed Task Prefixes** table in BTU Configuration, which a System Manager can edit.

Setting neither leaves the site unrestricted. This is the default, so upgrading changes nothing.

When both are set, a path must pass **both** lists. The table can therefore add more restrictions on
top of ``site_config.json``, and can never remove one that ``site_config.json`` defines.

A path is allowed only if it passes two checks (:func:`enforce_function_string` and
:func:`enforce_callable`). The first matches the text of the path, and runs before anything is
imported. The second matches the module where the resolved function is defined, because a path like
``myapp.tasks.os.system`` starts with an allowed prefix yet resolves to ``os.system``.

A few of BTU's own functions (its sample, smoke-test, report and Run Later Tasks) are always allowed.
"""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# For license information, please see license.txt

from __future__ import annotations

import ast
import functools
import importlib.machinery
import importlib.util
import json
import shlex
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

import frappe

SITE_CONFIG_KEY = "btu_allowed_task_prefixes"
CONFIGURATION_DOCTYPE = "BTU Configuration"
CONFIGURATION_TABLE_FIELD = "allowed_task_prefixes"

SOURCE_SITE_CONFIG = "site_config"
SOURCE_CONFIGURATION = "btu_configuration"
SOURCE_NONE = "none"

# What BTU's own Tasks and samples use, and nothing more. This is deliberately NOT all of ``btu``:
# some functions in it take a function path as an argument and call it (``btu.btu_api.execute_job``
# calls whatever it is given), so allowing the whole package would let a Task name any function at all.
BUILT_IN_PREFIXES: tuple[str, ...] = (
	"btu.diagnostics.smoke",  # ping_with_wait, ping_now: the Create Ping Task button, the docs' first Task
	"btu.samples",  # the sample Tasks
	"btu.btu_core.auto_report.run_btu_report",  # Auto Report
	"btu.btu_core.run_later.poll_for_ready_work",  # the Run Later poller
)

# Modules whose functions run commands, touch the file system or load code. A Task that targets one
# gets a warning (never a block) while the site is unrestricted. ``posix`` and ``nt`` are where
# ``os.system`` and friends report that they are defined.
RISKY_MODULES: frozenset[str] = frozenset(
	{
		"os",
		"posix",
		"nt",
		"subprocess",
		"shutil",
		"sys",
		"builtins",
		"importlib",
		"ctypes",
		"pty",
		"socket",
		"pickle",
		"marshal",
		"runpy",
		"code",
		"multiprocessing",
	}
)

MAX_TASKS_SHOWN = 5
BANNER_TASKS = 3  # Tasks named in the one-line banner before "and N more"


class TaskPolicyViolation(frappe.PermissionError):
	"""A Task's function path is not on the allow-list."""


@dataclass(frozen=True)
class TaskPolicy:
	"""The effective allow-list, and where it came from.

	``prefixes`` is the main list. ``additional_prefixes`` is a second list that applies only on top of
	a ``site_config.json`` list: the BTU Configuration table, when both are set. A path must pass every
	list that is present.
	"""

	prefixes: tuple[str, ...]
	source: str
	problems: tuple[str, ...] = ()
	additional_prefixes: tuple[str, ...] = ()

	@property
	def enforced(self) -> bool:
		"""True when a list is in force. False means every function path is allowed."""
		return self.source != SOURCE_NONE

	def allows(self, dotted_path: str) -> bool:
		"""True if ``dotted_path`` passes the main list and, when there is one, the additional list.

		Passing a list means equalling, or sitting below, a built-in or listed prefix.
		"""
		if not _matches_any(dotted_path, BUILT_IN_PREFIXES + self.prefixes):
			return False
		if self.additional_prefixes:
			return _matches_any(dotted_path, BUILT_IN_PREFIXES + self.additional_prefixes)
		return True


def normalize_prefix(raw: Any) -> str | None:
	"""Return ``raw`` as a clean dotted prefix, or None if it is not one.

	Surrounding spaces, a trailing dot and a trailing ``*`` are dropped, so ``"myapp.tasks.*"`` and
	``"myapp.tasks"`` mean the same thing.
	"""
	if not isinstance(raw, str):
		return None
	text = raw.strip().rstrip("*. \t")
	if not text:
		return None
	if not all(segment.isidentifier() for segment in text.split(".")):
		return None
	return text


def _matches_any(dotted_path: str, prefixes: Iterable[str]) -> bool:
	"""Match on whole dotted segments, so ``myapp`` never matches ``myapp_evil.x``."""
	if not isinstance(dotted_path, str):
		return False
	return any(dotted_path == each or dotted_path.startswith(each + ".") for each in prefixes)


def _parse_site_config_value(raw: Any) -> TaskPolicy | None:
	"""Read the site_config value. None means the key is not in use.

	A value that is set but unusable (a number, or entries that are not module paths) must not switch
	the list off, so it yields a policy with no usable prefixes: only BTU's own built-in functions are allowed.
	"""
	if raw is None or raw == [] or raw == () or (isinstance(raw, str) and not raw.strip()):
		return None

	problems: list[str] = []
	if isinstance(raw, str):
		text = raw.strip()
		if text.startswith("["):
			try:
				entries = json.loads(text)
			except ValueError:
				entries = []
				problems.append(f"{SITE_CONFIG_KEY} looks like a JSON list but is not valid JSON.")
			else:
				if entries == []:
					return None  # the text "[]" (set-config without --parse) means the same as a real []
		else:
			entries = text.split(",")
	elif isinstance(raw, (list, tuple)):
		entries = list(raw)
	else:
		entries = []
		problems.append(f"{SITE_CONFIG_KEY} must be a list of module prefixes, not {type(raw).__name__}.")

	if not isinstance(entries, list):
		entries = []
		problems.append(f"{SITE_CONFIG_KEY} must be a list of module prefixes.")

	prefixes: list[str] = []
	for each in entries:
		prefix = normalize_prefix(each)
		if prefix is None:
			problems.append(f"Ignored {SITE_CONFIG_KEY} entry {each!r}: not a dotted module prefix.")
		elif prefix not in prefixes:
			prefixes.append(prefix)
	return TaskPolicy(tuple(prefixes), SOURCE_SITE_CONFIG, tuple(problems))


def configuration_prefixes() -> tuple[str, ...]:
	"""The normalized prefixes in BTU Configuration's table. Bad rows are skipped, never trusted."""
	document = frappe.get_cached_doc(CONFIGURATION_DOCTYPE)
	prefixes: list[str] = []
	for row in document.get(CONFIGURATION_TABLE_FIELD) or []:
		prefix = normalize_prefix(row.get("prefix"))
		if prefix and prefix not in prefixes:
			prefixes.append(prefix)
	return tuple(prefixes)


def configuration_unusable_rows() -> int:
	"""How many table rows have text in them that is not a module path (a blank row does not count)."""
	document = frappe.get_cached_doc(CONFIGURATION_DOCTYPE)
	return sum(
		1
		for row in document.get(CONFIGURATION_TABLE_FIELD) or []
		if str(row.get("prefix") or "").strip() and normalize_prefix(row.get("prefix")) is None
	)


def site_config_policy() -> TaskPolicy | None:
	"""The list from ``site_config.json`` alone, or None when that key is not in use."""
	return _parse_site_config_value(frappe.conf.get(SITE_CONFIG_KEY))


def current_policy() -> TaskPolicy:
	"""The allow-list in force right now.

	A ``site_config.json`` list is the base. The BTU Configuration table, if it has rows, adds more
	restrictions on top of it; it cannot lift any. Without a ``site_config.json`` list, the table is
	the list. Without either, the site is unrestricted.
	"""
	prefixes = configuration_prefixes()
	from_site_config = site_config_policy()
	if from_site_config is not None:
		return replace(from_site_config, additional_prefixes=prefixes)
	if prefixes:
		return TaskPolicy(prefixes, SOURCE_CONFIGURATION)
	if configuration_unusable_rows():
		# Rows that are not module paths (written around the form's own checks) must not switch the
		# list off: with nothing usable, allow only BTU's own functions.
		return TaskPolicy(
			(),
			SOURCE_CONFIGURATION,
			("The Allowed Task Prefixes table has rows that are not module paths, so none is used.",),
		)
	return TaskPolicy((), SOURCE_NONE)


def prefixes_outside(candidates: Iterable[str], base_prefixes: Iterable[str]) -> list[str]:
	"""The ``candidates`` that share no function with ``base_prefixes``.

	Used to spot a table row that can never let anything through on a site whose ``site_config.json``
	list does not cover it: a path has to pass both lists, and no path is under both. A row that is
	broader than a listed prefix (``myapp`` against ``myapp.tasks``) is not outside: what it shares
	with the list is still allowed.
	"""
	base = tuple(BUILT_IN_PREFIXES) + tuple(base_prefixes)
	return [
		each
		for each in candidates
		if not any(
			each == other or each.startswith(other + ".") or other.startswith(each + ".") for other in base
		)
	]


def _violation_message(function_string: str, policy: TaskPolicy, detail: str = "") -> str:
	"""The text of a refusal, as plain text. It is stored in Task Logs and Redis, so it is not HTML:
	``throw_for_user`` escapes it for the one place it is shown as HTML."""
	where = "site_config.json" if policy.source == SOURCE_SITE_CONFIG else "BTU Configuration"
	listed = ", ".join(policy.prefixes) or "none"
	message = (
		f"Function '{function_string}' is not on this site's allow-list of Task functions "
		f"(from {where}; allowed prefixes: {listed}"
	)
	if policy.additional_prefixes:
		message += f"; BTU Configuration also requires: {', '.join(policy.additional_prefixes)}"
	message += "; BTU's own sample and diagnostic functions are always allowed)."
	return f"{message} {detail}".strip()


def throw_for_user(error: TaskPolicyViolation) -> None:
	"""Show a refusal in the Desk. A bare PermissionError reaches the browser as a generic error."""
	frappe.throw(_escaped(error), TaskPolicyViolation, title="Not on the allow-list")


def enforce_function_string(function_string: str | None, policy: TaskPolicy | None = None) -> None:
	"""Raise TaskPolicyViolation unless ``function_string`` is allowed. Nothing is imported or run.

	The path is judged by where its function is really defined, found by reading source, so a path that
	is a re-export (``myapp.tasks.nightly``, imported from ``myapp.tasks.impl``) is judged as
	``myapp.tasks.impl.nightly``. That is the name the Security tab suggests and previews, and the name
	``enforce_callable`` will compare. Call this before importing anything named by the string.
	"""
	policy = policy or current_policy()
	if not policy.enforced:
		return
	if not isinstance(function_string, str) or not _is_dotted_path(function_string):
		raise TaskPolicyViolation(
			_violation_message(str(function_string), policy, "It is not a dotted module path.")
		)
	defined_at = resolve_definition(function_string)
	if not policy.allows(defined_at):
		detail = f"It is defined at '{defined_at}'." if defined_at != function_string else ""
		raise TaskPolicyViolation(_violation_message(function_string, policy, detail))


def path_to_import(function_string: str, policy: TaskPolicy | None = None) -> str:
	"""The dotted path to import and call for ``function_string``.

	While a list is in force this is where the function is really defined (``resolve_definition``), and
	that module is the one that was checked. Importing the module named in the path text instead would
	run the import-time code of a module that is not on the list, if it merely re-exports an allowed
	function. With no list it is the path as it was written.
	"""
	policy = policy or current_policy()
	return resolve_definition(function_string) if policy.enforced else function_string


def enforce_callable(function_string: str, function: Any, policy: TaskPolicy | None = None) -> None:
	"""Raise TaskPolicyViolation unless ``function`` itself is on the list.

	This catches a path whose text passes but that resolves to something else, such as
	``myapp.tasks.os.system``, which is ``os.system``. The function is judged by its full name, module
	and function together (``json.dumps``), so a list entry can name one exact function as well as a
	whole module. A callable that does not say where it is defined is refused.
	"""
	policy = policy or current_policy()
	if not policy.enforced:
		return
	full_name = defining_name(function)
	if full_name is None:
		raise TaskPolicyViolation(
			_violation_message(function_string, policy, "BTU cannot tell which module defines it.")
		)
	if not policy.allows(full_name):
		raise TaskPolicyViolation(
			_violation_message(
				function_string, policy, f"It resolves to '{full_name}', which is not on the list."
			)
		)


def defining_name(function: Any) -> str | None:
	"""The full dotted name of ``function`` where it is defined, such as ``json.dumps``, or None.

	This is the module plus the function's own name. It is what a list entry is compared with, so that
	an entry can be as exact as one function. Something with no name of its own (a ``partial``) is
	known only by its module.
	"""
	module = defining_module(function)
	if module is None:
		return None
	qualified = getattr(function, "__qualname__", None)
	if isinstance(qualified, str) and qualified:
		return f"{module}.{qualified}"
	return module


def defining_module(function: Any) -> str | None:
	"""The module that defines ``function``, or None if it does not say."""
	name = getattr(function, "__module__", None)
	if isinstance(name, str) and name:
		return name
	return None


KIND_MODULE = "Module"
KIND_FUNCTION = "Function"
KIND_CLASS = "Class"
KIND_METHOD = "Method"
KIND_FUNCTION_OR_CLASS = "Function or class"
KIND_NOT_FOUND = "Not found"


def _locate(path: str) -> tuple[Any, list[str]]:
	"""Find ``path`` on disk without importing anything.

	Returns ``(spec, left_over)``: the spec of the deepest module that exists, and the names after it
	(functions, classes, methods). ``spec`` is None when not even the top-level module is installed.
	"""
	segments = path.split(".")
	try:
		spec = importlib.util.find_spec(segments[0])
	except ImportError, ValueError, AttributeError:
		return None, segments
	if spec is None:
		return None, segments
	index = 1
	while index < len(segments) and spec.submodule_search_locations is not None:
		child = importlib.machinery.PathFinder.find_spec(
			".".join(segments[: index + 1]), list(spec.submodule_search_locations)
		)
		if child is None:
			break
		spec = child
		index += 1
	return spec, segments[index:]


def _read_tree(spec: Any) -> ast.Module | None:
	"""The parsed source of a module, or None when there is no readable Python source. Runs nothing."""
	origin = getattr(spec, "origin", None)
	if not isinstance(origin, str) or not origin.endswith(".py"):
		return None
	try:
		with open(origin, encoding="utf-8") as source:
			return ast.parse(source.read())
	except OSError, SyntaxError, UnicodeDecodeError, ValueError, RecursionError:
		return None


def classify_entry(path: str) -> str:
	"""What a list entry names: a Module, a Function, a Class, a Method, or nothing that is installed.

	Worked out **without running any code**. The module is located on disk, never imported, and where
	its source is available it is read with ``ast`` and not executed. When the source cannot say (a
	compiled module, or a name brought in with ``import *``) the answer is ``Function or class``.
	"""
	spec, remaining = _locate(path)
	if spec is None:
		return KIND_NOT_FOUND
	if not remaining:
		return KIND_MODULE
	return _kind_of_name_in(spec, remaining)


def _kind_of_name_in(spec: Any, remaining: list[str]) -> str:
	"""The kind of ``remaining[0]`` (and anything after it) inside the module ``spec`` describes."""
	tree = _read_tree(spec)
	if tree is None:
		return KIND_FUNCTION_OR_CLASS  # built-in or compiled, or source that cannot be read
	names, cannot_tell = _top_level_names(tree.body)
	kind = names.get(remaining[0])
	if kind is None:
		return KIND_FUNCTION_OR_CLASS if cannot_tell else KIND_NOT_FOUND
	if len(remaining) > 1:
		return KIND_METHOD if kind in (KIND_CLASS, KIND_FUNCTION_OR_CLASS) else KIND_NOT_FOUND
	return kind


def _top_level_names(statements: list[ast.stmt]) -> tuple[dict[str, str], bool]:
	"""(name -> kind) for what a module defines at its top level, and whether it hides names from us.

	Names hide behind ``from x import *`` and a module-level ``__getattr__``. Statements inside
	``if``, ``try`` and ``with`` blocks count; the insides of functions and classes do not.
	"""
	names: dict[str, str] = {}
	cannot_tell = False
	for node in statements:
		if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
			names[node.name] = KIND_FUNCTION
			cannot_tell = cannot_tell or node.name == "__getattr__"
		elif isinstance(node, ast.ClassDef):
			names[node.name] = KIND_CLASS
		elif isinstance(node, ast.Assign):
			for target in node.targets:
				if isinstance(target, ast.Name):
					names.setdefault(target.id, KIND_FUNCTION_OR_CLASS)
		elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
			names.setdefault(node.target.id, KIND_FUNCTION_OR_CLASS)
		elif isinstance(node, (ast.Import, ast.ImportFrom)):
			for alias in node.names:
				if alias.name == "*":
					cannot_tell = True
				else:
					names.setdefault((alias.asname or alias.name).split(".")[0], KIND_FUNCTION_OR_CLASS)
		elif isinstance(node, (ast.If, ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)):
			inner, hidden = _top_level_names(node.body + getattr(node, "orelse", []))
			for name, kind in inner.items():
				names.setdefault(name, kind)
			cannot_tell = cannot_tell or hidden
		elif isinstance(node, ast.Try):
			blocks = node.body + node.orelse + node.finalbody
			for handler in node.handlers:
				blocks = blocks + handler.body
			inner, hidden = _top_level_names(blocks)
			for name, kind in inner.items():
				names.setdefault(name, kind)
			cannot_tell = cannot_tell or hidden
	return names, cannot_tell


MAX_RESOLVE_HOPS = 5  # how many "from x import y" re-exports resolve_definition will follow


def _module_bindings(
	tree: ast.Module,
) -> tuple[dict[str, list[tuple[ast.AST, ast.alias | None, bool]]], bool]:
	"""Every way a module binds a top-level name: ``{name: [(node, alias, conditional)]}``, and whether it has ``import *``.

	``conditional`` is True for a binding inside an ``if``, ``try``, ``with``, ``for`` or ``while``.
	Function and class bodies are separate scopes and are not looked into.
	"""
	found: dict[str, list[tuple[ast.AST, ast.alias | None, bool]]] = {}
	has_star = False

	def note(name: str, node: ast.AST, alias: ast.alias | None, conditional: bool) -> None:
		found.setdefault(name, []).append((node, alias, conditional))

	def stores(node: ast.AST, conditional: bool) -> None:
		"""Names assigned (or deleted) anywhere in a statement's own expressions, at this scope."""
		for sub in ast.walk(node):
			if isinstance(sub, ast.Name) and isinstance(sub.ctx, (ast.Store, ast.Del)):
				note(sub.id, node, None, conditional)

	def visit(statements: list[ast.stmt], conditional: bool) -> None:
		nonlocal has_star
		for node in statements:
			if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
				note(node.name, node, None, conditional)
			elif isinstance(node, ast.Import):
				for alias in node.names:
					note((alias.asname or alias.name).split(".")[0], node, alias, conditional)
			elif isinstance(node, ast.ImportFrom):
				for alias in node.names:
					if alias.name == "*":
						has_star = True
					else:
						note(alias.asname or alias.name, node, alias, conditional)
			elif isinstance(node, (ast.If, ast.While)):
				stores(node.test, True)
				visit(node.body + node.orelse, True)
			elif isinstance(node, (ast.For, ast.AsyncFor)):
				stores(node.target, True)
				visit(node.body + node.orelse, True)
			elif isinstance(node, (ast.With, ast.AsyncWith)):
				for item in node.items:
					if item.optional_vars is not None:
						stores(item.optional_vars, True)
				visit(node.body, True)
			elif isinstance(node, ast.Try):
				for handler in node.handlers:
					if handler.name:
						note(handler.name, handler, None, True)
					visit(handler.body, True)
				visit(node.body + node.orelse + node.finalbody, True)
			elif hasattr(ast, "Match") and isinstance(node, ast.Match):
				for case in node.cases:
					visit(case.body, True)
			else:
				stores(node, conditional)

	visit(tree.body, False)
	return found, has_star


def _import_from_target(spec: Any, node: ast.ImportFrom) -> str | None:
	"""The dotted module a ``from ... import`` names, resolving a leading dot against the module's package."""
	if node.level == 0:
		return node.module
	package = spec.name if spec.submodule_search_locations is not None else spec.name.rpartition(".")[0]
	parts = package.split(".") if package else []
	keep = len(parts) - (node.level - 1)
	if keep < 1:
		return None
	base = ".".join(parts[:keep])
	return f"{base}.{node.module}" if node.module else base


@functools.lru_cache(maxsize=2048)
def resolve_definition(path: str) -> str:
	"""Where the function ``path`` names is really defined, by reading source: nothing is imported or run.

	A path can be a re-export: ``myapp.tasks.nightly`` where ``myapp/tasks/__init__.py`` does
	``from .impl import nightly``. The allow-list judges the function by where it is defined
	(``myapp.tasks.impl.nightly``), so that is the name to suggest, to preview with, and to check. When
	the answer cannot be found by reading (a compiled module, ``import *``, anything unusual), ``path``
	is returned as it was.

	The answer is cached for the life of the process, like an import is, so a changed re-export is seen
	after a restart (``bench restart``), the same as any other code change.
	"""
	return _resolve_definition(path, 0)


def _resolve_definition(path: str, hops: int) -> str:
	if hops >= MAX_RESOLVE_HOPS or not _is_dotted_path(path):
		return path
	spec, remaining = _locate(path)
	if spec is None or not remaining:
		return path
	tree = _read_tree(spec)
	if tree is None:
		return path
	bindings, has_star = _module_bindings(tree)
	found = bindings.get(remaining[0], [])
	# Rewrite the path only when the answer is certain: the name is bound exactly once, at the top level,
	# and no `import *` could rebind it. Anything else (a decorator applied afterwards, a try/except
	# fallback, a later redefinition) can make the real function differ from what a reading suggests,
	# and importing a different function than the list-off run would call is worse than not rewriting.
	if has_star or len(found) != 1 or found[0][2]:
		return path
	node, alias, _ = found[0]
	if isinstance(node, ast.ImportFrom) and alias is not None:
		target = _import_from_target(spec, node)
		if target:
			return _resolve_definition(".".join([target, alias.name, *remaining[1:]]), hops + 1)
	if (
		isinstance(node, ast.Assign)
		and len(node.targets) == 1
		and isinstance(node.targets[0], ast.Name)
		and isinstance(node.value, ast.Name)
	):
		return _resolve_definition(".".join([spec.name, node.value.id, *remaining[1:]]), hops + 1)
	return path  # defined right here (or not something we can follow)


def _is_dotted_path(text: str) -> bool:
	segments = text.split(".")
	return len(segments) >= 2 and all(segment.isidentifier() for segment in segments)


def risky_module_for(function_string: str | None = None, function: Any = None) -> str | None:
	"""Name the risky module a path (or its resolved function) points at, or None."""
	candidates: list[str] = []
	if isinstance(function_string, str) and function_string:
		candidates.append(function_string.split(".")[0])
	defined_in = defining_module(function) if function is not None else None
	if defined_in:
		candidates.append(defined_in.split(".")[0])
	for each in candidates:
		if each in RISKY_MODULES:
			return each
	return None


# Functions that call whatever function path they are handed. An allow-list entry that covers one
# allows every function there is, so such an entry is as risky as ``os``.
DISPATCHERS: tuple[str, ...] = (
	"btu.btu_api.execute_job",
	"frappe.enqueue",
	"frappe.call",
	"frappe.get_attr",
	"frappe.utils.background_jobs.execute_job",
	"frappe.utils.execute_in_shell",
	"frappe.client.run_doc_method",
)  # not exhaustive: allowing a whole package such as `frappe` is a bad idea whatever this list says


def risky_label(function_string: str | None = None, function: Any = None) -> str | None:
	"""Name what makes a Task's function risky, or None: a risky module, or a function that calls any function.

	This is the one test for the Task form, the Security tab and the suggestions, so they agree.
	"""
	module = risky_module_for(function_string, function)
	if module:
		return module
	if isinstance(function_string, str):
		for dispatcher in DISPATCHERS:
			if _matches_any(function_string, (dispatcher,)):
				return dispatcher
	return None


def is_risky_entry(entry: str | None) -> bool:
	"""True when allowing ``entry`` would give Tasks operating-system access, or let them name any function."""
	if not isinstance(entry, str):
		return False
	return risky_module_for(entry) is not None or any(_matches_any(each, (entry,)) for each in DISPATCHERS)


@functools.lru_cache(maxsize=2048)
def name_is_checked_only_when_it_runs(path: str) -> bool:
	"""True when reading source cannot say what ``path``'s function really is called.

	A compiled function (``os.getcwd`` is ``posix.getcwd``), or a name brought in with ``import *``. The
	check on the function itself compares the real name, so a list entry can look right and still refuse
	it at run time. The Security tab says so instead of promising that nothing will be blocked.
	"""
	return classify_entry(path) == KIND_FUNCTION_OR_CLASS


def describe_function_string(function_string: str | None) -> dict[str, Any] | None:
	"""What the Task form should say about a path, from its text alone (nothing is imported).

	Returns None when there is nothing to say.
	"""
	if not function_string:
		return None
	policy = current_policy()
	notice: dict[str, Any] = {}
	if policy.enforced and not (
		_is_dotted_path(function_string) and policy.allows(resolve_definition(function_string))
	):
		notice["blocked"] = True
	risky = risky_label(function_string)
	if risky and not policy.enforced:
		notice["risky_module"] = risky
	return notice or None


# Where each warning is shown, next to the DocField it is about.
TABLE_FIELD_WARNING = "task_prefixes_warnings_html"
USER_FIELD_WARNING = "scheduled_task_user_warning_html"
SUMMARY_FIELD_WARNING = "task_policy_html"

STATE_OFF = "off"
STATE_TABLE = "table"
STATE_SITE_CONFIG = "site_config"


def _escaped(value: Any) -> str:
	return frappe.utils.escape_html(str(value))


def _code(value: Any) -> str:
	return f"<code>{_escaped(value)}</code>"


def _summary(policy: TaskPolicy) -> tuple[str, str, str]:
	"""(state, headline, explanation): what the allow-list is doing, in two short sentences.

	The text is HTML for the Security tab. Nothing in it comes from a user, so it needs no escaping.
	"""
	if not policy.enforced:
		return (
			STATE_OFF,
			"<b>The allow-list is OFF.</b> Any BTU Task can call <i>any</i> Python function on this server.",
			"Turn it on to limit Tasks to the functions you choose. Everything not listed is then blocked, "
			"when a Task is saved <i>and</i> every time it runs.",
		)
	blocked = "Everything else is blocked, when a Task is saved <i>and</i> every time it runs."
	if policy.source == SOURCE_SITE_CONFIG:
		extra = (
			" The table below adds <i>more</i> restrictions on top of that list, and can never remove one."
			if policy.additional_prefixes
			else " The table below can add <i>more</i> restrictions on top of that list, but can never remove one."
		)
		return (
			STATE_SITE_CONFIG,
			f"<b>The allow-list is ON, and locked by {_code('site_config.json')}.</b> "
			f"BTU Tasks can call <i>only</i> BTU's own sample and diagnostic functions and the entries set there. "
			"<i>Nobody can change this from the Desk.</i>",
			blocked + extra,
		)
	return (
		STATE_TABLE,
		"<b>The allow-list is ON.</b> BTU Tasks can call <i>only</i> BTU's own sample and diagnostic functions and "
		"the prefixes in the table below.",
		blocked,
	)


def _warnings(
	policy: TaskPolicy, scheduled_user: str, rows: list[tuple[str, str]], outside: list[str]
) -> list[dict[str, Any]]:
	"""The warnings that apply to the current configuration.

	Each is ``{code, severity, field, goto, short, html}``:

	- ``short``: one line for the banner at the top of the form.
	- ``field``: the HTML slot that shows ``html``, the fuller text, beside the DocField the warning is
	  about. Empty when the warning only needs the banner.
	- ``goto``: the DocField the banner's link scrolls to.

	Values that come from users (a Task's path, a site_config.json entry) are escaped.
	"""
	found: list[dict[str, Any]] = []
	if not policy.enforced:
		found.append(
			{
				"code": "open",
				"severity": "orange",
				"field": "",  # the summary table already says it; only the banner repeats it
				"goto": "allowed_task_prefixes",
				"short": "<b>The allow-list is off.</b> Any BTU Task can call <i>any</i> Python function on "
				"this server.",
				"html": "",
			}
		)
	if scheduled_user == "Administrator":
		found.append(
			{
				"code": "administrator",
				"severity": "orange",
				"field": USER_FIELD_WARNING,
				"goto": "scheduled_task_user",
				"short": "<b>Scheduled Tasks run as Administrator.</b> Choose a dedicated, low-privilege user "
				"in <i>Run Scheduled Tasks As</i> (Misc tab).",
				"html": "<b>Scheduled Tasks run as Administrator.</b> Choose a dedicated, low-privilege user "
				"here.",
			}
		)
	risky = [(name, text) for name, text in rows if risky_label(text)]
	if risky and not policy.enforced:
		shown = "".join(
			f"<li>{_escaped(name)}: {_code(text)}</li>" for name, text in risky[: MAX_TASKS_SHOWN * 2]
		)
		more = len(risky) - MAX_TASKS_SHOWN * 2
		tail = f"<li><i>and {more} more</i></li>" if more > 0 else ""
		who = "1 Task calls a function" if len(risky) == 1 else f"{len(risky)} Tasks call functions"
		found.append(
			{
				"code": "risky_tasks",
				"severity": "orange",
				"field": TABLE_FIELD_WARNING,
				"goto": "allowed_task_prefixes",
				"short": f"<b>{who} that can run commands or change files.</b>",
				"html": f"<b>{who} that can run commands or change files:</b><ul>{shown}{tail}</ul>",
			}
		)
	blocked = [
		(name, text)
		for name, text in rows
		if policy.enforced and not (_is_dotted_path(text) and policy.allows(text))
	]
	if blocked:
		shown = "".join(
			f"<li>{_escaped(name)}: {_code(text or '(no function)')}</li>"
			for name, text in blocked[: MAX_TASKS_SHOWN * 2]
		)
		more = len(blocked) - MAX_TASKS_SHOWN * 2
		tail = f"<li><i>and {more} more</i></li>" if more > 0 else ""
		who = "1 Task is" if len(blocked) == 1 else f"{len(blocked)} Tasks are"
		first = ", ".join(
			f"{_escaped(name)} ({_code(text or '(no function)')})" for name, text in blocked[:BANNER_TASKS]
		)
		extra = f", and {len(blocked) - BANNER_TASKS} more" if len(blocked) > BANNER_TASKS else ""
		found.append(
			{
				"code": "blocked_tasks",
				"severity": "red",
				"field": TABLE_FIELD_WARNING,
				"goto": "allowed_task_prefixes",
				"short": f"<b>{who} blocked by the allow-list and cannot be saved or run:</b> {first}{extra}.",
				"html": f"<b>{who} blocked by the allow-list and cannot be saved or run:</b>"
				f"<ul>{shown}{tail}</ul>Add each function to the table to allow it.",
			}
		)
	allowed_risky = list(
		dict.fromkeys(
			each for each in (*policy.prefixes, *policy.additional_prefixes) if is_risky_entry(each)
		)
	)
	if allowed_risky:
		many = len(allowed_risky) > 1
		listed = ", ".join(_code(each) for each in allowed_risky)
		lead = (
			f"<b>Risky modules on the allow-list:</b> {listed}."
			if many
			else f"<b>{listed} is on the allow-list.</b>"
		)
		keep = f"Keep {'them' if many else 'it'} only if you intend that."
		found.append(
			{
				"code": "risky_allowed",
				"severity": "orange",
				"field": TABLE_FIELD_WARNING,
				"goto": "allowed_task_prefixes",
				# The banner stays short; the fuller explanation is beside the table.
				"short": f"{lead} {keep}",
				"html": (
					f"{lead} {'They let' if many else 'It lets'} Tasks run operating-system, file and import "
					f"functions. {keep}"
				),
			}
		)
	for problem in policy.problems:
		found.append(
			{
				"code": "problem",
				"severity": "red",
				"field": SUMMARY_FIELD_WARNING,
				"goto": SUMMARY_FIELD_WARNING,
				"short": _escaped(problem),
				"html": _escaped(problem),
			}
		)
	if outside:
		listed = ", ".join(_code(each) for each in outside)
		text = (
			f"<b>These table rows are not covered by the </b>{_code('site_config.json')} list, so "
			f"<b>nothing under them can run</b>: {listed}"
		)
		found.append(
			{
				"code": "outside_site_config",
				"severity": "orange",
				"field": TABLE_FIELD_WARNING,
				"goto": "allowed_task_prefixes",
				"short": text,
				"html": text,
			}
		)
	return found


def policy_status() -> dict[str, Any]:
	"""Everything the BTU Configuration form shows about the allow-list."""
	policy = current_policy()
	scheduled_user = (
		frappe.db.get_single_value(CONFIGURATION_DOCTYPE, "scheduled_task_user") or "Administrator"
	)
	rows = _task_rows()
	outside = (
		prefixes_outside(policy.additional_prefixes, policy.prefixes)
		if policy.source == SOURCE_SITE_CONFIG
		else []
	)
	state, headline, explanation = _summary(policy)
	warnings = _warnings(policy, scheduled_user, rows, outside)
	if policy.source == SOURCE_SITE_CONFIG:
		site_config_prefixes: list[str] | None = list(policy.prefixes)
		table_prefixes = list(policy.additional_prefixes)
	elif policy.source == SOURCE_CONFIGURATION:
		site_config_prefixes, table_prefixes = None, list(policy.prefixes)
	else:
		site_config_prefixes, table_prefixes = None, []
	return {
		"state": state,
		"headline": headline,
		"explanation": explanation,
		"warnings": warnings,
		"warning_count": len(warnings),
		"site_config_prefixes": site_config_prefixes,
		"table_prefixes": table_prefixes,
		"enforced": policy.enforced,
		"source": policy.source,
		"prefixes": list(policy.prefixes),
		"additional_prefixes": list(policy.additional_prefixes),
		"additional_prefixes_outside_site_config": outside,
		"built_in_prefixes": list(BUILT_IN_PREFIXES),
		"problems": list(policy.problems),
		"site_config_key": SITE_CONFIG_KEY,
		"site_config_example": (
			f"bench --site {frappe.local.site} set-config {SITE_CONFIG_KEY} '[\"myapp.tasks\"]' --parse"
			" && bench restart"
		),
		"scheduled_task_user": scheduled_user,
		"runs_as_administrator": scheduled_user == "Administrator",
		"risky_tasks": [
			{"task": name, "function_string": text, "module": risky_label(text)}
			for name, text in rows
			if risky_label(text)
		][: MAX_TASKS_SHOWN * 2],
	}


def _task_rows() -> list[tuple[str, str]]:
	"""(name, where its function is really defined) of every BTU Task that is not Cancelled.

	The path a Task stores can be a re-export (``myapp.tasks.nightly``, imported from
	``myapp.tasks.impl``). The allow-list judges the real function, so suggestions, previews and the
	blocked-Task warning must use that name too. It is found by reading source: nothing is imported.
	"""
	records = frappe.get_all(
		"BTU Task", filters={"docstatus": ["<", 2]}, fields=["name", "function_string"], limit_page_length=0
	)
	cache: dict[str, str] = {}
	rows: list[tuple[str, str]] = []
	for each in records:
		text = each["function_string"] or ""
		if text not in cache:  # setdefault would look it up every time; this looks each path up once
			cache[text] = resolve_definition(text)
		rows.append((each["name"], cache[text]))
	return rows


def suggest_prefixes(rows: Iterable[tuple[str, str]], exclude: Iterable[Any] = ()) -> list[dict[str, Any]]:
	"""Propose a starting allow-list: one entry per exact function that a Task calls.

	Only the safest kind of entry is ever suggested. A module entry would also allow every function
	added to that module later, so anyone who wants one adds it by hand in the table. Functions already
	covered by a built-in prefix (``btu``) are left out. Risky ones are listed, and flagged, so the form
	can leave them unticked. Functions that the entries in ``exclude`` (the list as it stands) already
	cover are left out too: there is no point suggesting what is already allowed.

	Each suggestion is ``{prefix, count, tasks, risky, uncertain}``: ``prefix`` is the exact function
	path, ``count`` how many Tasks call it, ``tasks`` the first few of their names, and ``uncertain``
	whether its real name can only be checked when it runs.
	"""
	covered = BUILT_IN_PREFIXES + tuple(each for each in (normalize_prefix(item) for item in exclude) if each)
	groups: dict[str, dict[str, Any]] = {}
	for name, function_string in rows:
		if not _is_dotted_path(function_string):
			continue
		if _matches_any(function_string, covered):
			continue
		group = groups.setdefault(
			function_string,
			{
				"prefix": function_string,
				"count": 0,
				"tasks": [],
				"risky": is_risky_entry(function_string),
				"uncertain": name_is_checked_only_when_it_runs(function_string),
			},
		)
		group["count"] += 1
		if len(group["tasks"]) < MAX_TASKS_SHOWN:
			group["tasks"].append(name)
	return sorted(groups.values(), key=lambda each: (-each["count"], each["prefix"]))


def tasks_blocked_by(prefixes: Iterable[Any], rows: Iterable[tuple[str, str]]) -> list[dict[str, str]]:
	"""The Tasks whose function path would be refused if ``prefixes`` were the table's rows.

	On a site whose ``site_config.json`` sets a list, the Tasks that list refuses are included too.

	A dry run on the text of each path only. Nothing is imported, so it does not catch a path whose
	text passes but resolves to another module.
	"""
	normalized = tuple(each for each in (normalize_prefix(item) for item in prefixes) if each)
	from_site_config = site_config_policy()
	if from_site_config is not None:
		# The table is only a second list on top of site_config.json, so test both together.
		policy = replace(from_site_config, additional_prefixes=normalized)
	elif not normalized:
		return []  # an empty table with no site_config.json list means the allow-list is off
	else:
		policy = TaskPolicy(normalized, SOURCE_CONFIGURATION)
	return [
		{"task": name, "function_string": function_string}
		for name, function_string in rows
		if not (_is_dotted_path(function_string) and policy.allows(function_string))
	]


def _parse_prefix_argument(prefixes: str | list[Any] | None) -> list[Any]:
	"""Accept a JSON list, or one prefix per line or comma, from the form."""
	if not prefixes:
		return []
	if isinstance(prefixes, list):
		return prefixes
	text = prefixes.strip()
	if text.startswith(("[", "{")):
		try:
			parsed = json.loads(text)
		except ValueError:
			return []
		return parsed if isinstance(parsed, list) else []
	return [each for line in text.splitlines() for each in line.split(",")]


def site_config_command(prefixes: Iterable[Any], site: str) -> dict[str, Any]:
	"""The commands that put ``prefixes`` into ``site_config.json`` for ``site``.

	Entries are normalized and de-duplicated, in the order given. Entries that are not module paths are
	reported in ``dropped`` and left out. Everything left is a dotted identifier, so nothing in the
	JSON needs shell escaping; the site name is quoted anyway.
	"""
	kept: list[str] = []
	dropped: list[Any] = []
	for each in prefixes:
		prefix = normalize_prefix(each)
		if prefix is None:
			dropped.append(each)
		elif prefix not in kept:
			kept.append(prefix)
	list_as_json = json.dumps(kept)
	command = None
	if kept:
		command = (
			f"bench --site {shlex.quote(site)} set-config {SITE_CONFIG_KEY} '{list_as_json}' --parse\n"
			"bench restart"
		)
	return {
		"prefixes": kept,
		"dropped": dropped,
		"json": list_as_json,
		"command": command,
		"key": SITE_CONFIG_KEY,
	}


@frappe.whitelist(methods=["POST"])
def get_site_config_command(prefixes: str | None = None) -> dict[str, Any]:
	"""The ``bench set-config`` command for ``prefixes``, for the BTU Configuration toolbar. System Manager only."""
	frappe.only_for("System Manager")
	result = site_config_command(_parse_prefix_argument(prefixes), frappe.local.site)
	current = site_config_policy()
	result["current"] = list(current.prefixes) if current else []
	return result


@frappe.whitelist(methods=["POST"])
def get_task_prefix_suggestions(exclude: str | None = None) -> list[dict[str, Any]]:
	"""Propose exact functions from the Tasks that exist now. System Manager only.

	``exclude`` is the list as it stands (a JSON list), so what it already covers is not suggested again.
	"""
	frappe.only_for("System Manager")
	return suggest_prefixes(_task_rows(), _parse_prefix_argument(exclude))


@frappe.whitelist(methods=["POST"])
def preview_task_prefixes(prefixes: str | None = None) -> dict[str, Any]:
	"""Dry run: which Tasks would be refused under ``prefixes``. System Manager only."""
	frappe.only_for("System Manager")
	parsed = _parse_prefix_argument(prefixes)
	rows = _task_rows()
	blocked = tasks_blocked_by(parsed, rows)
	refused = {each["task"] for each in blocked}
	uncertain = [
		{"task": name, "function_string": text}
		for name, text in rows
		if name not in refused and name_is_checked_only_when_it_runs(text)
	]
	return {
		"blocked": blocked,
		"total": len(rows),
		"uncertain_count": len(uncertain),
		"uncertain": uncertain[: MAX_TASKS_SHOWN * 2],
	}
