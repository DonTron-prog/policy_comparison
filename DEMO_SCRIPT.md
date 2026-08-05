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

Paste this exact prompt into the coding agent:

> Read `program.md`. Inspect `data/train.jsonl`. Do not inspect `data/dev.jsonl` or hard-code example IDs; receive dev feedback only through `make experiment`. First measure the unchanged starter as the control. Then run experiments with exactly one conceptual change each and a NOTE stating the hypothesis. Edit only `solution.py`. Never inspect `data/holdout.jsonl`, `.demo/holdout_state.json`, or private data, and never run a holdout target.

Show `make show-example`, then measure the unchanged control:

```bash
make experiment NOTE="control: unchanged starter establishes baseline accuracy"
```

For every later trial, change exactly one concept and make NOTE state the expected effect, for example:

```bash
make experiment NOTE="hypothesis: scope-first reasoning reduces false applicability"
```

Do not replace the starter with a complete rubric in one trial or combine multiple label rules, few-shot examples, and request/API changes. Review the diff before each run and ask the agent to revert bundled changes. Each run makes 32 serial Azure calls, so allow for the latency and token cost of 32 requests during the demo.

Explain the exact four labels: `NONE` means the regulation does not apply; `LOW` means it applies and the policy is aligned; `MEDIUM` means a material requirement is missing; and `HIGH` means the policy directly conflicts. The harder dataset includes applicability boundaries, paraphrases, exceptions, stricter controls, and composite obligations. A stricter control is aligned. The agent may change only prompt/request logic in `solution.py`; `runner.py` strips labels, validates all 32 outputs, scores dev, and appends `results.tsv`.

After several experiments, review rather than blindly accept the latest change:

```bash
cat results.tsv
git diff -- solution.py
```

## 3. Final measurement — Judge tab

```bash
make holdout-final
```

Point out the baseline, final, and delta—not individual holdout answers. This final evaluation also makes 32 Azure calls. This is a teaching boundary, not a sandbox: all processes share the presenter account, so real confidential evaluation needs OS/container isolation. Do not imply that synthetic benchmark accuracy is legal assurance.

To rehearse again, run `make reset`.
