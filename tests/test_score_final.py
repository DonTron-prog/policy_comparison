import csv
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from schemas import (DatasetExample, GoldLabel, Prediction, canonical_records_hash,
                     load_jsonl, strip_gold)
from score_autoresearch import LEDGER_HEADER
from scripts.export_workspace import ROOT, export
from scripts.validate_dataset import digest, validate_public


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row.model_dump(), sort_keys=True) + "\n" for row in rows))


def create_private_fixture(private_root: Path):
    public = ROOT / "data/v2"
    rows = validate_public(public)
    hidden_gold = []
    for item in rows["hidden_inputs.jsonl"]:
        hidden_gold.append(DatasetExample.model_validate({
            **item.model_dump(),
            "gold": GoldLabel(
                impact_severity="NONE", action_required="NO ACTION", rationale="fixture rationale",
                regulation_evidence=["fixture regulation evidence"],
                policy_evidence=["fixture policy evidence"], absence_note="fixture absence",
            ).model_dump(),
        }))
    private = private_root / "data/v2"
    source = private / "source"
    source.mkdir(parents=True)
    combined = [
        ("train", row) for row in rows["train.jsonl"]
    ] + [("validation", row) for row in rows["validation.jsonl"]] + [
        ("hidden", row) for row in hidden_gold
    ]
    mapping = {}
    split_case_ids = {key: [] for key in ("train", "validation", "hidden")}
    by_domain = {key: [] for key in ("retention", "breach", "access", "ai")}
    for index, (split, row) in enumerate(combined):
        case_id = f"case-{index:03d}"
        mapping[case_id] = row.example_id
        split_case_ids[split].append(case_id)
        authored = row.model_dump(exclude={"example_id"})
        authored.update({"split": split, "case_id": case_id, "family_id": f"family-{index:03d}"})
        by_domain[row.domain].append(authored)
    for domain, authored in by_domain.items():
        (source / f"{domain}.json").write_text(json.dumps(authored))
    write_jsonl(private / "hidden_gold.jsonl", hidden_gold)
    manifest = {
        "public_manifest_sha256": digest(public / "manifest.json"),
        "hidden_gold_sha256": digest(private / "hidden_gold.jsonl"),
        "source_sha256": {domain: digest(source / f"{domain}.json") for domain in by_domain},
        "id_mapping": mapping,
        "split_case_ids": split_case_ids,
    }
    (private / "manifest.json").write_text(json.dumps(manifest))
    return hidden_gold


def write_complete_run(workspace: Path, gold, *, mode="llm"):
    inputs = [strip_gold(row) for row in gold]
    predictions = [Prediction(example_id=row.example_id, impact_severity=row.gold.impact_severity,
                              action_required=row.gold.action_required) for row in gold]
    prediction_path = workspace / "autoresearch/outputs/hidden.jsonl"
    write_jsonl(prediction_path, predictions)
    n = len(gold)
    manifest = {
        "schema_version": "policy-impact-schema/v2", "score_version": "policy-impact-score/v2",
        "prompt_version": "fixture", "run_id": "hidden-fixture", "started_at": "s", "completed_at": "e",
        "status": "completed", "mode": mode,
        "input_path": str(workspace / "data/v2/hidden_inputs.jsonl"), "output_path": str(prediction_path),
        "input_hash": canonical_records_hash(inputs), "output_hash": canonical_records_hash(predictions),
        "input_count": n, "output_count": n, "input_ids": [x.example_id for x in inputs],
        "output_ids": [x.example_id for x in predictions], "endpoint": "e", "deployment": "d",
        "api_version": "a", "preflight_success": True, "cache_enabled": True,
        "primary_calls": n, "repair_calls": 0, "primary_rows": n, "repair_rows": 0,
        "cache_rows": 0, "fallback_rows": 0, "debug_rows": 0, "llm_derived_rows": n,
        "llm_derived_fraction": 1.0, "reportable": True, "reportability_reason": "fixture",
        "rows": [{"example_id": x.example_id, "source": "primary", "cache_key": None, "error": None}
                 for x in inputs], "errors": [],
    }
    (workspace / "autoresearch/runs/hidden.manifest.json").write_text(json.dumps(manifest))


class FinalScoreTests(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.development = base / "development"
        self.final = base / "final"
        export("development", self.development)
        solution = self.development / "autoresearch/solution.py"
        solution.write_text(solution.read_text() + "\n# accepted fixture solution\n")
        export("final", self.final, solution_from=solution)
        self.solution = solution
        self.private_root = base / "private"
        self.gold = create_private_fixture(self.private_root)
        write_complete_run(self.final, self.gold)
        self.ledger = base / "accepted.tsv"
        validation = [strip_gold(x) for x in load_jsonl(ROOT / "data/v2/validation.jsonl", DatasetExample)]
        solution_hash = hashlib.sha256(solution.read_bytes()).hexdigest()
        with self.ledger.open("w", newline="") as handle:
            writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
            writer.writerow(LEDGER_HEADER)
            writer.writerow(["e", "accepted-validation", "policy-impact-score/v2", "validation",
                             canonical_records_hash(validation), solution_hash, "1.000000", "1.000000",
                             "0.900000", "valid", "1.000000", "operator accepted"])

    def command(self):
        return ["make", "score-final", f"PRIVATE_ROOT={self.private_root}", f"WORKSPACE={self.final}",
                f"SOLUTION_FROM={self.solution}", f"LEDGER={self.ledger}"]

    def test_trusted_final_scoring_prints_aggregate_only(self):
        result = subprocess.run(self.command(), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout[result.stdout.index("{"):])
        self.assertTrue(report["reportable"])
        self.assertEqual(report["coverage"], 1.0)
        for hidden in (self.gold[0].example_id, "impact_severity", "action_required",
                       "severity_confusion_matrix", "id_mapping", "errors"):
            self.assertNotIn(hidden, result.stdout + result.stderr)

    def test_debug_final_run_is_rejected_without_row_details(self):
        manifest_path = self.final / "autoresearch/runs/hidden.manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["mode"] = "no-llm"
        manifest_path.write_text(json.dumps(manifest))
        result = subprocess.run(self.command(), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("trusted verification or scoring check failed", result.stderr)
        self.assertNotIn(self.gold[0].example_id, result.stdout + result.stderr)

    def test_unaccepted_solution_is_rejected_before_metrics(self):
        with self.ledger.open() as handle:
            rows = list(csv.reader(handle, delimiter="\t"))
        rows[1][5] = "0" * 64
        with self.ledger.open("w", newline="") as handle:
            csv.writer(handle, delimiter="\t", lineterminator="\n").writerows(rows)
        result = subprocess.run(self.command(), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("normalized_score", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
