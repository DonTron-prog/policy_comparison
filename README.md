# Minimal Policy Comparison AutoResearch Demo

This small, synthetic demo lets a coding agent improve one Azure Responses classifier by learning from labeled examples. It is programming by experiment, not model training and not legal advice.

## Setup

```bash
make install             # creates .venv and installs into it
make test
az login                 # only needed for live experiments
```

All Make commands use `.venv/bin/python` by default. Azure defaults target the existing project, `gpt-4o-1`, and API version `2025-03-01-preview`. Override them with `AZURE_AI_PROJECT_ENDPOINT`, `AZURE_AI_MODEL_DEPLOYMENT`, and `AZURE_AI_API_VERSION`.

## Two-tab presentation

Pre-open two terminal tabs in this repository:

1. **Judge tab (operator only).** At the very beginning run `make holdout-baseline`. Do not run holdout again during research.
2. **Research tab (agent).** Give the agent the exact prompt below. The agent inspects training rows, edits only `solution.py`, and repeatedly runs `make experiment` against the labeled dev set.
3. In the Research tab, review `results.tsv` and `git diff -- solution.py`. Keep the best solution.
4. Back in the Judge tab, run `make holdout-final` exactly once. It prints only baseline/final aggregate accuracy and delta.

Exact agent prompt:

> Read `program.md`. Inspect `data/train.jsonl`. Do not inspect `data/dev.jsonl` or hard-code example IDs; receive dev feedback only through `make experiment`. Establish a baseline, then improve dev accuracy. Edit only `solution.py`. Never inspect `data/holdout.jsonl`, `.demo/holdout_state.json`, or private data, and never run a holdout target.

Use `make show-example` for a readable training row and `make experiment NOTE="short description"` to annotate the sequential ledger. Use `make reset` to restore `solution.py` and `results.tsv` from Git and then remove demo state.

## Teaching boundary

The holdout labels live at `../policy_comparison_private/data/v2/hidden_gold.jsonl` by default. `judge.py` keeps row predictions in memory and persists only count, score, and solution hash. This separation demonstrates beginning/final evaluation discipline, but it is **not a security sandbox**: a same-user agent could read local files or alter the fixed runner. Use isolation and separate permissions for a real evaluation.

The larger hardened implementation remains preserved on the local `hardened-v2` branch. Inspect it with Git tooling; do not switch branches during this demo rewrite.
