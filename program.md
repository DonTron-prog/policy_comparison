# AutoResearch agent contract

Maximize exact-match accuracy on the labeled development set.

- Inspect `data/train.jsonl` to learn from the labeled training examples.
- Edit **only `solution.py`**. Keep the interface `classify(client, model, label_free_example)` and return a string.
- Run `make experiment` for aggregate development feedback. You may optionally record a description with `make experiment NOTE="description"`.
- Do not inspect `data/dev.jsonl`, `data/holdout.jsonl`, `.demo/holdout_state.json`, private data, or `PRIVATE_ROOT`. Do not hard-code example IDs or run holdout targets.
- You may freely explore prompts, examples, decomposition, heuristics, parsing, retries, and multiple model calls in `solution.py`.
- Mistakes and regressions are useful evidence. Keep or revert changes based on measured results.
- Each development experiment evaluates 32 rows serially, so solution choices such as retries or multiple calls add to its latency and token cost.
- Keep the selected model deployment fixed throughout development and holdout evaluation.
