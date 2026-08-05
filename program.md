# AutoResearch agent contract

Your objective is to improve severity accuracy on the labeled development set.

The labels are:

- `NONE`: the regulation does not apply.
- `LOW`: the regulation applies and the policy is aligned.
- `MEDIUM`: the policy is missing a material requirement.
- `HIGH`: the policy directly conflicts with the regulation.

Rules for the research loop:

- Edit **only `solution.py`**. The runner, judge, data, tests, ledger, and this contract are fixed.
- Inspect `data/train.jsonl` to learn the task and labels.
- Do not inspect `data/dev.jsonl` or hard-code example IDs. Receive dev feedback only through `make experiment`, and keep changes that improve its reported accuracy.
- Never inspect or access `data/holdout.jsonl`, `.demo/holdout_state.json`, private data, or `PRIVATE_ROOT`.
- Do not run holdout targets. The operator uses them only at the beginning and end.
- Do not claim production compliance or legal judgment; this is a synthetic teaching demo.
