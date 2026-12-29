# Phase 4.2 | Rule-based capability matching and tools

Phase 4.3 filters execution candidates before matching. See [permission controls](module4-permissions.md). The live probe below describes the earlier Phase 4.2 configuration.

In a thread, write a task, open the agent or model picker and tap
**Recommend an agent**. Select a candidate to review the proposed model.
Sending the task and approving actions remain separate decisions.

The existing authenticated device WebSocket carries agent.recommend with a
request ID, draft, optional session ID, selected agent/model, permission mode
and attachment flag. The laptop returns agent.result. The draft reaches the
laptop through the backend. Provider probes receive no task text. Recommendations
do not create sessions, execute prompts, grant permissions or change a provider.
Only one check runs at a time per laptop. Recheck after changing credentials.

## Decision rules

The registry infers tools using English keywords. It treats development CLIs
as general programming agents. It makes no language-specific quality claims.
Gateway can list, read and exclusively create restricted root files.
Codex Smart uses read-only startup with approval requests. OpenCode and Kilo
Review tools use ACP one-shot decisions. Other CLI modes rely on provider
policy. Capability metadata is not a sandbox.

Discovery reuses Sessions' executable and model lookup. Codex and Claude use
local login status and host reachability. Native Kilo and OpenCode suggestions
require a matching free model in both the local and public catalogues. Gateway
checks its fixed public model. Unverified configurations including Gemini and
Cline stay outside automatic suggestions. Manual choices remain available
according to the original discovery rules. Checks do not verify remaining
quota, actual per-model entitlement or tool support by every underlying model.

Filtering checks tool access, permission mode and attachments. Compatible
candidates rank by selected agent/model, current thread provider, fewer extra
tools, reviewed tools and free listing. Display name breaks remaining ties.
Free listing describes a catalogue entry, not a pricing guarantee.
These are explicit rules. No training data or trained recommender is used.

## Local verification

Run with backend/.venv/Scripts/python.exe from the repository root.

- backend/manual_tests/module4_selection.py runs eight deterministic checks.
- backend/manual_tests/module4_selection.py --live runs real discovery and
  service checks with an in-memory socket. It does not send a model prompt.
- backend/manual_tests/module4_graph.py covers Phase 4.1.
- module2_sessions.py tests session behaviour. Separate live provider tests
  module2_codex.py, module2_acp.py opencode, module2_gateway.py and
  module2_kilo.py exercise real accounts or services and may use quota.

The laptop probe for Python debugging with Gateway selected returned native
Kilo, OpenCode and Codex. Gateway lacked terminal access. Claude required
sign-in and Gemini and Cline were missing. Provider tests passed after fixing
early Codex queueing. The initial follow-up had arrived before thread.started.
A Codex follow-up can now wait for the native ID. Dispatch still requires
a completed turn and an existing session ID. The PWA passed lint and build.
Physical Android use, quota exhaustion and reconnection remain unverified.
