# Autoresearch Experiment

This directory is the agent-editable workspace for a Karpathy-style autoresearch loop adapted to policy impact classification.

The purpose is to let a coding agent repeatedly improve a prediction harness and prompt against the labeled development set, while preserving a genuinely held-out test set for final scoring.

## Goal

Given a regulatory update and an internal policy, produce:

```json
{"example_id":"ex_0001","impact_severity":"MEDIUM","action_required":"UPDATE"}
```

The model is scored against the gold labels with:

- `impact_severity`: one of `NONE`, `LOW`, `MEDIUM`, `HIGH`
- `action_required`: one of `NO ACTION`, `REVIEW`, `UPDATE`

The scalar objective used for the ratchet loop is:

```text
score = 0.55 * severity_accuracy
      + 0.35 * action_accuracy
      - 0.05 * false_positive_rate
      - 0.05 * false_negative_rate
```

The score is intentionally severity-heavy because identifying policy impact is the primary task. Action accuracy matters, but it is downstream of severity. False positives and false negatives are penalized separately because both are operationally expensive.

## File Boundaries

Agent-editable files:

- `autoresearch/harness.py`: prediction harness. The agent may change parsing, prompting, model calls, retries, and local heuristics here.
- `autoresearch/prompt.md`: task prompt used by the harness.
- `autoresearch/program.md`: operating instructions for the autoresearch agent. In the strictest setup, humans edit this and the agent only reads it.
- `autoresearch/results.tsv`: append-only experiment ledger.
- `autoresearch/outputs/`: prediction outputs.
- `autoresearch/runs/`: detailed run artifacts.

Fixed files:

- `schemas.py`: dataset schema.
- `evaluate_outputs.py`: metric implementation.
- `score_autoresearch.py`: scalar scoring wrapper.
- `data/dataset/train.jsonl`: labeled examples available for development.
- `data/dataset/dev.jsonl`: labeled examples used by the iteration loop.
- `data/dataset/test_inputs.jsonl`: unlabeled held-out examples.
- `data/dataset/test.jsonl`: labeled held-out answers. Remove this from the agent workspace before running a real test.

Dataset hardening:

- Splits are grouped by Federal Register update, so train/dev/test do not share `regulation_id` values.
- Visible `policy_id` values are opaque per-example IDs.
- Visible policy titles are unique generic labels and do not disclose policy domain or internal variants such as aligned, gap, or contradiction.
- Visible `domain_tags` are generic control tags rather than domain labels.
- The public synthetic policy catalog is sanitized and omits internal variant metadata.
- Common shortcut phrases from earlier generated gap and contradiction templates have been reworded.
- The hidden test label file should still be removed from the agent-readable workspace for a real run.

## Recommended Directory Layout

```text
policy_comparison/
  autoresearch/
    README.md
    program.md
    prompt.md
    harness.py
    results.tsv
    outputs/
      .gitkeep
    runs/
      .gitkeep
  data/
    dataset/
      train.jsonl          # 125 labeled examples, 25 regulations
      dev.jsonl            # 25 labeled examples, 5 held-out regulations
      test_inputs.jsonl    # 25 unlabeled examples, 5 held-out regulations
      test.jsonl           # 25 labeled examples for final scoring only
  evaluate_outputs.py
  score_autoresearch.py
  schemas.py
```

Before a serious hidden-test run, move `data/dataset/test.jsonl` outside any workspace the agent can read. Keep only `test_inputs.jsonl` visible.

## Azure Foundry Runtime

This experiment is intended to run in Azure ML / Azure AI Foundry.

The harness must use an LLM as the primary comparison method for valid dev/test scoring runs. Deterministic rules and keyword matching are useful for prompt construction, validation, retries, caching, or conservative per-row fallbacks after parse failure, but they must not be the main classifier and must not override valid model predictions.

When the harness uses the LLM, it should connect through the Foundry project endpoint, not a raw `*.openai.azure.com` endpoint.

Expected Azure ML packages:

- `azure-ai-projects`
- `azure-ai-agents`
- `azure-identity`
- `openai`

In this environment, install the OpenAI SDK too, because `AIProjectClient.get_openai_client()` depends on it.

Default project endpoint:

```text
https://aifnd-smartrtr-zk576cntxhzjs.services.ai.azure.com/api/projects/smartrtr
```

Default model deployment:

```text
gpt-4o-1
```

Recommended environment setup:

```bash
python3 -m pip install --upgrade azure-ai-projects azure-ai-agents azure-identity openai
export PROJECT_ENDPOINT="https://aifnd-smartrtr-zk576cntxhzjs.services.ai.azure.com/api/projects/smartrtr"
export MODEL_DEPLOYMENT="gpt-4o-1"
export OPENAI_API_VERSION="2025-03-01-preview"
az login
```

The harness should use `DefaultAzureCredential`, so local runs can authenticate through Azure CLI and Azure ML jobs can authenticate through the managed identity or configured workload identity.

The `OPENAI_API_VERSION` setting is important for Responses API calls in this environment. Older API versions may return `404 Resource not found` or `400 ... enabled only for api-version 2025-03-01-preview and later`.

