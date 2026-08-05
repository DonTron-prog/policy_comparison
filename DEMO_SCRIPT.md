# Presenter script

Before the audience arrives, open two terminal tabs at the repository root and label them **Research** and **Judge**.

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

> Read `program.md`. Inspect `data/train.jsonl`. Do not inspect `data/dev.jsonl` or hard-code example IDs; receive dev feedback only through `make experiment`. Establish a baseline, then improve dev accuracy. Edit only `solution.py`. Never inspect `data/holdout.jsonl`, `.demo/holdout_state.json`, or private data, and never run a holdout target.

Show `make show-example`, then use `make experiment NOTE="baseline"` and short notes for later trials. Explain the four labels: `NONE` is out of scope, `LOW` is aligned, `MEDIUM` is a material omission, and `HIGH` is a direct conflict. The agent may change only the prompt/request logic in `solution.py`; `runner.py` strips labels, validates complete output, scores dev, and appends `results.tsv`.

After several experiments, review rather than blindly accept the latest change:

```bash
cat results.tsv
git diff -- solution.py
```

## 3. Final measurement — Judge tab

```bash
make holdout-final
```

Point out the baseline, final, and delta—not individual holdout answers. This is a teaching boundary, not a sandbox: all processes share the presenter account, so real confidential evaluation needs OS/container isolation. Do not imply that synthetic benchmark accuracy is legal assurance.

To rehearse again, run `make reset`. The original hardened workflow is preserved on local branch `hardened-v2`; do not switch to it during the live demo.
