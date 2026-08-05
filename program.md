# AutoResearch process contract

The outer `autoresearch.sh` process owns repetition, evaluation, ledger writes, candidate selection, and restoration. A single OpenCode turn does only this:

1. Inspect labeled `data/train.jsonl`, the current `solution.py`, and aggregate history already in `results.tsv`. Do not inspect development, holdout, or private labels.
2. Formulate one concrete hypothesis and write it as exactly one nonblank line to `.demo/hypothesis.txt`.
3. Rewrite only `solution.py` once while preserving `classify(client, model, label_free_example) -> str`.
4. Stop without evaluating, logging, selecting, or reverting the candidate.

Do not run `experiment.sh`, `make experiment`, `runner.py`, holdout targets, or any equivalent evaluation command. Do not run `git add`, `git commit`, `git reset`, or `git checkout`. After the turn exits, the outer shell validates the transaction and invokes `experiment.sh` exactly once with the recorded hypothesis.

`solution.py` owns the domain classification logic for one row. It may return a heuristic string without a request or use at most one Responses request. It must not contain research/search loops, retries, self-evaluation, candidate generation, or multi-call decomposition.

Mistakes and regressions are valid trials: the outer shell retains every valid ledger row and keeps only a strict improvement. The evaluator, data, and selected model deployment remain fixed.
