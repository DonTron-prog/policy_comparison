from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from evaluate_outputs import evaluate
from schemas import DatasetExample, InputExample, Prediction, RunManifest, SCORE_VERSION, canonical_records_hash, load_jsonl, strip_gold

LEDGER_HEADER = ["timestamp", "run_id", "score_version", "input_label", "input_hash", "solution_hash",
                 "score", "normalized_score", "raw_score", "validity", "coverage", "notes"]


def solution_sha256(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("solution is missing or a symlink")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def composite_score(metrics: dict[str, Any]) -> tuple[float, float]:
    raw = (
        0.55 * metrics["severity_accuracy"]
        + 0.35 * metrics["action_accuracy"]
        - 0.05 * metrics["false_positive_rate"]
        - 0.05 * metrics["false_negative_rate"]
    )
    return raw, max(0.0, min(1.0, raw + 0.10))


def _load_inputs(path: Path) -> list[InputExample]:
    try:
        return load_jsonl(path, InputExample)
    except ValueError:
        return [strip_gold(row) for row in load_jsonl(path, DatasetExample)]


def validate_manifest(manifest_path: Path, input_path: Path, prediction_path: Path) -> RunManifest:
    manifest = RunManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    inputs = _load_inputs(input_path)
    predictions = load_jsonl(prediction_path, Prediction)
    input_ids = [row.example_id for row in inputs]
    output_ids = [row.example_id for row in predictions]
    problems = []
    if manifest.status != "completed": problems.append("run status is not completed")
    if manifest.mode != "llm": problems.append("debug/no-LLM runs are nonreportable")
    if not manifest.preflight_success: problems.append("preflight did not succeed")
    if input_ids != manifest.input_ids or output_ids != manifest.output_ids: problems.append("manifest ID order mismatch")
    if set(input_ids) != set(output_ids) or len(set(input_ids)) != len(input_ids): problems.append("manifest coverage mismatch")
    if manifest.input_count != len(inputs) or manifest.output_count != len(predictions): problems.append("manifest count mismatch")
    if manifest.input_hash != canonical_records_hash(inputs): problems.append("input hash mismatch")
    if manifest.output_hash != canonical_records_hash(predictions): problems.append("output hash mismatch")
    if [row.example_id for row in manifest.rows] != input_ids: problems.append("row provenance IDs mismatch")
    sources = Counter(row.source for row in manifest.rows)
    expected = {"primary": manifest.primary_rows, "repair": manifest.repair_rows, "cache": manifest.cache_rows,
                "fallback": manifest.fallback_rows, "debug": manifest.debug_rows}
    if any(sources[key] != value for key, value in expected.items()): problems.append("row provenance counters mismatch")
    derived = manifest.primary_rows + manifest.repair_rows + manifest.cache_rows
    required = math.ceil(0.95 * len(inputs))
    if manifest.llm_derived_rows != derived or abs(manifest.llm_derived_fraction - derived / len(inputs)) > 1e-12:
        problems.append("LLM-derived counters mismatch")
    if manifest.primary_calls != manifest.primary_rows + manifest.repair_rows + manifest.fallback_rows:
        problems.append("primary call counter mismatch")
    if manifest.repair_calls != manifest.repair_rows + manifest.fallback_rows:
        problems.append("repair call counter mismatch")
    should_report = derived >= required and manifest.debug_rows == 0
    if manifest.reportable != should_report or not should_report: problems.append(f"run is nonreportable ({derived}/{len(inputs)} LLM-derived; need {required})")
    if problems:
        raise ValueError("; ".join(problems))
    return manifest


def _append_ledger(
    path: Path, metrics: dict[str, Any], manifest: RunManifest, raw: float,
    normalized_score: float, input_label: str, solution_hash: str,
) -> None:
    if not input_label.strip() or any(c in input_label for c in "\t\r\n"):
        raise ValueError("input label must be a nonempty single TSV field")
    if len(solution_hash) != 64 or any(c not in "0123456789abcdef" for c in solution_hash):
        raise ValueError("solution hash must be a lowercase SHA-256")
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists()
    rows: list[list[str]] = []
    if exists:
        with path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle, delimiter="\t"))
        if not rows or rows[0] != LEDGER_HEADER:
            raise ValueError("ledger header is not v2")
        if any(len(row) > 1 and row[1] == manifest.run_id for row in rows[1:]):
            raise ValueError(f"duplicate ledger run_id: {manifest.run_id}")
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        if not exists:
            writer.writerow(LEDGER_HEADER)
        formatted = f"{normalized_score:.6f}"
        writer.writerow([manifest.completed_at, manifest.run_id, SCORE_VERSION, input_label,
                         manifest.input_hash, solution_hash, formatted, formatted, f"{raw:.6f}",
                         "valid", f"{metrics['coverage']:.6f}",
                         "operator-accepted reportable LLM run"])


def main() -> int:
    parser = argparse.ArgumentParser(description="Score a reportable v2 autoresearch run")
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--predictions", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--ledger", type=Path, help="append a valid score to a v2 experiment ledger")
    parser.add_argument("--input-label", help="non-secret split/input label stored with a ledger append")
    parser.add_argument("--solution", type=Path,
                        help="exact solution.py to hash (required with --ledger)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        manifest = validate_manifest(args.manifest, args.gold, args.predictions)
        metrics = evaluate(args.gold, args.predictions)
        raw, score = composite_score(metrics)
        result = {**metrics, "score_version": SCORE_VERSION, "raw_score": raw, "score": score,
                  "normalized_score": score, "valid": True}
        if args.ledger:
            if args.solution is None:
                raise ValueError("--solution is required with --ledger")
            _append_ledger(args.ledger, metrics, manifest, raw, score,
                           args.input_label or args.gold.stem, solution_sha256(args.solution))
    except Exception as exc:
        print(f"score rejected: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(f"normalized_score={score:.6f} raw_score={raw:.6f} coverage={metrics['coverage']:.6f} score_version={SCORE_VERSION}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
