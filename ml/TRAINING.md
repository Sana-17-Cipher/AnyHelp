# Module 3 | Local report adaptation

## Decision and scope

Use HuggingFaceTB/SmolLM2-135M-Instruct at revision
12fd25f77366fa6b3b4b768ec3050bf629380bac for a constrained reporting pilot.
Model card https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct
(Apache 2.0). The 16 GB Windows laptop has Intel integrated graphics.
CPU LoRA avoids a paid service. Codex remains the planner and coding provider.
This experiment measures a narrow recommendation decision. It cannot
establish general task planning, error diagnosis or overall product accuracy.

## Evidence and labels

Credit: Nebius, SWE-agent trajectories, CC BY 4.0,
https://huggingface.co/datasets/nebius/SWE-agent-trajectories
https://creativecommons.org/licenses/by/4.0/
Collected 26 December 2026. The source contains agent evaluations on software
repositories. These are real execution outcomes from the benchmark, not
individual AnyHelp users' activities. The collection script samples three
rows every 820 indices starting at 350. It keeps the first consistent pytest
summary per window, removes duplicate issue identifiers, excludes errors
and retains only numeric counts and provenance. No repository code, patches,
personally identifying text or full logs are used as training examples.
The revision is the metadata revision observed during research. The live
rows endpoint does not guarantee immutable content. Preserve the snapshot.

The 88 examples cover 70 repositories. Use 65 rows for training, 11 for
validation and 12 for testing, grouped by repository, seed 42. The initial
120 candidate records stay separate. Reference recommendations are derived
by a rule from observed failures, not human-authored labels. The model
learns to continue a count summary with a suggested next action. At inference
it ranks two allowed sentences by mean token negative log likelihood.
A rule checks consistency before display. This task can also be solved by
the rule alone, which is a perfect reference by construction.

## Reproduction

From the project root in Windows PowerShell, create the isolated environment
and install the packages once. Keep the local directory private.

    python -m venv ml/.venv
    ml/.venv/Scripts/python.exe -m pip install -r ml/requirements.txt
    ml/.venv/Scripts/python.exe ml/fetch_model.py
    ml/.venv/Scripts/python.exe ml/collect_reports.py
    ml/.venv/Scripts/python.exe ml/report_model.py
    ml/.venv/Scripts/python.exe ml/train_report.py

Skip collection if reports.jsonl already exists. The collector uses exclusive
creation. Compare the baseline and selected checkpoint on identical inputs.
The trainer updates rank-8 query/value adapters on the final six layers,
alpha 16, three epochs, batch size four, AdamW learning rate 0.001.
Choose the earliest epoch with best validation accuracy. Report raw held-out
decisions before the runtime safety check. The validation and test sets
each include only two all-pass cases. Always report both class counts.

## Experiment log, 26 December 2026

Run 1 updated 92,160 parameters out of 134,607,168. All three validation
scores were 9/11. On the original test, base and adapted both scored 10/12
by always recommending failure review. The first adapter is retained for
audit only. This result prompted a second development iteration.

Run 2 (train_report.py --balanced) resampled 31 passing train cases with
replacement and used loss on the first response token to distinguish the
two sentences. Ranking at evaluation still uses full sentence mean loss.
Validation correct counts were 10, 9 and 10 of 11. Epoch 1 selected.
The earlier test partition is retired for further model selection.
fresh_test.py sampled separate issues with a different offset schedule and
excluded all 70 original repositories. compare_reports.py compared both
models once on 14 cases from 14 additional repositories.
The base ranked the right action for 7/7 failures and 0/7 passing cases.
The revised adapter scored 7/7 and 1/7 respectively. Overall accuracy rose
from 50.0% to 57.1%. This difference is one example. The deterministic
reference scores 14/14 by definition. No generalisation claim is warranted.

Run 2 is connected locally as an optional reporting suggestion. The
execution record is authoritative. Only one recognised nonempty summary
without error counts qualifies. Disagreements suppress the suggestion.
No model approval, routing or execution authority is granted. Local adapter
checks for 1 failed with 4 passed and 9 passed returned consistent advice.
The new UI was type-checked. Mobile display and deployed service are untested.
Training environment, per-case predictions and adapter weights are under
ml/local. The earlier 120-candidate planning collection is separate.

