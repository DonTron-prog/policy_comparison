# OpenCode project rules

These rules are mandatory for every research turn.

- Edit only `solution.py`, except for writing the required hypothesis to `.demo/hypothesis.txt`.
- Never create scripts, candidate generators, prompt-search loops, self-evaluation loops, or any inner experiment loop.
- Never inspect development, holdout, or private labels. Use only labeled training examples and aggregate scores already present in `results.tsv`.
- In one turn: inspect allowed context, formulate one concrete hypothesis, write it as exactly one nonblank line to `.demo/hypothesis.txt`, rewrite `solution.py` once, and stop.
- Never run evaluation commands. This includes `experiment.sh`, `make experiment`, `runner.py`, holdout targets, and equivalent direct or indirect invocations. The outer shell evaluates after the turn.
- Never run `git add`, `git commit`, `git reset`, or `git checkout`.
- `classify` handles one row and may make at most one Responses request. Do not retry or decompose work across multiple model calls.
- Mistakes and regressions are acceptable. The outer shell owns the sole test/log operation and selects or restores the candidate.
