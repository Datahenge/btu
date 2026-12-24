"""Redis RPC client for communicating with the BTU Scheduler daemon."""

import json
import uuid
from enum import Enum
from typing import TYPE_CHECKING, Any

import frappe

if TYPE_CHECKING:
	import redis

# Redis key where the BTU Scheduler daemon listens for incoming commands.
REDIS_COMMAND_QUEUE = "btu:scheduler:commands"

# Prefix for per-request response keys.  Each call appends a UUID: btu:scheduler:rpc:{uuid}
REDIS_RPC_RESPONSE_PREFIX = "btu:scheduler:rpc"

# How long (seconds) the web worker blocks waiting for the scheduler's receipt ACK.
# The scheduler ACKs on receipt, before executing, so this should be near-instant
# under normal conditions.  5 seconds is generous; a timeout means the scheduler is
# down, unreachable, or its Redis connection is broken.
REDIS_RPC_TIMEOUT_SECONDS = 5


class RequestType(Enum):
	"""Command types accepted by the BTU Scheduler daemon."""

	create_task_schedule = 0
	ping = 1
	cancel_task_schedule = 2


def _get_redis_connection() -> redis.Redis[str]:
	"""Return a Redis connection pointed at Frappe's RQ database."""
	import redis as redis_lib

	return redis_lib.from_url(frappe.local.conf.redis_queue, decode_responses=True)


def _scheduler_poll_mode() -> bool:
	"""
	True when the BTU Scheduler daemon is running with BTU_SCHEDULER_CONNECTIVITY_MODE=webserver.

	Set via site_config.json / common_site_config.json key 'btu_scheduler_connectivity_mode'.
	Must match the scheduler daemon's own env var — see
	docs/technical/04-webserver-only-architecture.md in btu_scheduler_py. In poll mode, the
	daemon pulls commands via get_pending_scheduler_commands() instead of blocking on
	Redis RPC, so nothing will ever answer a BLPOP wait here.
	"""
	return frappe.conf.get("btu_scheduler_connectivity_mode", "direct") == "webserver"


LAST_POLL_CACHE_KEY = "btu_scheduler:last_poll_utc"
# A webserver-mode daemon polls every scheduler_polling_interval (30 s by default); after this
# many seconds without a poll it is reported as not polling.
POLL_STALE_AFTER_SECONDS = 120


def record_scheduler_poll() -> None:
	"""Remember when the webserver-mode daemon last polled for commands (its liveness signal)."""
	from datetime import UTC, datetime

	frappe.cache.set_value(LAST_POLL_CACHE_KEY, datetime.now(UTC).isoformat())


STATE_NEVER_POLLED = "never_polled"
STATE_STOPPED = "stopped"
STATE_CONNECTED = "connected"

_SECONDS_PER_MINUTE = 60
_SECONDS_PER_HOUR = 3600
_SECONDS_PER_DAY = 86400


def elapsed_text(seconds: int) -> str:
	"""A short, human duration: '45 seconds', '1 minute', '3 hours', '2 days'."""
	seconds = max(int(seconds), 0)
	for size, singular, plural in (
		(_SECONDS_PER_DAY, "day", "days"),
		(_SECONDS_PER_HOUR, "hour", "hours"),
		(_SECONDS_PER_MINUTE, "minute", "minutes"),
	):
		if seconds >= size:
			count = seconds // size
			return f"{count} {singular if count == 1 else plural}"
	return f"{seconds} {'second' if seconds == 1 else 'seconds'}"


def _describe_poll_state(status: dict[str, Any]) -> None:
	"""Add ``state``, ``message`` and ``indicator`` to a webserver-mode status.

	Orange means the scheduler has not connected (expected on a new or test site), red means it was
	connected and went quiet, green means it is connected.
	"""
	if status["last_poll_utc"] is None:
		status.update(
			state=STATE_NEVER_POLLED,
			indicator="orange",
			message=frappe._(
				"The BTU Scheduler has not contacted this site yet. This site is in webserver mode, so "
				"recurring Task Schedules will not run until the scheduler is started and pointed at this site."
			),
		)
	elif status["polling"]:
		status.update(
			state=STATE_CONNECTED,
			indicator="green",
			message=frappe._("The BTU Scheduler is connected (last contact {0} ago).").format(
				elapsed_text(status["seconds_since_poll"])
			),
		)
	else:
		status.update(
			state=STATE_STOPPED,
			indicator="red",
			message=frappe._(
				"The BTU Scheduler last contacted this site {0} ago. It may have stopped, so recurring "
				"Task Schedules are not running."
			).format(elapsed_text(status["seconds_since_poll"])),
		)


