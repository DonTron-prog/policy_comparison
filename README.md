# Minimal Policy Comparison AutoResearch Demo

This small, synthetic demo lets a coding agent improve one Azure Responses classifier by learning from labeled examples. It is programming by experiment, not model training and not legal advice.

## Setup

```bash
make install             # creates .venv and installs into it
make test                # offline; no private-data path required
az login                 # only needed for live experiments
```

All Make commands use `.venv/bin/python` by default. Azure defaults target the existing project, `gpt-4o-1`, and API version `2025-03-01-preview`. Override them with `AZURE_AI_PROJECT_ENDPOINT`, `AZURE_AI_MODEL_DEPLOYMENT`, and `AZURE_AI_API_VERSION`. If the default model still reaches the ceiling too quickly, select a smaller deployed model before the baseline and keep that deployment fixed through final holdout evaluation.

The compact public data has 32 training, 32 development, and 32 label-free holdout rows. The exact labels are:

- `NONE`: the regulation does not apply.
- `LOW`: the regulation applies and the policy is aligned.
- `MEDIUM`: the policy is missing a material requirement.
- `HIGH`: the policy directly conflicts with the regulation.

The harder examples test applicability boundaries, paraphrased and reordered duties, exceptions, stricter controls, and composite obligations. A stricter policy can still be aligned.

## Two-tab presentation

Pre-open two terminal tabs in this repository:

1. **Judge tab (operator only).** At the very beginning run `make holdout-baseline`. Do not run holdout again during research.
2. **Research tab (agent).** Give the agent the exact prompt below. The agent inspects training rows, edits only `solution.py`, and repeatedly runs `make experiment` against the labeled dev set.
3. In the Research tab, review `results.tsv` and `git diff -- solution.py`. Keep the best solution.
4. Back in the Judge tab, run `make holdout-final` exactly once. It prints only baseline/final aggregate accuracy and delta.

Exact agent prompt:

> Read `program.md`. Inspect `data/train.jsonl`. Do not inspect `data/dev.jsonl` or hard-code example IDs; receive dev feedback only through `make experiment`. First measure the unchanged starter as the control. Then run experiments with exactly one conceptual change each and a NOTE stating the hypothesis. Edit only `solution.py`. Never inspect `data/holdout.jsonl`, `.demo/holdout_state.json`, or private data, and never run a holdout target.

Use `make show-example` for a readable training row. Every experiment requires a nonblank hypothesis, for example:

```bash
make experiment NOTE="control: unchanged starter establishes baseline accuracy"
make experiment NOTE="hypothesis: explicit scope-first reasoning will reduce false applicability"
```

The first run is the unchanged control. After it, change exactly one decision rule per run. Do not replace the starter with a complete rubric or combine new label rules, few-shot examples, and request/API changes in one trial. Review the diff before each run and revert bundled changes. Each development experiment makes **32 Azure calls**. Calls are serial in this demo, so a run incurs the latency and token cost of 32 requests; budget rehearsal time and Azure spend accordingly.

`make reset` restores `solution.py` and `results.tsv` from Git and deletes all judge state in `.demo`. Run it only before `make holdout-baseline` or after `make holdout-final`; never run it between the baseline and final holdout evaluations.

## Teaching boundary and optional private pairing check

The holdout labels live at `../policy_comparison_private/data/v2/hidden_gold.jsonl` by default. `judge.py` keeps row predictions in memory and persists only count, score, and solution hash. This separation demonstrates beginning/final evaluation discipline, but it is **not a security sandbox**: a same-user agent could read local files or alter the fixed runner. Use isolation and separate permissions for a real evaluation.

CI and `make test` do not require the private repository. An operator who has it may explicitly validate exact public/private input pairing locally, without inference:

```bash
.venv/bin/python -c 'from pathlib import Path; import judge,runner; public=runner.load_jsonl(Path("data/holdout.jsonl")); private,_=judge.load_hidden_gold(Path("../policy_comparison_private/data/v2/hidden_gold.jsonl")); assert public == private; print("32 holdout rows paired")'
```

The earlier private v2 data is archived at `../policy_comparison_private/data/hardened-v2/v2` for local preservation.
