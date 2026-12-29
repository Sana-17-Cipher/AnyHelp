# AnyHelp Module 3 | Dataset provenance

## Source and purpose

All 329 examples in the exception classification experiment came from the
evaluation logs of [Nebius SWE-agent Trajectories](https://huggingface.co/datasets/nebius/SWE-agent-trajectories/blob/68195a1450865274106246d0d0296a1d6807b88e/README.md).
The source contains 80,036 agent trajectories on GitHub issues. The study
processed seven of twelve files, covering 46,690 trajectories. The examples
are observations from tests of AI-generated patches. No manually invented
or synthetic examples were added to this particular dataset. The earlier
120-case workflow evaluation and the report-count pilot are separate studies.

## Selection and preprocessing

Of 46,690 trajectories, 41,167 had nonblank evaluation logs. Excluding repositories
in the earlier report pilot left 32,438 trajectories including empty logs.
For each log the collector examined up to 64,000 characters. It matched nine
exception types, rejected selected sensitive patterns and long messages,
masked quoted values, paths and numbers, kept up to 180 characters and required
three alphabetic words of at least two letters. The exception header supplied
the label and was excluded from model input. These are automatically derived
labels, with no independent human verification of root causes.

The 3,231 eligible message occurrences yielded 476 distinct normalised strings.
Of these, 434 belonged to the four selected classes. A cap of three messages
per repository per class left 329 examples from 183 issue IDs in 156 repositories.
Duplicate filtering does not guarantee unique underlying bugs or templates.

| Partition | Repositories | TypeError | ValueError | AttributeError | AssertionError | Total |
|---|---:|---:|---:|---:|---:|---:|
| Training | 94 | 105 | 35 | 29 | 31 | 200 |
| Validation | 31 | 31 | 12 | 11 | 8 | 62 |
| Test | 31 | 33 | 13 | 10 | 11 | 67 |
| Total | 156 | 169 | 60 | 50 | 50 | 329 |

Each repository occurs in only one partition. Only the 200 training examples
were used for weight updates. The collector selected a repository split by
minimising class imbalance across 500 seeded partitions.

## Evidence and limitations

The audit verified each Parquet SHA-256 against the publisher's pinned LFS
metadata and each frozen partition against the experiment manifest. Replaying
selection in file and row order reproduced all records in order. The original
collector stored the source file and issue ID but omitted the physical row
number. The publisher's instance_id identifies an issue and can repeat.
For 226 examples the matching row was unique within the recorded shard and
issue. The other 103 had multiple matching rows. The first-match replay
uses 261 distinct rows overall. Row offsets are reconstructed, not original
unique trajectory IDs. Repository names are decoded from instance_id.

Run from the project root with the original local inputs and internet access
for publisher metadata. The audit does not train or score the model.

    ml\.venv\Scripts\python.exe ml\audit_provenance.py

The local/provenance directory contains sources.csv with pinned downloads,
examples.csv with the frozen line number and first matching source row,
all-matches.csv with all matching rows, repositories.csv and audit.json.
Frozen file line numbers start at one. Parquet row offsets start at zero.
The audit compares masked text and label against the source log. It does
not certify the correctness of labels or the licensing of each repository.

Credit to Nebius under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The dataset card also identifies individual repository licences and the
Llama 3.1 notice for model outputs. Check applicable terms before redistribution.
