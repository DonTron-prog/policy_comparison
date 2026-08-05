# Minimal Policy Comparison AutoResearch Demo

This small, synthetic demo lets a coding agent improve one Azure Responses classifier by learning from labeled examples. It is programming by experiment, not model training and not legal advice.

## Setup

```bash
make install             # creates .venv and installs into it
make test                # offline; no private-data path required
az login                 # only needed for live experiments
```

All Make commands use `.venv/bin/python` by default. Azure defaults target the existing project, `gpt-4o-1`, and API version `2025-03-01-preview`. Override them with `AZURE_AI_PROJECT_ENDPOINT`, `AZURE_AI_MODEL_DEPLOYMENT`, and `AZURE_AI_API_VERSION`. If the default model is too easy, select a smaller deployed model before the baseline and keep that deployment fixed through final holdout evaluation.

The compact public data has 32 training, 32 development, and 32 label-free holdout rows. The exact labels are:

- `NONE`: the regulation does not apply.
- `LOW`: the regulation applies and the policy is aligned.
- `MEDIUM`: the policy is missing a material requirement.
- `HIGH`: the policy directly conflicts with the regulation.

## Two-tab presentation

Pre-open two terminal tabs in this repository:

1. **Judge tab (operator only).** At the beginning run `make holdout-baseline`. Do not run holdout again during research.
2. **Research tab (agent).** Give the agent the prompt below. The agent edits only `solution.py` and receives aggregate development accuracy from experiments.
3. In the Research tab, review `results.tsv` and `git diff -- solution.py`. Keep the best measured solution.
4. Back in the Judge tab, run `make holdout-final` exactly once. It prints only baseline/final aggregate accuracy and delta.

Agent launch prompt:

> Read `program.md` and improve `solution.py` to maximize development accuracy. Run experiments, learn from the results, and keep the best solution. Modify only `solution.py`.

Use `make show-example` for a readable training row. Notes are optional:

```bash
make experiment
make experiment NOTE="description"
```

Each development experiment evaluates 32 rows. With the starter's single-call classifier that means **32 serial Azure calls**; retries or multiple calls in `solution.py` increase latency, token use, and cost.

`make reset` restores `solution.py` and `results.tsv` from Git and deletes all judge state in `.demo`. Run it only before `make holdout-baseline` or after `make holdout-final`; never run it between the baseline and final holdout evaluations.

## Teaching boundary and optional private pairing check

The holdout labels live at `../policy_comparison_private/data/v2/hidden_gold.jsonl` by default. `judge.py` keeps row predictions in memory and persists only count, score, and solution hash. This separation demonstrates beginning/final evaluation discipline, but it is **not a security sandbox**: a same-user agent could read local files or alter the fixed runner. Use isolation and separate permissions for a real evaluation.

CI and `make test` do not require the private repository. An operator who has it may explicitly validate exact public/private input pairing locally, without inference:

```bash
.venv/bin/python -c 'from pathlib import Path; import judge,runner; public=runner.load_jsonl(Path("data/holdout.jsonl")); private,_=judge.load_hidden_gold(Path("../policy_comparison_private/data/v2/hidden_gold.jsonl")); assert public == private; print("32 holdout rows paired")'
```

The earlier private v2 data is archived at `../policy_comparison_private/data/hardened-v2/v2` for local preservation.
