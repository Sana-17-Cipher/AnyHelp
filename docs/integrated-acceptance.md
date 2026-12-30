# Integrated acceptance test for AnyHelp Modules 3 and 4

Run from the repository root in PowerShell, with the paired laptop awake, Docker running, OpenCode signed in and the local LoRA adapter installed. Use a disposable project. No training or dataset download is required.

## Laptop diagnosis
Open http://localhost:3000 and sign in. Select Ammu, then open a new thread. Paste this redacted diagnostic fixture in the composer.

    FAILED example.py::test_case - 'Widget' object has no attribute 'field'

Choose **Diagnose on laptop**. Do not send the prompt. Capture the Local diagnosis panel showing both the LoRA prediction and retrieval result. The expected label is AttributeError. This checks inference and routing on one known example, not accuracy. The selected coding agent does not perform this action. The text travels to the laptop over the authenticated connection. Use only sanitized logs.

Replace the draft with the following and repeat.

    test_calc.py:5: AssertionError

Expect direct traceback evidence with no model inference. An uncertain prediction can result in no recommendation. Clear the draft afterwards.

## Integrated project
1. Create a fresh project. Choose OpenCode, openai/gpt-6.2-sol and Edit files and run tests.
2. Plan an ambiguous request such as Improve this project. Record whether the planner requests clarification. Give this specific goal when prompted.
   Create calc.py with add(a,b) returning a+b. Create test_calc.py asserting add(2,3)==5. Run pytest. Do not change any other files.
3. Review the generated plan and constraints. Keep the Steps heading. Use these three bullets for a repeatable test.

       - Create calc.py with add(a,b) returning a+b.
       - Create test_calc.py importing add from calc and asserting add(2,3)==5 in test_add.
       - Run pytest and report the result.

4. Select Review and run each step separately. Review the first step and approve only the intended operation. Reload before approving step two. Confirm step one remains complete. Finish the plan and capture the three step states, two file changes and final pytest exit code 0 with one pass.
5. In a separate disposable project, repeat and reject a step approval. Confirm no subsequent step runs. For retry testing, reject a file operation after approving the step. Review the files and select Review retry of this step. Check a fresh approval is required. No more than three retries are offered per failed step.
6. Repeat on a phone after the web build is published. Switch networks between approvals, reconnect and check for duplicate writes. Capture the plan, approval, evidence, local model result and final report. Do not include credentials.

## Reproducible developer checks
Run each script with laptop-agent\.venv\Scripts\python.exe -X utf8 from the repository root.

- backend/manual_tests/module3_diagnosis.py runs real adapter inference and checks explicit exception handling.
- backend/manual_tests/module3_flow.py checks 120 candidate inputs and an offline provider fixture.
- backend/manual_tests/module4_graph.py checks ordering, restart, failure, fresh approvals and retry limits.
- backend/manual_tests/module4_permissions.py and module4_selection.py check policy and rule-based selection.
- backend/manual_tests/module4_container.py and module4_projects.py exercise Docker isolation, pytest, Python, Node and npm test.
- backend/manual_tests/module4_workflow_live.py uses real planning, OpenCode and Docker in a temporary folder. It replaces the step bullets with a controlled fixture, uses an in-process transport and approves only fixture actions. It can consume provider quota.

## Scope
Only the selected project files in the supported scan are compared. A tool receipt does not establish that program semantics are correct. Review response-only steps manually. The broker is limited to supported root-level files and offline commands. Direct unrestricted provider shells remain blocked. The local model estimates four Python exception types. Human validation, mobile interaction and authenticated network recovery must be recorded separately.
