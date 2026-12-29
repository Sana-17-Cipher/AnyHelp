# AnyHelp

AnyHelp pairs a mobile web app with a Windows laptop. Start it with
`powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start_anyhelp.ps1`.
Use `stop_anyhelp.ps1` to shut down the managed services.

Copy `anyhelp.config.example.json` to `anyhelp.config.json` on a new setup.
Apply `backend/migrations/001_devices.sql` to the Supabase database before first pairing.
Credentials now live in `~/.anyhelp/device.json`; a laptop using the older path must pair again.

## Remote tasks and sessions

Configure a `projects` object in the local config. Its keys are the project names
shown on the phone, and its values are absolute paths on the laptop. Only folders
listed here and present at startup are shown.

The workspace detects local OpenCode, Codex, Claude Code, Gemini CLI, Kilo Code and Cline installs.
Each CLI uses its own local account, model settings and permission controls.
The project and provider are fixed for each conversation. The agent stores
conversation history on the laptop and reuses the provider's native session ID.

To attach a session created outside AnyHelp, add an entry to `existingSessions`
in the local config. Each entry has a `project`, a `provider` ID (`opencode`,
`codex`, `claude`, `gemini`, or `kilo`), a `nativeId`, and an optional `title`.
Restart AnyHelp to load it. The provider retains the earlier conversation context.
The AnyHelp history starts with messages sent through AnyHelp.

Cancel ends the running CLI process. A new prompt can continue a saved session
when its provider has supplied a session ID. Cline supports new prompts and history. Native continuation for Cline is pending.

## Background host and remote access

Run `./anyhelp-host.ps1 Install` once in Windows PowerShell as the intended Windows user. Use the same script with `Status`, `Stop`, `Start`, `Restart` or `Uninstall`. Stop the scheduled host before using the standalone launcher. The watchdog checks tracked processes every ten seconds. Recovery restarts the group and can interrupt work. A locked, awake laptop can run tasks. Sleep and shutdown suspend availability.

For the deployed setup, see [Android acceptance checks](docs/phone-test.md). To use the signed-in ngrok agent with the scheduled host, set `manageNgrok` to true in the ignored local configuration. Keep the backend on loopback. The tunnel is independent of the laptop agent.

Import the web directory as the Next.js root on Vercel Hobby. Set NEXT_PUBLIC_API_URL to the Serve HTTPS origin and NEXT_PUBLIC_WS_URL to its wss equivalent. Set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY to the project URL and publishable key. Keep the server secret on Windows. Deploy and add the exact production origin with a trailing slash to Supabase Authentication redirect URLs. In anyhelp.config.json set hostedFrontend to true, webUrl to the stable Vercel origin, and apiUrl to the Serve origin. Restart the host. Check Google sign-in and allow local network access if Chrome prompts. Install the production PWA from Android Chrome.

## Acceptance checks

Use the two sandbox folders only. Start the scheduled host, close the launcher, check localhost port 8000 /health and inspect .anyhelp-run/laptop-agent.log. Restart Windows and verify the same device connects after login. On Android with Tailscale active, select the laptop and sandbox, choose Codex, ask for the current directory and approve the task. Switch to mobile data while it runs, close and reopen the PWA, then confirm one user entry and one final status. Ask the agent to remember a random word without writing it, reopen the thread, verify recall, then try a separate thread. Queue another message, reject it at review, and check history. Repeat with test2. Cancel a long response and verify the child process ends. Use a disposable registration for revocation and confirm its old credential fails.

See [the feature audit](docs/module-audit.md) for the test boundary.

### Git deployments

Connect the AnyHelp GitHub repository to the existing Vercel project. Set the
Root Directory to web and the Production Branch to main. A production deployment
must finish before the hosted link serves new controls. The laptop still runs
the backend, approved tools and the local diagnosis model.
