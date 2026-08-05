# Policy Comparison AutoResearch v2

This repository provides a strict synthetic regulatory-policy classification benchmark, an Azure
AI Foundry baseline, and trusted export/scoring tools.

## Trusted operator workflow

```bash
python3 -m pip install -r requirements.txt
make validate-data test
make validate-private PRIVATE_ROOT=/path/to/operator-private-store
make export-development                         # defaults outside this repo
# Run the coding agent in the isolated development export.
make record-experiment WORKSPACE=../policy_comparison_exports/development
# Review a recorded solution.py and its solution_hash, then promote exactly that file.
make export-final SOLUTION_FROM=../policy_comparison_exports/development/autoresearch/solution.py
# Run hidden inference in the isolated final workspace, then score from the trusted checkout:
make score-final PRIVATE_ROOT=/path/to/operator-private-store \
  WORKSPACE=../policy_comparison_exports/final \
  SOLUTION_FROM=../policy_comparison_exports/development/autoresearch/solution.py
```

`EXPORT_ROOT` defaults to `../policy_comparison_exports` and can be overridden. Before allowing an
agent to run, the operator must retain the trusted checkout revision and fixed-file hashes (the
workspace manifest is a convenient record). Promotion and `record-experiment` re-hash every fixed
workspace file against the trusted checkout and reject unexpected non-artifact files. They remove
only regular PEP 3147 bytecode for allowlisted modules from `__pycache__` directories without reading
or executing it; all symlinks and other unexpected source/data files remain errors. Only the editable
development solution and declared runtime artifact contents are otherwise ignored. Each accepted
ledger row includes the exact development `solution.py` SHA-256; duplicate run IDs are rejected. The operator—not the
agent—decides which reportable experiments are accepted into `autoresearch/results.tsv`. When the
default trusted ledger is updated, `record-experiment` also refreshes its fixed development-export
copy and manifest hash so subsequent verification still checks it exactly against the checkout.

The exporter is an allowlisted copier and **does not provide sandboxing**. Its chmod settings are
advisory for accidental edits and do not stop a same-owner process from replacing files. Run an
external agent/runner in a container, VM, or distinct unprivileged identity with only the export
mounted. The repository and private store must not be mounted or readable in that identity. Trusted
promotion and scoring happen after that process has stopped. Final export freezes `solution.py` as
read-only along with every other source file. `make score-final` requires explicit private root,
final workspace, and held development solution path. It re-verifies the development export, checks
the final solution bytes and manifest record against that held hash, validates public/private
pairing, and refuses to reveal hidden aggregate metrics unless that hash has an accepted validation
ledger entry. Its output contains only aggregate metrics/reportability, never hidden rows, labels,
errors, mappings, or a confusion matrix. The final workspace manifest alone is not trusted.

## Contract

Each synthetic example has one supported pair:

| Severity | Action | Meaning |
|---|---|---|
| `NONE` | `NO ACTION` | not applicable |
| `LOW` | `REVIEW` | applicable and aligned |
| `MEDIUM` | `UPDATE` | material control gap |
| `HIGH` | `UPDATE` | direct conflict |

Predictions contain exactly `example_id`, `impact_severity`, and `action_required`. Evaluation fails
closed on malformed rows, invalid pairs, duplicates, or non-exact coverage. Public data contains 32
labeled training rows, 16 labeled validation rows, and 16 unlabeled hidden inputs. Private authored
sources, mappings, and hidden gold remain outside Git under the operator-selected `PRIVATE_ROOT`;
the selected private data path and all of its ancestors must contain no `.git` directory.

The objective is `policy-impact-score/v2`: raw =
`.55*severity_accuracy + .35*action_accuracy - .05*FPR - .05*FNR`; normalized =
`clamp(raw + .10, 0, 1)`. The concise headline `score` and `normalized_score` are the same value;
raw score is retained. A reportable run requires an uncached successful Responses smoke call, exact
hashes and coverage, and at least 95% LLM-derived logical rows. The smoke call is deliberately not
included in logical primary/repair row counters. Debug/fallback rows are nonreportable at the 16-row
boundary.

`autoresearch/solution.py` uses `DefaultAzureCredential`; configure `AZURE_AI_PROJECT_ENDPOINT`,
`AZURE_AI_MODEL_DEPLOYMENT`, and `AZURE_AI_API_VERSION` only when needed. Offline tests do not imply
a live Azure result. Manifests are consistency/audit evidence, not adversarial proof or telemetry.
The independent Agent Builder demo is under `demos/agent_builder/` and is never exported.
