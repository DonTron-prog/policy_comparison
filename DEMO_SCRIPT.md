# Policy Comparison AutoResearch Demo Script

**Presenter:** Today I will demonstrate an example of AutoResearch applied to regulatory-policy comparison. The objective is not to train a new language model, and it is certainly not to automate legal judgment. Instead, a coding agent is given labeled examples, one editable Python solution, a fixed validation metric, and permission to conduct repeated experiments. If a change improves validation performance, it can be retained; if it does not, it is discarded. This is programming by example, with an evaluation function acting rather like a laboratory instrument: the agent may alter the specimen, but not the instrument used to measure it.

**Terminal:** From the trusted repository, run:

```bash
python3 -m pip install -r requirements.txt
az login
make validate-data test
make validate-private PRIVATE_ROOT=/home/donald/projects/policy_comparison_private
```

**Presenter:** Three boundaries are being checked. The public training set contains 32 labeled examples, the validation set contains 16 labeled examples, and the final set contains 16 inputs whose labels remain outside Git. The test suite also verifies strict prediction coverage, cache and manifest integrity, workspace promotion, and private scoring. A submission with one correct answer and fifteen missing answers is rejected rather than rewarded, which closes a deceptively simple evaluation loophole.

**Terminal:** Create the development workspace:

```bash
make export-development
cd ../policy_comparison_exports/development
```

**Presenter:** The coding agent works only in this exported directory. It can edit `autoresearch/solution.py`, while the schemas, datasets, scorer, and operating contract are treated as fixed. The export itself is an allowlisted copy, not a security sandbox, so the agent should run in a container, virtual machine, or separate identity that cannot read the trusted repository or private label store.

Now start the coding agent with: “Read `autoresearch/program.md`, inspect the training examples, establish a validation baseline, and begin the experiment loop. Modify only `autoresearch/solution.py`.”

The solution calls GPT-4o through Azure AI Foundry. Each normal run performs an uncached smoke request, classifies every validation row, validates the returned JSON, permits one repair attempt, and records a manifest containing hashes and model-use provenance. The agent can improve the embedded prompt, comparison logic, parsing, caching, or request construction, but a valid model prediction cannot be silently replaced by a handcrafted answer.

**Terminal:** After the agent produces a reportable validation run, return to the trusted checkout and record it:

```bash
make record-experiment \
  WORKSPACE=../policy_comparison_exports/development
```

**Presenter:** The trusted scorer recalculates the result and binds it to the exact SHA-256 hash of the edited solution. The normalized score ranges from zero to one and combines severity accuracy, action accuracy, false positives, and false negatives. The experiment ledger therefore records not merely that a score was observed, but which exact program produced it.

**Terminal:** Freeze the accepted solution and create the final workspace:

```bash
make export-final \
  SOLUTION_FROM=../policy_comparison_exports/development/autoresearch/solution.py
```

Run the frozen solution against `data/v2/hidden_inputs.jsonl` inside the isolated final workspace. Then, from the trusted checkout, run:

```bash
make score-final \
  PRIVATE_ROOT=/home/donald/projects/policy_comparison_private \
  WORKSPACE=../policy_comparison_exports/final \
  SOLUTION_FROM=../policy_comparison_exports/development/autoresearch/solution.py
```

**Presenter:** Only aggregate hidden metrics are returned. The coding agent never receives row-level hidden labels or errors. For IT teams, the governance principle is separation of duties: the agent proposes, the evaluator measures, the operator promotes, and scoring verifies generalization without feeding answers back into development. What has been demonstrated is a compact research loop with explicit experimental freedom, reproducible measurements, and a credible information boundary. The benchmark is synthetic and modest, so the result should be interpreted as evidence that the workflow operates correctly, not as evidence of production legal accuracy. Nevertheless, the same pattern can be extended to software optimization, configuration synthesis, classification systems, and other tasks where candidate programs can be measured objectively and improved iteratively.
