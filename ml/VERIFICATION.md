# AnyHelp | Module 3 verification, 27 December 2026

The 67-message comparison is a retrospective replay of a previously scored test
set. No parameters were updated. The regex baseline was added after the original
experiment and uses the same masked input, with TypeError as its fallback.
The original recorded per-class scores were reproduced. Fresh data would be
required to evaluate changes made in response to these results.

| Method | Correct | Accuracy | Macro F1 |
|---|---:|---:|---:|
| Training majority | 33 | 49.25% | .1650 |
| Original SmolLM2 | 32 | 47.76% | .1616 |
| Regex | 47 | 70.15% | .6434 |
| LoRA | 53 | 79.10% | .7707 |

See benchmark-audit.json for every matrix, per-class scores and support.
Rows are observed classes. The fifth column contains abstentions. The filtered
method scores only the predictions shown. Its coverage was 45/67. Accuracy
of the four-way classification does not measure whether a fix works.

## Independent review

Use ml/local/blind-labels.csv. Enter TypeError, ValueError, AttributeError,
AssertionError, Other or Unclear in review_label. Use Unclear if truncation or
masking removed decisive details. Record reviewer initials and a brief reason.
Keep original columns intact and save as UTF-8 CSV. Do not consult predictions
before review. Run ml\.venv\Scripts\python.exe ml/review_diagnosis.py --score
from the project root. Investigate disagreements using the source log before
changing any annotations. Version corrections separately. Masked-message
agreement measures interpretability, while header extraction can be checked
against the original exception line. No human ratings are claimed.

## Solution verification

backend/manual_tests/module3_repairs.py uses the existing session and approval
path with simulated transport and real Codex in a temporary local folder.
Four intentionally faulty programs reproduced the expected exceptions.
Codex proposed corrected expressions. The harness only ran expressions matching
pre-reviewed syntax trees. All four passed one reproducer and two additional
inputs each. This checks small repairs, not arbitrary patches or production
incident performance. The reporting adapter suggests checks and does not
generate the code. See ml/local/repair-check.json.

## Attribution and scope

Credit Nebius, [SWE-agent Trajectories](https://huggingface.co/datasets/nebius/SWE-agent-trajectories),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Changes include
masking, filtering, deduplication and splitting as described in PROVENANCE.md.
Respect the dataset card's Llama 3.1 output notice and underlying project terms.
The base checkpoint is [HuggingFaceTB SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct)
under Apache 2.0, adapted locally with LoRA.

See ml/local/provenance/licenses.csv. Attribution metadata comes from
[Nebius SWE-bench-extra](https://huggingface.co/datasets/nebius/SWE-bench-extra)
for 179 issues, and [SWE-bench dev](https://huggingface.co/datasets/princeton-nlp/SWE-bench)
with GitHub licence lookups for three pvlib issues. The anytree issue uses
[PR 232](https://github.com/c0fec0de/anytree/pull/232) as a proxy only.
Its two examples have unconfirmed dataset commit provenance. The register
does not constitute permission to redistribute underlying material.