## Failure diagnosis

26 December 2026. This supersedes the runtime pilot described above.
Explicit summaries now use count rules (14/14 on the old regression set).
The old 57.14% pilot measured a different problem and cannot be used as the
baseline for this new task. Codex remains responsible for planning and coding.

### Data and protocol

From Nebius SWE-agent trajectories (credit and link above), revision
68195a1450865274106246d0d0296a1d6807b88e, shards 0 through 6, we extracted
pytest and exception messages. We used the exception header as a weak label,
removed it from the input, excluded sensitive patterns, masked quoted values,
numbers and paths, and limited length. The four classes are TypeError,
ValueError, AssertionError and AttributeError. These are observed types,
not independently annotated root causes. Related templates can recur.
We excluded earlier report-pilot repositories, deduplicated normalised text,
limited each class to three messages per repository and balanced splits by
class counts without using model outputs. The train, validation and test
partitions contain 200, 62 and 67 examples from 94, 31 and 31 disjoint
repositories respectively. The 120 earlier workflow cases are separate.

CPU LoRA on the same pinned SmolLM2 used q and v projections in layers 24-29,
alpha twice rank, seed 42, batches of 8, maximum 64 tokens, AdamW, inverse
frequency weighted cross-entropy over four distinct first-token logits.
Rank 4 at 0.001 for three epochs achieved 0.681 validation macro F1.
Rank 8 at 0.0005 for five epochs won at 0.700. We compared character
3-5 gram nearest matches and an ensemble adding 0.25 times model probability
to each similarity. The app offers the ensemble suggestion when the top
similarity reaches 0.50 and matches the combined decision, or at 0.35
when the neural and nearest-match decisions agree. Validation accepted
42/62 with 39 correct. The rule was fixed before a single test run.

### Held-out scores

| Method | Correct | Accuracy | Macro precision | Macro recall | Macro F1 | Mean ms |
|---|---:|---:|---:|---:|---:|---:|
| Base | 32/67 | 47.76% | .121 | .242 | .162 | 107.8 |
| LoRA | 53/67 | 79.10% | .844 | .751 | .771 | 106.8 |
| Retrieval | 47/67 | 70.15% | .692 | .688 | .686 | 3.4 |
| Combined before filtering | 51/67 | 76.12% | .762 | .730 | .737 | 110.2 |
| Suggestions shown only | 42/45 | 93.33% | .955 | .887 | .912 | 111.2 |

The final row covers 67.16% of cases. Three suggestions were wrong and
22 were withheld. LoRA alone performed best at full coverage. The app keeps
the preselected filtered rule. Timings exclude model startup, which took
about 8-18 seconds including inference in two local checks. Reports save first.
No claim of global planning accuracy or human-rated explanation quality follows.
Use fresh repositories before evaluating future changes.

### Product checks and reproduction

The laptop uses observed headers directly. Only unlabelled Python pytest
summaries matching the supported format trigger offline inference. The app
renders a fixed explanation for a recognised result, marked as an estimate.
It never treats predictions as execution success or authorisation. Real
unlabelled messages may differ from the masked evaluation set. Other
languages retain rule-based hints. No training on personal chat history.

From the project root use the ml virtual environment with requirements.txt.
With the prior reports.jsonl and fresh-test.jsonl exclusions present under
ml/local, run ml/collect_errors.py --freeze on a clean split directory.
The collector verifies pinned shards against diagnosis-results.json.
Run ml/diagnose.py --train, then --validate. The --final command uses
exclusive file creation. Preserve the recorded final run. The local adapter
and training index are required for inference. See diagnosis-results.json
for hashes, epoch metrics, class breakdowns and timing.

Backend manual checks module2_sessions.py, module3_plan.py, module3_flow.py
and module3_diagnosis.py passed. These used disposable projects, mocked
transport, real Codex and a real local adapter subprocess. The 120 cases
were input checks. Frontend lint and production build passed. No deployment.
Physical phone, live network reconnection and real-world diagnosis coverage
remain unverified. In a local build open a project, request a plan, clarify
an ambiguous change, review and approve, then inspect Execution report after
a second follow-up. Verify both reports remain visible and match the files.
