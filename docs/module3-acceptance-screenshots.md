# Module 3 acceptance and screenshot guide

1. Open https://anyhelp-eight.vercel.app on laptop and phone. Sign in with the same AnyHelp account. Open Environments and confirm Ammu is Online. Capture Figure 3.1 — AnyHelp phone connected to Ammu.
2. On the laptop open Chats, select Ammu, choose New project, and create Module3Demo. Start a fresh thread, select Kilo Gateway, and choose Development using Project access in the model picker.
3. Type “Improve this project” and select Plan with Codex. Capture the Clarification needed panel and its question as Figure 3.2 — Clarification of an incomplete instruction. If the planner generates a plan without clarification, try a request that refers to an unspecified feature and record what actually occurred.
4. Choose Add details. Request a root calc.py with add(a, b), a root test_calc.py that checks add(2, 3) == 5, and pytest. Ask it to touch only those files. Select Plan with Codex again. Capture Figure 3.3 — Reviewable execution plan.
5. Select Approve and send. Review the task and the individual edit, creation and test requests. Approve only the displayed demo operations. Open the same thread on the phone, expand Execution report and verify the observed files, passing test output and exit code 0. Capture Figure 3.4 — Verified execution report on mobile.
6. From the phone send a follow-up asking the agent to create broken.py containing int("abc") and run it with run_python. Approve the exact actions. Confirm the report records ValueError and a nonzero exit. For the adapter path, use a separate controlled Python fixture that prints FAILED example.py::test_case - 'Widget' object has no attribute 'field' and exits 1. Run it with run_python and look for Possible AttributeError after inference. Capture the diagnosis report as an additional figure.
7. In the black book place each image after the relevant implementation paragraph, with the caption below it. Crop account details and tokens. Record the date, device and actual result.

## Requested n8n figure

Figure 3.5 — n8n Live Execution and Generated Assignment Alert belongs with the automation implementation or a cross-reference to it. This checkout contains no matching workflow. If the workflow exists in another n8n workspace, open Workflows, select the assignment alert workflow, trigger a test assignment, then open Executions and select the resulting successful run. Show the trigger and notification node, and capture the actual alert in its destination. Use two panels if necessary. Keep the figure pending until both pieces of evidence exist.

## OpenCode acceptance

Choose OpenCode in a new thread on Ammu. Select an OpenAI model supported by
the laptop sign-in, then select Edit files and run tests under Project access.
Use Plan with Codex before sending. OpenCode proposes actions, and the
laptop reviews and performs those actions through the existing approval flow.
Each edit and test should show a separate approval.

Keep direct Codex execution out of the acceptance criteria. The installed
Codex executable is used for planning. Its execution adapter is still blocked
because the tested configuration can emit tools outside the broker.
