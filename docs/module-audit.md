# AnyHelp acceptance audit

Scope: phone PWA ↔ FastAPI relay ↔ Windows laptop agent. This audit covers the two final proposed modules only.

## Module 1 — Device Registration & Connection

Local checks passed. Physical acceptance remains pending.

- Pairing and registration use the laptop-initiated request/approve/poll flow with one-time secret delivery and a legacy web-code path kept for compatibility.
- Authentication verifies Supabase JWT signatures, expiry, issuer, audience and allow-listed verified email on the phone side; the laptop uses a SHA-256 secret with constant-time comparison and Windows DPAPI storage.
- Origin checks, ownership checks, CORS allow-listing, no-store API responses and WebSocket close-on-failure enforce access boundaries. Long-lived phone sockets reverify the JWT and device ownership on every heartbeat.
- The phone shows laptop online/offline state from the relay, refreshes all device rows while the Environments screen is open, and maintains heartbeats, a dead-socket watchdog and exponential-backoff reconnects.
- Run `backend/migrations/001_devices.sql` in Supabase before first pairing. Keep one Uvicorn worker while pairing codes and rooms are process-local. The current deployment uses Vercel and ngrok. The API client sets the ngrok warning header for HTTP. A WSS upgrade and invalid-token rejection were verified separately.
- Credentials and history on Ammu were migrated to `~/.anyhelp`. The old directory is retained as a backup. Avoid re-pairing a working laptop.
- Pending physical checks: Android installation, network switching and Windows reboot/lock recovery. Tray packaging and offline support are outside this acceptance run.

## Module 2 — Remote Task & Session Management

Core flows tested locally. Mobile acceptance and provider-specific controls remain open.

- New prompts and queued continuations use `task.start` with task IDs, project, provider, model and review receipts. Duplicate task IDs are acknowledged once.
- Existing conversations continue through each provider's stored native session ID. AnyHelp-created and externally imported sessions are both continuable.
- Remote import is available from the thread options sheet via `session.import`, with project/provider validation and duplicate detection.
- Multiple projects come from the laptop allowlist; new folders can be created from the phone with `project.create`. Threads group and filter by project, and "No project" is a valid scratch workspace.
- Control actions: approve/reject review holds, remove queued prompts, stop running tasks with `task.cancel`, rename, pin, archive, restore and delete. Queued prompts now require a usable native session ID, so they cannot be stranded.
- Full task and session history is persisted device-scoped on the laptop with atomic writes, including user, assistant and status entries. The old 200-entry rolling cap was removed.
- Live process pause/resume is not supported by the one-shot CLI adapters. Provider catalogs advertise `supports_live_pause: false`; the supported controls are review hold, cancel and continuation after completion.


## Provider controls and limits

Codex Smart uses app-server with read-only defaults, one-time approvals, steering, image input and usage windows when reported. Review tools uses ACP with OpenCode or Kilo. Native CLI availability does not guarantee free capacity or connectivity. Kilo model discovery reads the local model cache. A silent Kilo process times out after five minutes.

Kilo Gateway (free) is an explicit alternative. It uses Kilo Auto free, local conversation history and one-shot consent for each supported project operation. It cannot run a shell, overwrite files, or resume native Kilo sessions. Handoffs include up to 6,000 characters. No automatic provider fallback occurs.

Use / for composer commands and @ for eligible root-level filenames. Text attachments are inserted into the message. Image support depends on provider and model. Native transcript import includes recent visible messages. Desktop and mobile share the same account and laptop agent.

Remaining verification includes a Windows restart, mobile acceptance of new controls and provider-specific availability. No Module 3 work is included.

## Kilo and queue verification

The Windows Kilo 7.10.0 ACP adapter reached model streaming on its default route but intermittently stalled before permission requests. AnyHelp configures a child-only OpenAI-compatible Kilo Gateway transport for free Kilo model IDs, retaining the Kilo executable and native session. Explicit KILO_CONFIG_CONTENT and paid models are left alone. Kilo Auto free was tested for normal chat, a denied tool, an approved echo and native continuation. The other cached free models are provider-dependent. Opt-in tests are backend/manual_tests/module2_acp.py kilo and backend/manual_tests/module2_kilo.py.

Queue pause holds future turns only. Automatic dispatch stops after cancellation, failure or restart. Resume checks the expected first queued task ID. A provider that cannot start leaves the queued item available for retry or removal.
