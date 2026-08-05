#!/usr/bin/env python3
"""Trusted operator-only verification and aggregate hidden scoring workflow."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluate_outputs import evaluate  # noqa: E402
from schemas import DatasetExample, SCORE_VERSION, canonical_records_hash, load_jsonl, strip_gold  # noqa: E402
from score_autoresearch import LEDGER_HEADER, composite_score, validate_manifest  # noqa: E402
from scripts.export_workspace import _promoted_solution, sha_bytes, verify_fixed_workspace  # noqa: E402
from scripts.validate_dataset import validate_private, validate_public  # noqa: E402


def require_accepted_validation(ledger: Path, solution_hash: str) -> None:
    if ledger.is_symlink() or not ledger.is_file():
        raise ValueError("accepted validation ledger is missing or a symlink")
    with ledger.open(encoding="utf-8", newline="") as handle:
        physical_rows = list(csv.reader(handle, delimiter="\t"))
    if not physical_rows or physical_rows[0] != LEDGER_HEADER:
        raise ValueError("ledger header is not v2")
    if any(len(row) != len(LEDGER_HEADER) for row in physical_rows[1:]):
        raise ValueError("ledger row schema is invalid")
    rows = [dict(zip(LEDGER_HEADER, row)) for row in physical_rows[1:]]
    validation = [strip_gold(row) for row in load_jsonl(ROOT / "data/v2/validation.jsonl", DatasetExample)]
    validation_hash = canonical_records_hash(validation)
    accepted = any(
        row.get("solution_hash") == solution_hash
        and row.get("input_label") == "validation"
        and row.get("input_hash") == validation_hash
        and row.get("score_version") == SCORE_VERSION
        and row.get("validity") == "valid"
        for row in rows
    )
    if not accepted:
        raise ValueError("reviewed solution has no accepted validation experiment")


def score_final(private_root: Path, workspace: Path, solution_from: Path, ledger: Path) -> dict:
    workspace = workspace.resolve()
    # The held path must still be in a valid development export; do not trust the final copy alone.
    solution_hash = sha_bytes(_promoted_solution(solution_from))
    verify_fixed_workspace(workspace, "final", expected_solution_sha256=solution_hash)
    require_accepted_validation(ledger, solution_hash)

    public = ROOT / "data/v2"
    public_rows = validate_public(public)
    private = private_root.resolve() / "data/v2"
    validate_private(public, private, public_rows)

    predictions = workspace / "autoresearch/outputs/hidden.jsonl"
    manifest_path = workspace / "autoresearch/runs/hidden.manifest.json"
    for path in (predictions, manifest_path):
        if path.is_symlink() or not path.is_file():
            raise ValueError("final run artifact is missing or a symlink")
    gold = private / "hidden_gold.jsonl"
    manifest = validate_manifest(manifest_path, gold, predictions)
    metrics = evaluate(gold, predictions)
    raw, normalized = composite_score(metrics)
    return {
        "reportable": manifest.reportable,
        "coverage": metrics["coverage"],
        "severity_accuracy": metrics["severity_accuracy"],
        "action_accuracy": metrics["action_accuracy"],
        "false_positive_rate": metrics["false_positive_rate"],
        "false_negative_rate": metrics["false_negative_rate"],
        "raw_score": raw,
        "normalized_score": normalized,
        "score": normalized,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify and score a final workspace without row-level hidden output")
    parser.add_argument("--private-root", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--solution-from", required=True, type=Path)
    parser.add_argument("--ledger", type=Path, default=ROOT / "autoresearch/results.tsv")
    args = parser.parse_args()
    try:
        result = score_final(args.private_root, args.workspace, args.solution_from, args.ledger)
    except Exception:
        # Validation exceptions can include hidden row IDs or model errors. Never echo them here.
        print("final score rejected: trusted verification or scoring check failed", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
