# ScreenPilot Design (v1)

## 1. Components
- Phone/Web app (Next.js) -> Backend (FastAPI) <- Laptop service (Python)
- The laptop connects OUTWARD to the backend, so no ports need opening.

## 2. Task states
queued -> running -> completed
                  -> failed
                  -> cancelled
running -> awaiting_approval -> running (approved)
                             -> cancelled (denied)

| State             | Meaning                                        |
|-------------------|------------------------------------------------|
| queued            | Task created, waiting for the laptop to pick up |
| running           | Agent is working                               |
| awaiting_approval | Paused, waiting for the user to approve        |
| completed         | Finished successfully                          |
| failed            | Agent crashed or returned an error             |
| cancelled         | User stopped it, or denied approval            |

(Later addition: a "planning" state before running, for the Generative AI plan.)

## 3. Messages (all JSON)

### Phone -> Backend -> Laptop
{ "type": "task.start",  "task_id": "...", "prompt": "...", "project": "...", "model": "..." }
{ "type": "task.cancel", "task_id": "..." }
{ "type": "approval.response", "task_id": "...", "approved": true }

### Laptop -> Backend -> Phone
{ "type": "device.hello",   "device_id": "..." }
{ "type": "task.status",    "task_id": "...", "status": "running" }
{ "type": "task.event",     "task_id": "...", "kind": "tool|text", "text": "..." }
{ "type": "approval.request","task_id": "...", "action": "delete file x" }
{ "type": "task.finished",  "task_id": "...", "status": "completed",
  "seconds": 15.6, "tokens": 14676, "cost": 0.0 }

## 4. Rules
- Only the backend changes a task's status in the database.
- Agents may only run inside registered project folders.
- Sensitive actions (delete, git push, install) always need approval.
## Module 1 startup and deployment

Run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start_screenpilot.ps1` from the repository root. Stop with the same command using `stop_screenpilot.ps1`. The launcher records process IDs and creation times and refuses to take over occupied ports. Stop any earlier manual servers from their own terminals or choose free ports in the config. Start and stop commands return while the services run in the background. Read the named output and error files in `.screenpilot-run`.

Copy `screenpilot.config.example.json` to `screenpilot.config.json` for a fresh checkout. Use the Supabase project URL, browser publishable key, server secret key and comma-separated account allowlist. Add the exact frontend origin to the Supabase OAuth redirect allowlist. Python and Node with npm are prerequisites. The launcher installs the pinned packages when their dependency manifests change. OpenCode is a separate prerequisite for coding tasks.

Blank public URLs start a laptop-only setup. A phone needs reachable HTTPS origins. For an existing test tunnel or reverse proxy, configure both public origins and forward to the configured loopback ports. The launcher checks these origins but does not provision them. An existing Windows credential is reused. For a first registration the agent opens the browser pairing page and connects after approval. To explicitly replace a revoked registration, stop and run the start command with `-PairAgain`.

### Permanent deployment plan

1. Deploy the Next.js build to a stable HTTPS frontend origin. Set the public Supabase key and HTTPS/API and WSS URLs at build time. Configure Supabase Google OAuth redirects for that exact origin. Check installation, icon, camera permission and OAuth return on the target phone.
2. Deploy FastAPI behind TLS on a stable API hostname with HTTP Upgrade support, a proxy idle timeout above the heartbeat interval, a readiness probe and server-only secrets. Keep one application worker until pairing state, throttles and WebSocket routing have shared storage or coordination. Validate origin restrictions and owner checks through the deployed reverse proxy.
3. Package the Windows agent after the hosted acceptance run. Keep DPAPI and per-user credentials, add a signed executable, a per-user tray lifecycle with explicit disconnect and reconnect, and logs that omit credentials and pairing codes. The tray can reuse the existing browser pairing page. Add installer and update behavior only in the final deployment phase.
4. Run phone installation, authenticated QR scan, safe two-way messaging, network interruption, reconnect without repairing, unpair and rejection of the old credential against the permanent origins.
