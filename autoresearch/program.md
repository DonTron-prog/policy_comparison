# Program

You are running an eval-driven autoresearch loop for regulatory impact assessment.

Your goal is to improve the scalar score on `data/dataset/dev.jsonl` without reading or using hidden test labels.

## Editable Surface

You may edit:

- `autoresearch/harness.py`
- `autoresearch/prompt.md`
- `autoresearch/results.tsv`
- files under `autoresearch/outputs/`
- files under `autoresearch/runs/`

Do not edit:

- `schemas.py`
- `evaluate_outputs.py`
- `score_autoresearch.py`
- files under `data/dataset/`

## Model Runtime

This experiment runs in Azure ML. Assume the harness can call Azure AI Foundry from this environment.

The following Python packages are expected to be available in the Azure ML notebook/job environment:

- `azure-ai-projects`
- `azure-ai-agents`
- `azure-identity`

You must use the LLM to compare each regulation and policy. The primary prediction for every evaluated row must come from an Azure AI Foundry model call unless the user explicitly runs the harness with `--no-llm` for local debugging.

Deterministic rules, keyword matching, and local heuristics may be used only for:

- building prompts,
- validating model output,
- repairing malformed JSON,
- choosing a conservative fallback after an individual model response cannot be parsed,
- caching previous model responses for the exact same prompt/model/input.

They must not override a valid model prediction, and they must not be the normal scoring path.

When adding LLM calls to `autoresearch/harness.py`, use Azure AI Foundry through `azure.ai.projects.AIProjectClient`.

Use this Foundry project endpoint:

```text
https://aifnd-smartrtr-zk576cntxhzjs.services.ai.azure.com/api/projects/smartrtr
```

Use this deployment unless instructed otherwise:

```text
gpt-4o-1
```

The harness should read these values from environment variables when available:

- `PROJECT_ENDPOINT`
- `MODEL_DEPLOYMENT`

Default values may be:

- `PROJECT_ENDPOINT=https://aifnd-smartrtr-zk576cntxhzjs.services.ai.azure.com/api/projects/smartrtr`
- `MODEL_DEPLOYMENT=gpt-4o-1`

Use this client pattern:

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

Use `response.output_text` as the model text output when the Responses API returns successfully.

Do not use a raw `*.openai.azure.com` endpoint unless explicitly instructed. Do not hardcode secrets or credentials in repository files.

## Required LLM Behavior

The harness should attempt a real Azure Foundry LLM call by default.

Required implementation shape:

1. Build a prompt from `autoresearch/prompt.md`, the regulation fields, and the policy fields.
2. Call `openai_client.responses.create(...)` with `model=model_deployment`.
3. Require the model to return JSON.
4. Parse and validate `impact_severity` and `action_required`.
5. If parsing fails, retry with a short repair prompt that includes the invalid model output.
6. If both the primary call and repair call fail for one row, use a conservative fallback for that row and record that fallback in the run log.
7. Write one prediction row per input example.

Do not do any of the following in normal dev or test runs:

- Do not silently disable LLM calls when credentials, packages, endpoint, deployment, or API calls fail.
- Do not catch client construction errors and continue across the whole dataset with heuristic predictions.
- Do not let heuristic predictions replace valid LLM predictions.
- Do not use policy-title, policy-text, policy-id, or regulation keyword maps as the main classifier.
- Do not optimize deterministic marker lists against `dev.jsonl`.
- Do not report a run as valid unless at least 95 percent of evaluated rows used a successful LLM prediction.

If the Azure client cannot be constructed, or the first smoke-test LLM call fails, the harness should exit with a nonzero status and print the error. The only exception is when `--no-llm` is explicitly supplied.

Before processing the dataset, the harness should make a small smoke-test call such as:

```python
smoke = openai_client.responses.create(
    model=model_deployment,
    input="Return only this JSON: {\"ok\": true}",
)
```

If that call fails, stop the run rather than switching to heuristics.

Each run should record model usage metadata in `autoresearch/runs/` or stderr:

- model deployment,
- project endpoint,
- whether `--no-llm` was used,
- number of primary LLM calls,
- number of repair LLM calls,
- number of rows using parsed LLM output,
- number of rows using fallback output,
- cache hits, if caching is enabled.

The prediction JSONL may include extra diagnostic fields if useful, but it must still include:

```json
{"example_id":"ex_0001","impact_severity":"MEDIUM","action_required":"UPDATE"}
```

It is acceptable to add command-line options such as:

- `--limit` for quick smoke tests.
- `--model` to override `MODEL_DEPLOYMENT`.
- `--no-llm` only for local debugging when Azure credentials are unavailable. Do not use `--no-llm` for scoring experiments.
- `--cache` to avoid paying for repeat calls on unchanged examples.

Do not assume API access is unavailable merely because local sandboxed execution cannot reach Azure. In Azure ML, use the Foundry client pattern above.

## Loop

For each experiment:

1. Review the current harness, prompt, and recent results.
2. Propose one concrete change.
3. Implement the change.
4. Run predictions on `data/dataset/dev.jsonl`.
5. Score with `score_autoresearch.py`.
6. Keep the change only if the scalar score improves.
7. Revert changes that do not improve the scalar score.
8. Append every attempt to `autoresearch/results.tsv`.

## Scoring

Optimize this scalar:

```text
score = 0.55 * severity_accuracy
      + 0.35 * action_accuracy
      - 0.05 * false_positive_rate
      - 0.05 * false_negative_rate
```

Use detailed dev-set failures to diagnose mistakes. Do not use held-out test labels.

## Output Contract

The harness must write one JSON object per input row:

```json
{"example_id":"ex_0001","impact_severity":"MEDIUM","action_required":"UPDATE"}
```

Allowed `impact_severity` values:

- `NONE`
- `LOW`
- `MEDIUM`
- `HIGH`

Allowed `action_required` values:

- `NO ACTION`
- `REVIEW`
- `UPDATE`