def scheduler_status() -> dict[str, Any]:
	"""Connectivity mode and, in webserver mode, when the daemon last polled and what to tell the user."""
	from datetime import UTC, datetime

	poll_mode = _scheduler_poll_mode()
	status: dict[str, Any] = {
		"poll_mode": poll_mode,
		"last_poll_utc": None,
		"seconds_since_poll": None,
		"polling": None,
		"state": None,
		"message": None,
		"indicator": None,
	}
	if poll_mode:
		last_poll = frappe.cache.get_value(LAST_POLL_CACHE_KEY)
		if last_poll:
			seconds = int((datetime.now(UTC) - datetime.fromisoformat(last_poll)).total_seconds())
			status.update(
				last_poll_utc=last_poll,
				seconds_since_poll=seconds,
				polling=seconds <= POLL_STALE_AFTER_SECONDS,
			)
		else:
			status["polling"] = False
		_describe_poll_state(status)
	return status


class SchedulerAPI:
	"""Redis RPC client for the BTU Scheduler daemon (see docs/scheduler/redis-rpc.md)."""

	@staticmethod
	def send_ping() -> dict[str, Any] | None:
		"""Ask the BTU Scheduler to reply with a receipt acknowledgement."""
		return SchedulerAPI().send_message(RequestType.ping, content=None)

	@staticmethod
	def reload_task_schedule(task_schedule_id: str) -> dict[str, Any] | None:
		"""Reload a Task Schedule in RQ without triggering immediate execution."""
		return SchedulerAPI().send_message(RequestType.create_task_schedule, content=task_schedule_id)

	@staticmethod
	def cancel_task_schedule(task_schedule_id: str) -> dict[str, Any] | None:
		"""Ask the BTU Scheduler to remove a Task Schedule from RQ."""
		return SchedulerAPI().send_message(RequestType.cancel_task_schedule, content=task_schedule_id)

	def send_message(self, request_type: RequestType, content: str | None) -> dict[str, Any] | None:
		"""Send a typed command to the scheduler and return its JSON acknowledgement."""
		if not isinstance(request_type, RequestType):
			raise TypeError("Argument 'request_type' must be an enum of RequestType.")
		return self._send_message_via_redis_rpc(request_type.name, content)

	def _send_message_via_redis_rpc(
		self, request_type_name: str, content: str | None
	) -> dict[str, Any] | None:
		"""
		Push a scheduler command. In direct mode, block-wait for the receipt ACK (or return
		None). In poll mode (_scheduler_poll_mode()), the daemon isn't listening on Redis at
		all — it polls get_pending_scheduler_commands() on its own schedule — so push the
		command without a response_key and return a synthetic "queued" acknowledgement
		immediately instead of waiting on a BLPOP nothing will ever answer.
		"""
		poll_mode = _scheduler_poll_mode()
		response_key = None if poll_mode else f"{REDIS_RPC_RESPONSE_PREFIX}:{uuid.uuid4().hex}"
		command = json.dumps(
			{
				"request_type": request_type_name,
				"request_content": content,
				"response_key": response_key,
			}
		)

		try:
			redis_conn = _get_redis_connection()
			redis_conn.lpush(REDIS_COMMAND_QUEUE, command)

			if poll_mode:
				return {
					"status": "queued",
					"request_type": request_type_name,
					"message": "Command queued; BTU Scheduler polls for commands periodically (connectivity_mode=webserver).",
				}

			# BLPOP blocks until the scheduler pushes an ACK, or the timeout expires.
			result = redis_conn.blpop(response_key, timeout=REDIS_RPC_TIMEOUT_SECONDS)

			if result is None:
				frappe.logger("btu").warning(
					"BTU Scheduler did not acknowledge command '%s' within %s seconds. "
					"Scheduler may be down or Redis connectivity is broken.",
					request_type_name,
					REDIS_RPC_TIMEOUT_SECONDS,
				)
				return None

			_, response_json = result  # BLPOP returns (key_name, value)
			return json.loads(response_json)

		except Exception as ex:
			frappe.logger("btu").error("Error communicating with BTU Scheduler via Redis RPC: %s", ex)
			return None
