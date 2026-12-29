# Phase 4.3 | Permission-controlled execution on Windows

The laptop enforces permissions in orchestration/permissions.py. Phase 4.2 uses
rule-based capability matching. Selection never grants access.

## Local workflow

Start Docker Desktop with its desktop-linux context for JavaScript commands.
Start the updated local laptop agent and web client. Choose a new Kilo Code or
Kilo Gateway thread. Choose Project access before sending the first task.
Use a disposable project without watchers or credentials.

| Level | Maximum operations |
| --- | --- |
| Chat only | Conversation without project tools |
| Read | List and read eligible root text files |
| Create | Also create a new file exclusively |
| Development | Also replace reviewed text and run Python, Node, pytest or npm test |
| Advanced | Also run node --check on a standalone JS file |

Start with demo.js containing console.log(1). Request replacement with
console.log(42) and a test. Reject an edit first and verify the original.
On the next turn approve the exact replacement and test separately. Inspect
the observed modifications, output and exit status. A JavaScript file without
assertions exiting successfully only demonstrates execution.

## Boundary and limitations

- Kilo 7.10.0 on this laptop is pinned by executable digest. Review updates
  before changing the digest. The CLI runs with a temporary home and working
  directory, minimal environment, --pure, and wildcard-denied agent permissions.
  Kilo debug agent showed the two final wildcard deny rules and a temporary
  tool-output directory exception. This trusts the installed CLI to enforce its
  permissions. It is not a Windows process sandbox. CLI responses are untrusted
  JSON proposals. Kilo Gateway uses the same local tool validator directly.
  Each model round may contact the provider. The CLI uses Kilo Auto Free and
  reconstructs context from local history. Native shell and ACP are disabled.
- Codex planning remains available. The installed Codex sandbox command could
  read a sibling marker in a disposable project. Direct execution stays blocked.
  OpenCode free inference hit quota. No OpenCode execution path is enabled.
- Every file and test action needs an individual decision expiring in ten minutes.
  Explicit access can only narrow within a thread. English constraint detection
  is supplemental. Use explicit access for binding restrictions. The mechanism
  cannot enforce every possible natural-language instruction.
- Only eligible simple filenames at the project root are supported. Links,
  special files and known sensitive names/content are denied. File reads are
  limited to 24,000 bytes and writes to 12,000 characters. Approval previews
  over 16,000 characters are rejected. Edits recheck the original text and
  directory identity, then replace the file atomically. Concurrent local writers
  and watchers are outside this boundary. Do not use auto-executing workspaces.
- Node commands use the existing digest-pinned Node 24 Alpine image
  in isolated_node.py. No pulls, host mounts, credentials or external network.
  The reviewed snapshot is transferred over stdin. The container runs as UID
  1000 with a read-only root, disposable work area and resource limits. npm test runs project scripts inside the disposable container. No host shell or runtime dependency installation.
  A cancelled broker turn may leave a bounded test finishing inside Docker.
- Approved file reads and cleaned command output reach Kilo. Credential masking
  is pattern-based. Keep secrets out of projects. Automatic context and evidence
  inspection is separate from model file tools. The adjacent .audit.jsonl stores
  timestamps, hashed IDs, actions and outcomes. It is not tamper-proof.

## Local verification

Use backend/.venv/Scripts/python.exe -X utf8 with scripts in backend/manual_tests.
module4_permissions.py exercises real temporary files without provider calls.
module4_container.py checks live container restrictions and failing commands.
module4_native.py makes real Kilo requests using a disposable project and
automatically accepts only the fixture actions. It can consume provider quota.
module2_gateway.py exercises creation, memory and rejection. The legacy
module2_acp, module2_codex, module2_kilo, module3_repairs and module4_codex
tests expect direct provider access or earlier approval semantics and fail
under this policy. They remain open compatibility gaps. No Android validation.

## Project runs

Each file creation and replacement gets a separate ticket. Project tools take a
snapshot of eligible root .py files or .js files plus package.json. The user sees
the command and contents before approval. The snapshot limit is 40 files and
16,000 preview characters. Nested packages, virtual environments, node_modules
and installed project dependencies are excluded. Python uses the locally built
Dockerfile.python image with pytest 8.4.2. The exact image ID is pinned in
isolated_node.py and must be reviewed after a rebuild. Tests have a 17-second
inner timeout. Only the first 4,000 output bytes are returned.

## Legacy compatibility assessment

| Script | Cause and impact |
| --- | --- |
| module2_acp | The requested native bash echo is denied before ACP starts. This intentionally prevents native shell access. Its rejection UI path remains untested. |
| module2_kilo | The test expects a direct bash ticket and skips the new task approval. Shell access was intentionally removed. Its continuation assertion is never reached. |
| module2_codex | Even tool-free native chat and resume are unavailable. This is a real usability regression from blocking the adapter. |
| module3_repairs | Direct Codex diagnosis and repair no longer start. The local diagnosis regressions pass separately. |
| module4_codex | Live Codex graph execution is lost. Fixture graph tests still cover scheduling. |

The installed Codex sandbox permitted sibling reads. A writable workspace and
approval prompts alone do not confine reads. The current CLI has no verified
all-tools-disabled configuration here. An isolated offline container cannot
use the existing authenticated remote provider directly. Keep execution denied
until a broker-only adapter or isolated transport has passed boundary tests.