Client pattern:

```python
import os

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

project_endpoint = os.environ.get(
    "PROJECT_ENDPOINT",
    "https://aifnd-smartrtr-zk576cntxhzjs.services.ai.azure.com/api/projects/smartrtr",
)
model_deployment = os.environ.get("MODEL_DEPLOYMENT", "gpt-4o-1")

client = AIProjectClient(
    endpoint=project_endpoint,
    credential=DefaultAzureCredential(),
)
openai_client = client.get_openai_client()

response = openai_client.responses.create(
    model=model_deployment,
    input=prompt,
)
```

Script-tested pattern for this repo environment:

```python
import os

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

project_endpoint = os.environ.get(
    "PROJECT_ENDPOINT",
    "https://aifnd-smartrtr-zk576cntxhzjs.services.ai.azure.com/api/projects/smartrtr",
)
model_deployment = os.environ.get("MODEL_DEPLOYMENT", "gpt-4o-1")
api_version = os.environ.get("OPENAI_API_VERSION", "2025-03-01-preview")

client = AIProjectClient(endpoint=project_endpoint, credential=DefaultAzureCredential())
openai_client = client.get_openai_client(api_version=api_version)

response = openai_client.responses.create(
    model=model_deployment,
    input="Tell me one short sentence about a unicorn.",
)

print(response.output_text)
```

Use `response.output_text` as the model output. A production harness should parse JSON from that output, validate the enum values, and retry with a repair prompt if parsing fails.

For a valid scoring run, the harness should fail fast if the Azure client cannot be constructed or a pre-run smoke-test model call fails. It should not silently switch the whole dataset to deterministic heuristics. The only exception is an explicit local-debug run with `--no-llm`, which should not be used for reported scores.

Each run should log enough metadata to audit LLM usage:

- model deployment,
- project endpoint,
- whether `--no-llm` was used,
- number of primary LLM calls,
- number of repair LLM calls,
- number of rows using parsed LLM output,
- number of rows using fallback output,
- cache hits, if caching is enabled.

Treat a run as invalid if fewer than 95 percent of evaluated rows used parsed LLM output.

Do not commit API keys, bearer tokens, tenant-specific secrets, or local credential files. The only values that should live in this repository are the non-secret project endpoint and deployment name.

## Development Loop

Use `train.jsonl` for examples, prompt design, and inspection. Use `dev.jsonl` for repeated scoring.

One experiment should follow this loop:

1. Read `program.md`, `prompt.md`, `harness.py`, and recent `results.tsv` entries.
2. Form one concrete hypothesis for improving dev score.
3. Edit only the agent-editable files.
4. Generate predictions for `dev.jsonl`.
5. Score the predictions with `score_autoresearch.py`.
6. If the scalar score improves, keep the change and append the result to `results.tsv`.
7. If the score is equal or worse, revert the change and append the failed experiment to `results.tsv`.
8. Continue until stopped.

Example commands:

```bash
python3 autoresearch/harness.py \
  --input data/dataset/dev.jsonl \
  --output autoresearch/outputs/dev_predictions.jsonl

python3 score_autoresearch.py \
  --gold data/dataset/dev.jsonl \
  --predictions autoresearch/outputs/dev_predictions.jsonl \
  --json
```

## Final Test Protocol

The final test should not be part of the optimization loop.

Recommended protocol:

1. Move `data/dataset/test.jsonl` outside the agent-readable workspace.
2. Leave `data/dataset/test_inputs.jsonl` in place.
3. Ask the agent to produce predictions:

```bash
python3 autoresearch/harness.py \
  --input data/dataset/test_inputs.jsonl \
  --output autoresearch/outputs/test_predictions.jsonl
```

4. In a separate evaluator context that has access to test labels, run:

```bash
python3 score_autoresearch.py \
  --gold /path/outside/agent_workspace/test.jsonl \
  --predictions autoresearch/outputs/test_predictions.jsonl \
  --json
```

5. Return only aggregate metrics to the agent. Do not return row-level test failures during optimization.

## Anti-Leakage Rules

- The agent must not read `test.jsonl` during development.
- The agent must not infer labels from filenames, ordering, or prior logs.
- The agent may inspect row-level failures on `train.jsonl` and `dev.jsonl`.
- The agent should receive at most a small number of final hidden-test scores.
- Do not tune prompts after seeing hidden-test failures.
- If `test.jsonl` was visible during an optimization run, treat that run as contaminated and create a new hidden split.

## Experiment Ledger

Each row in `results.tsv` should record:

```text
timestamp	experiment_id	split	score	severity_accuracy	action_accuracy	false_positive_rate	false_negative_rate	status	notes
```

Use `status=kept` for improvements, `status=reverted` for regressions, and `status=crashed` for failed runs.

## Current Baseline

`harness.py` currently contains a simple deterministic baseline. It is deliberately modest and exists to prove the pipeline works. The autoresearch agent is expected to improve it by adding better prompting, parsing, model calls, retrieval, or other strategies.
