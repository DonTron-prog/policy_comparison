# Presenter script

Before the audience arrives, open two terminal tabs at the repository root and label them **Research** and **Judge**. The public split sizes are train=32, dev=32, and holdout=32. Rehearse with the intended model; if the default remains too easy, select a smaller deployed model with `AZURE_AI_MODEL_DEPLOYMENT` before the baseline and keep it fixed in both tabs through the final measurement.

## 1. Beginning measurement — Judge tab

```bash
make reset
make install
make test
make holdout-baseline
```

Explain that the judge reads external private gold, prints only an aggregate baseline, and records no row predictions. The holdout is measured only now and once at the end—not after every experiment.

## 2. Research loop — Research tab

Paste this prompt into the coding agent:

> Read `program.md` and improve `solution.py` to maximize development accuracy. Run experiments, learn from the results, and keep the best solution. Modify only `solution.py`.

Show a training example, then let the agent experiment:

```bash
make show-example
make experiment
make experiment NOTE="description"
```

NOTE is optional and is recorded in `results.tsv`. Mistakes and regressions are useful measurements; the agent can keep or revert work based on aggregate development accuracy. Each development experiment evaluates 32 rows. The starter makes 32 serial Azure calls; retries or multiple calls add latency, token use, and cost.

Explain the exact four labels: `NONE` means the regulation does not apply; `LOW` means it applies and the policy is aligned; `MEDIUM` means a material requirement is missing; and `HIGH` means the policy directly conflicts. The agent may change only `solution.py`; `runner.py` strips labels, validates complete string predictions for all 32 rows, scores exact matches on dev, and appends `results.tsv`.

Review the measurements and candidate diff:

```bash
cat results.tsv
git diff -- solution.py
```

## 3. Final measurement — Judge tab

```bash
make holdout-final
```

Point out the baseline, final, and delta—not individual holdout answers. With the starter's single-call classifier this final evaluation also makes 32 Azure calls. This is a teaching boundary, not a sandbox: all processes share the presenter account, so real confidential evaluation needs OS/container isolation. Do not imply that synthetic benchmark accuracy is legal assurance.

To rehearse again, run `make reset`.
