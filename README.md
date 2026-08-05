# Minimal Policy Comparison AutoResearch Demo

This synthetic demo lets OpenCode improve one Azure Responses classifier from labeled training examples and aggregate development accuracy. It is programming by experiment, not model training or legal advice.

OpenCode automatically loads project instructions from `AGENTS.md`; see the official [rules documentation](https://opencode.ai/docs/rules). The outer loop uses a fresh noninteractive [`opencode run`](https://opencode.ai/docs/cli) process for every trial.

## Setup

```bash
make install
make test                 # fully offline
az login                  # needed only for live evaluations
```

All Python commands use `.venv/bin/python`. Azure defaults target the configured project, `gpt-4o-1`, and API version `2025-03-01-preview`; override them with `AZURE_AI_PROJECT_ENDPOINT`, `AZURE_AI_MODEL_DEPLOYMENT`, and `AZURE_AI_API_VERSION`. Select the deployment before the baseline and keep it fixed through final holdout evaluation.

The public data contains 32 labeled training rows, 32 labeled development rows, and 32 label-free holdout rows. Severity is exact-match classified as `NONE` (not applicable), `LOW` (applicable and aligned), `MEDIUM` (material omission), or `HIGH` (direct conflict).

## Two-tab presentation

1. **Judge tab (operator only):** start from a clean checkout and run:

   ```bash
   make reset
   make test
   make holdout-baseline
   ```

   Do not evaluate holdout during research.

2. **Research tab:** run the externally orchestrated loop:

   ```bash
   ./autoresearch.sh 5
   ```

   No launch prompt is needed. If launching OpenCode manually for a single diagnostic turn, the complete optional prompt is `Follow AGENTS.md`.

3. Review `results.tsv` and `git diff -- solution.py`. In the Judge tab, run `make holdout-final` exactly once.

When the ledger has no experiment rows, `autoresearch.sh` requires `solution.py` and `results.tsv` to match `HEAD`, then evaluates the unchanged solution as a control. It launches one fresh OpenCode turn per requested trial. Each turn only reads allowed context, writes one hypothesis line to `.demo/hypothesis.txt`, rewrites `solution.py`, and exits. OpenCode must not run any evaluation command. After the turn, the shell verifies the candidate transaction and invokes `experiment.sh` exactly once itself. It retains the one valid ledger row and keeps `solution.py` only for a score strictly above every prior score.

The shell rejects staged changes and changes to `HEAD` or the index. Before each turn it snapshots the selected solution and byte-exact ledger; pre-acceptance failures restore both, while a valid measured regression retains its row and restores only the solution. Changes outside the permitted files are left in place for diagnosis rather than cleaned automatically. Set `OPENCODE_BIN` to override the OpenCode executable. An equivalent Make convenience target is `make autoresearch ITERATIONS=5`.

`experiment.sh` requires a nonblank hypothesis note and performs one development evaluation. Each row permits zero or one Responses request, so a normal model-backed trial makes 32 serial calls. The narrow client proxy exposes only `client.responses.create` and rejects a second call. This is an evaluator guardrail, not a security sandbox: candidate Python is trusted to follow `AGENTS.md`. `make experiment` remains available only for operator debugging, never for OpenCode.

`make reset` restores both staged and worktree versions of `solution.py` and `results.tsv` from Git, then deletes `.demo`. Use it only before the baseline or after final evaluation, never between those measurements.

## Holdout boundary and pairing check

Private labels default to `../policy_comparison_private/data/v2/hidden_gold.jsonl`. `judge.py` keeps row predictions in memory and persists only count, score, and solution hash. This is a teaching boundary, not a security sandbox; real confidential evaluation needs separate permissions or isolation.

CI and offline tests do not require private data. An operator who has it can validate exact public/private input pairing without inference:

```bash
.venv/bin/python -c 'from pathlib import Path; import judge,runner; public=runner.load_jsonl(Path("data/holdout.jsonl")); private,_=judge.load_hidden_gold(Path("../policy_comparison_private/data/v2/hidden_gold.jsonl")); assert public == private; print("32 holdout rows paired")'
```
