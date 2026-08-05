# AutoResearch program contract

## Objective
Maximize normalized `policy-impact-score/v2` on strict, complete predictions. Perfect is `1.0`.

## Boundary
In development, edit only `autoresearch/solution.py`; fixed-file mode bits are advisory. Do not seek
private source, provenance, mappings, or holdout labels. Development contains no hidden inputs. Run
only in the operator-provided isolated identity/container/VM where the trusted checkout and private
store are neither mounted nor readable.

## Allowed loop
Edit `solution.py`, run training/validation predictions, and inspect aggregate metrics. Write outputs,
manifests, and cache only in their artifact directories. The trusted operator decides which runs to
record in the fixed ledger together with the exact `solution.py` SHA-256. After review, the operator
verifies fixed hashes, promotes only that recorded solution, and freezes it before unlabeled hidden
inputs enter the final workspace. Trusted final verification compares the frozen bytes and manifest
record to the operator-held development solution; it never trusts the final manifest alone.

## Output and reportability
Emit exactly the canonical three fields and every requested ID once. Normal mode always requires a
successful uncached Responses smoke call returning exactly `{"ok": true}`; that smoke call is not a
logical row call counter. One repair is attempted after each failed/invalid primary. Primary, repair,
and strictly validated cache rows count as LLM-derived; fallback/debug rows do not. At least 95% must
be LLM-derived (31/32 training, all 16 validation/hidden). Manifests are audit evidence, not proof of
model use. Do not represent offline checks as live Azure validation.
