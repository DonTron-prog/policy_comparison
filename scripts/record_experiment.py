#!/usr/bin/env python3
"""Trusted operator workflow for recording a development validation experiment."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluate_outputs import evaluate  # noqa: E402
from score_autoresearch import _append_ledger, composite_score, solution_sha256, validate_manifest  # noqa: E402
from scripts.export_workspace import sha, verify_fixed_workspace  # noqa: E402
from schemas import SCORE_VERSION  # noqa: E402


def _sync_checkout_ledger_to_workspace(workspace: Path, ledger: Path) -> None:
    """Keep the trusted fixed ledger copy current after a default-ledger acceptance."""
    trusted_ledger = ROOT / "autoresearch/results.tsv"
    if ledger.resolve() != trusted_ledger.resolve():
        return
    target = workspace / "autoresearch/results.tsv"
    target.chmod(0o644)
    target.write_bytes(trusted_ledger.read_bytes())
    target.chmod(0o444)

    manifest_path = workspace / "workspace-manifest.json"
    manifest_path.chmod(0o644)
    workspace_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    record = next(item for item in workspace_manifest["files"] if item["path"] == "autoresearch/results.tsv")
    record["sha256"] = sha(target)
    manifest_path.write_text(json.dumps(workspace_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest_path.chmod(0o444)


def record(workspace: Path, ledger: Path) -> dict:
    workspace = workspace.resolve()
    verify_fixed_workspace(workspace, "development")
    predictions = workspace / "autoresearch/outputs/validation.jsonl"
    manifest_path = workspace / "autoresearch/runs/validation.manifest.json"
    for label, path in (("predictions", predictions), ("manifest", manifest_path)):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"standard validation {label} is missing or a symlink")
    gold = ROOT / "data/v2/validation.jsonl"
    manifest = validate_manifest(manifest_path, gold, predictions)
    metrics = evaluate(gold, predictions)
    raw, normalized = composite_score(metrics)
    solution_hash = solution_sha256(workspace / "autoresearch/solution.py")
    _append_ledger(ledger, metrics, manifest, raw, normalized, "validation", solution_hash)
    _sync_checkout_ledger_to_workspace(workspace, ledger)
    return {
        **metrics, "run_id": manifest.run_id, "input_hash": manifest.input_hash,
        "solution_hash": solution_hash,
        "score_version": SCORE_VERSION, "score": normalized,
        "normalized_score": normalized, "raw_score": raw, "valid": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify, score, and record an accepted external validation run")
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--ledger", type=Path, default=ROOT / "autoresearch/results.tsv")
    args = parser.parse_args()
    try:
        result = record(args.workspace, args.ledger)
    except Exception as exc:
        print(f"experiment rejected: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
