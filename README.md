# Regulatory Impact Assessment Dataset

This repository contains a small synthetic JSONL dataset for evaluating a regulatory impact assessment agent. Each example pairs one real Federal Register update with one synthetic internal policy and a gold impact/action label.

## Contents

- `data/raw/federal_register_updates.json`: 35 Federal Register records fetched from the public API.
- `data/policies/synthetic_policies.json`: 30 sanitized synthetic policy records across 10 internal policy areas.
- `data/dataset/all_examples.jsonl`: 175 labeled regulation-policy examples.
- `data/dataset/train.jsonl`: 125 labeled examples for prompt and harness development.
- `data/dataset/dev.jsonl`: 25 labeled examples for iterative evaluation.
- `data/dataset/validation.jsonl`: Alias of `dev.jsonl` for compatibility with older scripts.
- `data/dataset/test_inputs.jsonl`: 25 unlabeled test examples for generating held-out predictions.
- `data/dataset/test.jsonl`: 25 labeled test examples for final scoring only.
- `schemas.py`: Pydantic schema for dataset validation.
- `build_dataset.py`: Fetches Federal Register records, creates synthetic policies, labels pairs, validates rows, and writes splits.
- `evaluate_outputs.py`: Scores model predictions against gold labels.
- `score_autoresearch.py`: Wraps evaluator metrics into one scalar score for the autoresearch loop.
- `autoresearch/`: Agent-editable experiment workspace with a harness, prompt, program instructions, outputs, run artifacts, and detailed setup notes.

## Data Sources

Regulatory updates come from the Federal Register public API search endpoint:

`https://www.federalregister.gov/api/v1/documents.json`

The builder queries these terms:

- `privacy`
- `data security`
- `cybersecurity`
- `artificial intelligence`
- `biometric`
- `breach notification`
- `data retention`

Synthetic policies are based on common NIST SP 800-53 Rev. 5 and NIST Privacy Framework control areas such as access control, audit logging, incident response, privacy notice, data minimization, retention, vendor sharing, and AI governance. Policy text is synthetic and does not copy long passages from NIST or OPP-115.

## Labels

Severity labels:

- `NONE`: regulation is outside the policy domain.
- `LOW`: regulation is relevant, but the policy already covers it.
- `MEDIUM`: regulation introduces a requirement missing from the policy.
- `HIGH`: regulation directly conflicts with the policy.

Action labels:

- `NO ACTION`
- `REVIEW`
- `UPDATE`

Current full-dataset label counts:

- Severity: `NONE=70`, `LOW=35`, `MEDIUM=35`, `HIGH=35`
- Action: `NO ACTION=70`, `REVIEW=67`, `UPDATE=38`

Current split sizes and severity balance:

- `train.jsonl`: 125 examples, `NONE=50`, `LOW=25`, `MEDIUM=25`, `HIGH=25`
- `dev.jsonl`: 25 examples, `NONE=10`, `LOW=5`, `MEDIUM=5`, `HIGH=5`
- `test.jsonl`: 25 examples, `NONE=10`, `LOW=5`, `MEDIUM=5`, `HIGH=5`

Current split boundaries:

- `train.jsonl`: 25 Federal Register updates.
- `dev.jsonl`: 5 Federal Register updates, with no overlap with train.
- `test.jsonl`: 5 Federal Register updates, with no overlap with train or dev.
- Visible `policy_id` values are opaque per-example IDs and do not encode policy family or label variant.
- Visible policy titles are unique generic labels and do not identify the policy domain or label variant.
- Visible `domain_tags` are generic control tags rather than policy-domain labels.
- `data/policies/synthetic_policies.json` is sanitized and does not expose internal label-variant metadata.
- Common shortcut phrases from earlier generated gap and contradiction templates have been reworded.

## Agent Development Workflow

Use `train.jsonl` and `dev.jsonl` while developing an agent harness or optimizing prompts. The agent can inspect labels in those files.

For held-out testing, give the agent `test_inputs.jsonl` and have it write predictions with `example_id`, `impact_severity`, and `action_required`. Score those predictions against `test.jsonl` only in a separate evaluator step. During optimization, avoid showing row-level test failures to the agent; prefer aggregate metrics so the test set remains a real holdout.

The Karpathy-style autoresearch scaffold lives in `autoresearch/`. See `autoresearch/README.md` for the full experimental setup, file boundaries, ratchet loop, and hidden-test protocol.

## Regenerate Dataset

Use Python 3.11+ with Pydantic installed.

Fetch fresh Federal Register records and rebuild all artifacts:

```bash
python3 build_dataset.py
```

Rebuild policies and JSONL examples from the existing raw Federal Register file:

```bash
python3 build_dataset.py --skip-fetch
```

The builder validates every row with `DatasetExample` from `schemas.py`, checks enum labels through Pydantic literals, requires non-empty `regulation_text` and `policy.full_text`, and rejects duplicate regulation-policy pairs.

## Evaluate Model Outputs

Expected prediction JSONL format:

```json
{"example_id":"ex_0001","impact_severity":"MEDIUM","action_required":"UPDATE"}
```

The evaluator also accepts predictions nested under a `prediction` object:

```json
{"example_id":"ex_0001","prediction":{"impact_severity":"MEDIUM","action_required":"UPDATE"}}
```

Run:

```bash
python3 evaluate_outputs.py --gold data/dataset/test.jsonl --predictions path/to/model_outputs.jsonl
```

During development, use the dev split instead:

```bash
python3 evaluate_outputs.py --gold data/dataset/dev.jsonl --predictions path/to/dev_outputs.jsonl
```

Reported metrics:

- JSON parse rate
- severity accuracy
- action accuracy
- false positive rate, where gold is `NONE` but prediction is `LOW`, `MEDIUM`, or `HIGH`
- false negative rate, where gold is `LOW`, `MEDIUM`, or `HIGH` but prediction is `NONE`
- per-class severity confusion matrix

## Smoke Test

This command uses the gold test file as predictions and should report perfect scores:

```bash
python3 evaluate_outputs.py --gold data/dataset/test.jsonl --predictions data/dataset/test.jsonl
```
