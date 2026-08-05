# AutoResearch workspace guide

In a development export, `autoresearch/solution.py` is the only writable source. The external agent
writes runtime artifacts under `autoresearch/outputs`, `autoresearch/runs`, and `autoresearch/cache`.
It does not append the fixed experiment ledger: a trusted operator reviews and records accepted runs.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 autoresearch/solution.py \
  --input data/v2/validation.jsonl \
  --output autoresearch/outputs/validation.jsonl \
  --manifest autoresearch/runs/validation.manifest.json
PYTHONDONTWRITEBYTECODE=1 python3 score_autoresearch.py --gold data/v2/validation.jsonl \
  --predictions autoresearch/outputs/validation.jsonl \
  --manifest autoresearch/runs/validation.manifest.json --json
```

Every normal run constructs the Azure clients and makes one real, uncached Responses smoke request,
even when all logical rows are cached. It must return exactly `{"ok": true}`. Smoke traffic is
excluded from `primary_calls` and `repair_calls`, which count only logical rows. Each uncached row
gets one primary request and, after failure/invalid JSON, exactly one repair containing a bounded
copy of the malformed response when available. Valid primary answers are never replaced. Strict
cache entries require the exact key, prediction, and original `primary`/`repair` provenance.

`--no-llm` is a complete offline diagnostic but is explicitly nonreportable. A fallback also does not
count as LLM-derived. Files publish atomically only after successful smoke preflight; scoring checks
their canonical hashes and manifest consistency.

Mode bits are advisory. This copier is not a sandbox. The workspace must run in a container, VM, or
distinct unprivileged identity with only the export mounted; the trusted checkout and private store
must not be mounted or readable. The trusted operator holds fixed hashes, stops the agent process, verifies fixed files before
scoring/promotion, and records selected experiments with the exact development `solution.py` SHA-256.
Only a recorded and reviewed solution is promoted. Final verification is performed from the trusted
checkout against the held development solution bytes; the copied final manifest is never sufficient
on its own. Private final scoring is an operator-only `make score-final` workflow documented in the
trusted root README and is not run inside this export. Editable manifests are audit evidence rather
than proof of model use.
