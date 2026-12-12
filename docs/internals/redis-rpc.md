# Redis RPC protocol

The BTU app sends three control commands to the scheduler:

| Command | Purpose | Sent by |
|---------|---------|---------|
| Ping | Check the scheduler is alive | **Send 'ping' to Scheduler** in BTU Configuration |
| Reload schedule (`create_task_schedule`) | Push a changed Schedule to the scheduler | Saving a BTU Task Schedule; **Resubmit all Task Schedules** |
| Cancel schedule (`cancel_task_schedule`) | Stop future runs of a Schedule | Disabling or deleting a BTU Task Schedule |

This page describes how they travel in **direct mode**, over Redis. In **webserver mode** the scheduler has no Redis access: the app pushes commands to the same Redis list, but the scheduler drains it by polling BTU's `get_pending_scheduler_commands` endpoint over HTTP, instead of with `BLPOP`. Nothing answers a ping in webserver mode.

## Why this exists

The Frappe app and BTU Scheduler daemon must exchange control commands (ping, reload schedule, cancel schedule) reliably across processes and containers. **Redis RPC** is the control channel: both sides already use the same Redis instance for Python RQ job queues, so no extra infrastructure is required.

---

## How it works

### The rendezvous model

Redis Lists have a blocking pop command: `BLPOP key timeout`. This command removes and returns an element from the list, blocking the caller for up to `timeout` seconds if the list is currently empty. When another process pushes an element to the same key, the blocked caller wakes up immediately.

BTU uses two lists per command:

1. **Command queue:** a single, well-known key (`btu:scheduler:commands`) where the Frappe web server pushes incoming commands.
2. **Response key:** a unique, per-request key (`btu:scheduler:rpc:{uuid}`) where the scheduler pushes its acknowledgement.

### Step-by-step sequence

```
Frappe Web Worker                    Redis                    BTU Scheduler Daemon

1. Generate unique response_key:
   "btu:scheduler:rpc:abc123"

2. Build command JSON:
   {
     "request_type": "cancel_task_schedule",
     "request_content": "TS-000003",
     "response_key": "btu:scheduler:rpc:abc123"
   }

3. LPUSH "btu:scheduler:commands"
   <command JSON>                ──────────────────────►

4. BLPOP "btu:scheduler:rpc:abc123"
   timeout=5                    ◄── (blocking; waits up to 5 seconds)

                                                         5. BRPOP "btu:scheduler:commands"
                                                            (was already waiting here)
                                                            ← receives the command

                                                         6. IMMEDIATELY:
                                                            LPUSH "btu:scheduler:rpc:abc123"
                                                            { "status": "ok",
                                                              "request_type": "cancel_task_schedule",
                                                              "message": "Command received by BTU Scheduler." }

7. BLPOP unblocks; reads ACK  ◄────────────────────────
8. Returns response to browser UI

                                                         9. (After ACK) Executes the cancellation.
```

### Receipt ACK, not completion ACK

The scheduler pushes its acknowledgement **before** executing the command (step 6 precedes step 9). This is intentional.

If the scheduler ACKed after execution, multiple rapid commands from the browser (e.g. cancelling five schedules quickly) could queue up and time out. Not because the scheduler is broken, but because it can only execute one command at a time. The caller's 5-second timeout would expire while the scheduler was still working through an earlier command.

By ACKing receipt immediately, the web worker unblocks in milliseconds regardless of queue depth. What the ACK actually confirms is meaningful and sufficient:

- The BTU Scheduler process is alive.
- Its Redis connection is healthy.
- Its command-dispatch loop is spinning.

Execution errors, if any, are captured in the scheduler's own logs.

---

## Key names

| Key | Owner | Purpose |
|-----|-------|---------|
| `btu:scheduler:commands` | Frappe writes, Scheduler reads | Incoming command queue |
| `btu:scheduler:rpc:{uuid}` | Scheduler writes, Frappe reads | Per-request response inbox |

The response key has a 60-second TTL set by the scheduler (`EXPIRE`). This auto-cleans orphaned keys if the web worker dies before reading its response.

---

## Command message format

```json
{
  "request_type": "cancel_task_schedule",
  "request_content": "TS-000003",
  "response_key": "btu:scheduler:rpc:abc123def456"
}
```

| Field | Type | Values |
|-------|------|--------|
| `request_type` | string | `ping`, `create_task_schedule`, `cancel_task_schedule` |
| `request_content` | string or null | Task Schedule ID for create/cancel; null for ping |
| `response_key` | string | Unique Redis key the scheduler writes its ACK to |

## ACK response format

```json
{
  "status": "ok",
  "request_type": "cancel_task_schedule",
  "message": "Command received by BTU Scheduler."
}
```

A `null` response (BLPOP timeout) means the scheduler did not respond within 5 seconds. It doesn't mean the command failed. It means the scheduler is unreachable. Check that the scheduler process is running and that both processes share the same Redis instance.
