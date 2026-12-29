# Module 3 – Generative AI implementation and verification

AnyHelp uses Codex to turn a mobile instruction and selected project context into a reviewable plan. The laptop agent uses observed execution results and a locally fine-tuned SmolLM2 adapter to help explain selected Python failures.

## Dataset and preprocessing

The provenance replay reproduced all 329 messages from seven pinned Nebius SWE-agent Trajectories shards containing 46,690 trajectories. The messages came from actual benchmark execution logs for AI-generated patches. This experiment contains zero manually authored or synthetic examples. The earlier workflow and report-count pilots are separate.

The collector used exception headers as weak labels, removed those headers from model input, masked quoted values, paths and numbers, filtered sensitive patterns, and deduplicated normalised messages. It capped each repository at three examples per class. The 329 examples cover 183 issues and 156 repositories. Of these, 226 map to one matching source row and 103 map to multiple candidate rows. The audit retains all matches.

| Partition | TypeError | ValueError | AttributeError | AssertionError | Total |
|---|---:|---:|---:|---:|---:|
| Train | 105 | 35 | 29 | 31 | 200 |
| Validation | 31 | 12 | 11 | 8 | 62 |
| Test | 33 | 13 | 10 | 11 | 67 |

Each pair of partitions shares zero repositories and zero exact normalised messages. A retrospective SequenceMatcher check at 0.90 similarity flagged 19 validation and 17 test messages against training, and 10 test messages against validation. Recurring templates may inflate scores. The base model's pretraining overlap is unknown.

Credit to Nebius for [SWE-agent Trajectories at the pinned revision](https://huggingface.co/datasets/nebius/SWE-agent-trajectories/blob/68195a1450865274106246d0d0296a1d6807b88e/README.md), supplied under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Underlying repository terms and the dataset card's model-output notice also apply. The local licence register covers the 183 issue IDs. Two anytree examples use proxy commit evidence and still lack confirmed exact commit attribution. The [base model](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac) is Apache 2.0.

## Fine-tuning and held-out evaluation

The training code updates LoRA query and value projections in layers 24–29 on CPU. The selected adapter used rank 8, alpha 16, five epochs, seed 42, batch size 8, 64 input tokens, AdamW at 0.0005 and inverse-frequency weighted classification loss. Selection used validation macro F1. The saved PEFT adapter loaded successfully and changed predictions in fresh offline inference. Its weights occupy 371,760 bytes. SHA-256 is 100833af865ace904d2854a0ca8452f52b91384b6ae96d7ae7f34bec7393ccbb. Training was verified against the code, saved configuration, weights and experiment logs.

| Method | Correct / scored | Accuracy | Macro precision | Macro recall | Macro F1 |
|---|---:|---:|---:|---:|---:|
| Majority | 33/67 | 49.25% | .123 | .250 | .165 |
| Pretrained | 32/67 | 47.76% | .121 | .242 | .162 |
| Regex | 47/67 | 70.15% | .722 | .633 | .643 |
| LoRA | 53/67 | 79.10% | .844 | .751 | .771 |
| Retrieval | 47/67 | 70.15% | .692 | .688 | .686 |
| Hybrid | 51/67 | 76.12% | .762 | .730 | .737 |
| Displayed suggestions | 42/45 | 93.33% | .955 | .887 | .912 |

LoRA confusion matrix with actual classes as rows and predicted classes as columns.

| Actual | TypeError | ValueError | AttributeError | AssertionError | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| TypeError | 29 | 3 | 1 | 0 | .763 | .879 | .817 |
| ValueError | 3 | 10 | 0 | 0 | .714 | .769 | .741 |
| AttributeError | 1 | 0 | 9 | 0 | .900 | .900 | .900 |
| AssertionError | 5 | 1 | 0 | 5 | 1.000 | .455 | .625 |

The display filter covered 45/67 cases (67.16%), withheld 22, and displayed three incorrect suggestions. AssertionError recall was 5/11. These scores measure agreement with exception labels on a previously scored frozen benchmark. Solution correctness, planning accuracy and production coverage require separate measurement.

## Current AnyHelp integration

| Requirement | Status in the current build |
|---|---|
| Interpret natural-language requests and build structured plans | Verified through a real Codex planner call in the current laptop agent. The plan preserved the database constraint and asked a clarification about the filter criteria. |
| Summarise terminal output and errors | Verified with four real Python failures and 14 count-rule cases. Unlabelled Python cases can invoke the local LoRA and retrieval filter. |
| Load the adapted model in AnyHelp | Verified via the actual adapter subprocess. The masked fixture returned a persisted Possible AttributeError suggestion in 22.47 seconds including startup. Session transport was mocked. |
| Generate task reports from observed results | Verified for persisted diagnosis and observed file changes. See live execution outcome below. |
| Execute a repair using Codex | Blocked. The current provider gate rejects direct execution before creating a session. The old four-repair result is historical evidence. |
| Physical phone workflow and general explanation quality | Unverified. |

The first live Kilo Gateway attempt made the two approved file changes and reported exit code 1 because Docker Desktop was unavailable. The task correctly ended as failed.

## Independent review and reproduction

All 329 labels remain unreviewed. Have a reviewer record blind labels and reasons in ml/local/blind-labels.csv. Use Other or Unclear where necessary. Then score agreement, compare disagreements with the source logs and separately grade diagnosis explanations for evidence, factuality and actionability. Keep human results separate from automatic scores.

Run these commands from the existing repository root with the saved local inputs and virtual environments.

    ml\.venv\Scripts\python.exe ml\audit_provenance.py
    ml\.venv\Scripts\python.exe ml\benchmark_audit.py
    ml\.venv\Scripts\python.exe ml\review_diagnosis.py --score
    backend\.venv\Scripts\python.exe -X utf8 backend\manual_tests\module3_plan.py
    backend\.venv\Scripts\python.exe -X utf8 backend\manual_tests\module3_diagnosis.py
    backend\.venv\Scripts\python.exe -X utf8 backend\manual_tests\module3_flow.py
    backend\.venv\Scripts\python.exe -X utf8 backend\manual_tests\module4_project_live.py --gateway

The provenance command queries pinned publisher metadata and checks cached shards. The benchmark command loads the saved checkpoints offline and regenerates the metric files. The plan and Gateway checks make real provider requests with disposable examples. The Gateway test requires the existing Docker runtime and local pytest image. The training procedure and dependencies are in ml/TRAINING.md and ml/requirements.txt. To reproduce training in a separate working copy, use the frozen datasets and exclusion manifests and run ml/diagnose.py --train followed by --validate. Preserve the original adapter and result files.

Checklist outcome. Dataset replay, preprocessing, saved training artifacts, evaluation, baselines, limitations, product integration and documentation are verified within the stated scope. Human review is open. The real-world demonstration is partial, with the phone workflow and direct Codex repair outstanding.

After starting Docker Desktop, the live Gateway retry passed in 11.42 seconds. The report recorded Modified calc.py, Added test_calc.py, one pytest pass and exit code 0. Approvals were supplied by the fixture through the session interface.
