import csv
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from schemas import DatasetExample, Prediction, canonical_records_hash, load_jsonl, strip_gold
from scripts.export_workspace import ROOT, export
from scripts.record_experiment import _sync_checkout_ledger_to_workspace


class RecordExperimentTests(unittest.TestCase):
    def test_trusted_standard_validation_record_is_idempotent(self):
        workspace = Path(tempfile.mkdtemp())/"development"; export("development", workspace)
        gold = load_jsonl(ROOT/"data/v2/validation.jsonl", DatasetExample); inputs = [strip_gold(x) for x in gold]
        predictions = [Prediction(example_id=x.example_id, impact_severity=x.gold.impact_severity,
                                  action_required=x.gold.action_required) for x in gold]
        prediction_path = workspace/"autoresearch/outputs/validation.jsonl"
        prediction_path.write_text("".join(json.dumps(x.model_dump(), sort_keys=True) + "\n" for x in predictions))
        n = len(gold)
        data = {
            "schema_version":"policy-impact-schema/v2", "score_version":"policy-impact-score/v2",
            "prompt_version":"test", "run_id":"accepted-run", "started_at":"s", "completed_at":"e",
            "status":"completed", "mode":"llm", "input_path":str(workspace/"data/v2/validation.jsonl"),
            "output_path":str(prediction_path), "input_hash":canonical_records_hash(inputs),
            "output_hash":canonical_records_hash(predictions), "input_count":n, "output_count":n,
            "input_ids":[x.example_id for x in inputs], "output_ids":[x.example_id for x in predictions],
            "endpoint":"e", "deployment":"d", "api_version":"a", "preflight_success":True,
            "cache_enabled":True, "primary_calls":n, "repair_calls":0, "primary_rows":n,
            "repair_rows":0, "cache_rows":0, "fallback_rows":0, "debug_rows":0,
            "llm_derived_rows":n, "llm_derived_fraction":1.0, "reportable":True,
            "reportability_reason":"fixture", "rows":[{"example_id":x.example_id, "source":"primary",
            "cache_key":None, "error":None} for x in inputs], "errors":[],
        }
        manifest_path = workspace/"autoresearch/runs/validation.manifest.json"
        manifest_path.write_text(json.dumps(data))
        ledger = Path(tempfile.mkdtemp())/"results.tsv"
        command = ["make", "record-experiment", f"WORKSPACE={workspace}", f"LEDGER={ledger}"]
        first = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        result = json.loads(first.stdout[first.stdout.index("{"):])
        self.assertEqual((result["run_id"], result["score"]), ("accepted-run", 1.0))
        expected_hash = hashlib.sha256((workspace/"autoresearch/solution.py").read_bytes()).hexdigest()
        self.assertEqual(result["solution_hash"], expected_hash)
        with ledger.open() as handle:
            row = next(csv.DictReader(handle, delimiter="\t"))
        self.assertEqual(row["solution_hash"], expected_hash)
        before = ledger.read_bytes()
        second = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(second.returncode, 2); self.assertIn("duplicate ledger run_id", second.stderr)
        self.assertEqual(ledger.read_bytes(), before)

    def test_default_trusted_ledger_sync_keeps_fixed_copy_verifiable(self):
        trusted = Path(tempfile.mkdtemp())
        ledger = trusted / "autoresearch/results.tsv"
        ledger.parent.mkdir(parents=True)
        ledger.write_text("new trusted ledger\n")
        workspace = Path(tempfile.mkdtemp())
        target = workspace / "autoresearch/results.tsv"
        target.parent.mkdir(parents=True)
        target.write_text("old export ledger\n")
        (workspace / "workspace-manifest.json").write_text(json.dumps({
            "files": [{"path": "autoresearch/results.tsv", "sha256": "old", "writable": False}]
        }))
        with patch("scripts.record_experiment.ROOT", trusted):
            _sync_checkout_ledger_to_workspace(workspace, ledger)
        self.assertEqual(target.read_bytes(), ledger.read_bytes())
        manifest = json.loads((workspace / "workspace-manifest.json").read_text())
        self.assertEqual(manifest["files"][0]["sha256"], hashlib.sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__": unittest.main()
