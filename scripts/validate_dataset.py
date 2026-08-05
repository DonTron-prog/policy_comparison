#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from schemas import DatasetExample, InputExample, canonical_json, load_jsonl, strip_gold

EXPECTED = {"train.jsonl": 32, "validation.jsonl": 16, "hidden_inputs.jsonl": 16}
DATASET_VERSION = "2"
TRANSFORMATION_VERSION = "v2-normalize-1"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique(rows, label):
    ids = [row.example_id for row in rows]
    if len(ids) != len(set(ids)): raise ValueError(f"duplicate IDs in {label}")
    return set(ids)


def validate_public(public: Path) -> dict[str, list]:
    if set(p.name for p in public.iterdir()) != {*EXPECTED, "manifest.json"}:
        raise ValueError("public data/v2 path set is not allowlisted")
    train = load_jsonl(public / "train.jsonl", DatasetExample)
    validation = load_jsonl(public / "validation.jsonl", DatasetExample)
    hidden = load_jsonl(public / "hidden_inputs.jsonl", InputExample)
    rows = {"train.jsonl": train, "validation.jsonl": validation, "hidden_inputs.jsonl": hidden}
    for name, expected in EXPECTED.items():
        if len(rows[name]) != expected: raise ValueError(f"{name} count is not {expected}")
    ids = [unique(value, name) for name, value in rows.items()]
    if any(ids[a] & ids[b] for a in range(3) for b in range(a + 1, 3)): raise ValueError("splits overlap")
    for label, labeled in (("train", train), ("validation", validation)):
        severity = Counter(row.gold.impact_severity for row in labeled)
        expected_each = 8 if label == "train" else 4
        if severity != Counter({x: expected_each for x in ("NONE", "LOW", "MEDIUM", "HIGH")}):
            raise ValueError(f"{label} labels are not balanced")
    manifest = json.loads((public / "manifest.json").read_text(encoding="utf-8"))
    if set(manifest) != {"dataset_version", "transformation_version", "files", "splits"}: raise ValueError("public manifest fields invalid")
    if manifest["dataset_version"] != DATASET_VERSION: raise ValueError("public dataset_version mismatch")
    if manifest["transformation_version"] != TRANSFORMATION_VERSION: raise ValueError("public transformation_version mismatch")
    for name, expected in EXPECTED.items():
        item = manifest["files"].get(name, {})
        if item != {"count": expected, "sha256": digest(public / name)}: raise ValueError(f"manifest mismatch for {name}")
    for key, name in (("train", "train.jsonl"), ("validation", "validation.jsonl"), ("hidden", "hidden_inputs.jsonl")):
        if manifest["splits"].get(key) != {"count": len(rows[name]), "example_ids": [x.example_id for x in rows[name]]}:
            raise ValueError(f"manifest split mismatch: {key}")
    forbidden = {"gold", "rationale", "regulation_evidence", "policy_evidence", "absence_note", "case_id", "family_id", "split"}
    for row in hidden:
        if forbidden & set(row.model_dump()): raise ValueError("hidden input contains forbidden fields")
    return rows


def validate_private(public: Path, private: Path, public_rows: dict[str, list]) -> None:
    repo = public.resolve().parents[1]
    resolved = private.resolve()
    if resolved == repo or repo in resolved.parents: raise ValueError("private root must be outside repository")
    if any((ancestor / ".git").exists() for ancestor in (resolved, *resolved.parents)):
        raise ValueError("private root and its ancestors must be outside Git repositories")
    expected = {"manifest.json", "hidden_gold.jsonl", "source"}
    if set(p.name for p in resolved.iterdir()) != expected: raise ValueError("private path set mismatch")
    source = resolved / "source"
    domains = {"retention", "breach", "access", "ai"}
    if set(p.name for p in source.iterdir()) != {f"{x}.json" for x in domains}: raise ValueError("private source path set mismatch")
    manifest = json.loads((resolved / "manifest.json").read_text(encoding="utf-8"))
    if manifest["public_manifest_sha256"] != digest(public / "manifest.json"): raise ValueError("private/public manifest hash mismatch")
    if manifest["hidden_gold_sha256"] != digest(resolved / "hidden_gold.jsonl"): raise ValueError("hidden gold hash mismatch")
    for domain in domains:
        if manifest["source_sha256"][domain] != digest(source / f"{domain}.json"): raise ValueError(f"source hash mismatch: {domain}")
    gold = load_jsonl(resolved / "hidden_gold.jsonl", DatasetExample)
    hidden = public_rows["hidden_inputs.jsonl"]
    if len(gold) != 16 or [strip_gold(x).model_dump() for x in gold] != [x.model_dump() for x in hidden]:
        raise ValueError("hidden input/gold pairing mismatch")
    mapping = manifest["id_mapping"]
    source_ids = []
    authored_by_split = {"train": [], "validation": [], "hidden": []}
    for domain in domains:
        authored = json.loads((source / f"{domain}.json").read_text(encoding="utf-8"))
        if len(authored) != 16: raise ValueError(f"authored source count mismatch: {domain}")
        source_ids.extend(item["case_id"] for item in authored)
        for original in authored:
            row = {k: copy.deepcopy(v) for k, v in original.items() if k not in {"split", "case_id", "family_id"}}
            row = {"example_id": mapping[original["case_id"]], **row}
            for key in ("regulation_evidence", "policy_evidence"):
                if isinstance(row["gold"][key], str): row["gold"][key] = [row["gold"][key]]
            row["gold"].setdefault("absence_note", None)
            authored_by_split[original["split"]].append(DatasetExample.model_validate(row))
    if set(mapping) != set(source_ids) or len(set(mapping.values())) != 64: raise ValueError("private ID mapping mismatch")
    all_public_ids = {x.example_id for values in public_rows.values() for x in values}
    if set(mapping.values()) != all_public_ids: raise ValueError("private mapping does not cover public rows")
    actual_by_split = {"train": public_rows["train.jsonl"], "validation": public_rows["validation.jsonl"], "hidden": gold}
    for split, expected_rows in authored_by_split.items():
        expected = {x.example_id: canonical_json(x) for x in expected_rows}
        actual = {x.example_id: canonical_json(x) for x in actual_by_split[split]}
        if expected != actual: raise ValueError(f"normalized authored content mismatch: {split}")
        if set(manifest["split_case_ids"][split]) != {x["case_id"] for domain in domains for x in json.loads((source / f"{domain}.json").read_text()) if x["split"] == split}:
            raise ValueError(f"private split provenance mismatch: {split}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate public v2 data and optional external private boundary")
    parser.add_argument("--public", required=True, type=Path); parser.add_argument("--private", type=Path)
    args = parser.parse_args()
    try:
        rows = validate_public(args.public)
        if args.private: validate_private(args.public, args.private, rows)
    except Exception as exc:
        print(f"dataset rejected: {exc}", file=sys.stderr); return 2
    print(f"valid v2 dataset: train=32 validation=16 hidden_inputs=16 private={'yes' if args.private else 'no'}")
    return 0

if __name__ == "__main__": raise SystemExit(main())
