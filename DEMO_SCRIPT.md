# Presenter script

Open **Research** and **Judge** terminal tabs at the repository root. Choose the Azure deployment before beginning and keep it fixed. The public split sizes are train=32, dev=32, and holdout=32.

## 1. Beginning measurement — Judge tab

```bash
make reset
make install
make test
make holdout-baseline
```

Explain that the operator-only judge pairs external private gold with public label-free rows, prints only an aggregate baseline, and saves no row predictions. Holdout is measured only now and once at the end.

## 2. Externally orchestrated research — Research tab

```bash
./autoresearch.sh 5
```

There is no agent launch prompt to paste. OpenCode automatically reads `AGENTS.md`; the shell starts a fresh noninteractive OpenCode turn for every trial. If `results.tsv` is empty, it first records one unchanged control baseline itself.

Every fresh turn reads the labeled training set, current solution, and aggregate ledger, writes exactly one hypothesis line to `.demo/hypothesis.txt`, rewrites `solution.py` once, and stops without evaluation. The shell then validates the transaction and invokes `experiment.sh` exactly once itself. A strict improvement is kept; a tie or regression restores the previous solution while preserving the valid measurement row.

Show the ledger and selected diff after the loop:

```bash
cat results.tsv
git diff -- solution.py
```

Each development evaluation covers 32 rows serially. A narrow evaluator proxy permits only `client.responses.create` and rejects a second Responses request per row, so there are at most 32 model requests per trial. This guardrail is not a security sandbox; candidate Python is trusted to follow `AGENTS.md`. Mistakes are expected and safely recorded because evaluation and selection belong to the outer shell.

The exact labels are `NONE` (not applicable), `LOW` (applicable and aligned), `MEDIUM` (material requirement missing), and `HIGH` (direct conflict). `runner.py` strips labels before classification and exposes only aggregate development accuracy to the research process.

## 3. Final measurement — Judge tab

```bash
make holdout-final
```

Point out baseline, final, and delta—not individual holdout answers. This is a synthetic teaching demo, not legal assurance or a security sandbox. To rehearse again after the final measurement, run `make reset`.
