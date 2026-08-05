import csv
import json
import math
import subprocess
import tempfile
import unittest
from pathlib import Path

from schemas import DatasetExample, Prediction, canonical_records_hash, load_jsonl, strip_gold
from score_autoresearch import _append_ledger, composite_score, validate_manifest
from evaluate_outputs import evaluate

ROOT = Path(__file__).resolve().parents[1]


def fixture(split="validation", fallback=0, run_id="r"):
    gold_path = ROOT / f"data/v2/{split}.jsonl"
    gold = load_jsonl(gold_path, DatasetExample); inputs = [strip_gold(x) for x in gold]
    predictions = [Prediction(example_id=x.example_id, impact_severity=x.gold.impact_severity,
                              action_required=x.gold.action_required) for x in gold]
    directory = Path(tempfile.mkdtemp()); pred_path = directory / "p.jsonl"; manifest_path = directory / "m.json"
    pred_path.write_text("".join(json.dumps(x.model_dump(), sort_keys=True) + "\n" for x in predictions))
    n = len(gold); primary = n - fallback
    rows = [{"example_id": x.example_id, "source": "fallback" if i < fallback else "primary",
             "cache_key": None, "error": "failed" if i < fallback else None} for i, x in enumerate(inputs)]
    data = {"schema_version":"policy-impact-schema/v2","score_version":"policy-impact-score/v2","prompt_version":"test","run_id":run_id,
      "started_at":"s","completed_at":"e","status":"completed","mode":"llm","input_path":str(gold_path),"output_path":str(pred_path),
      "input_hash":canonical_records_hash(inputs),"output_hash":canonical_records_hash(predictions),"input_count":n,"output_count":n,
      "input_ids":[x.example_id for x in inputs],"output_ids":[x.example_id for x in predictions],"endpoint":"e","deployment":"d","api_version":"a",
      "preflight_success":True,"cache_enabled":True,"primary_calls":n,"repair_calls":fallback,"primary_rows":primary,"repair_rows":0,
      "cache_rows":0,"fallback_rows":fallback,"debug_rows":0,"llm_derived_rows":primary,"llm_derived_fraction":primary/n,
      "reportable":primary >= math.ceil(.95*n),"reportability_reason":"fixture","rows":rows,"errors":[]}
    manifest_path.write_text(json.dumps(data))
    return gold_path, pred_path, manifest_path


class ScoreTests(unittest.TestCase):
    def test_score_endpoints(self):
        perfect = {"severity_accuracy":1,"action_accuracy":1,"false_positive_rate":0,"false_negative_rate":0}
        worst = {"severity_accuracy":0,"action_accuracy":0,"false_positive_rate":1,"false_negative_rate":1}
        self.assertEqual(composite_score(perfect), (.9, 1.0)); self.assertEqual(composite_score(worst), (-.1, 0.0))

    def test_valid_complete_manifest(self):
        gold, predictions, manifest = fixture()
        self.assertTrue(validate_manifest(manifest, gold, predictions).reportable)

    def test_reportability_hash_and_repair_counter_tampering(self):
        gold, pred, manifest = fixture("train", fallback=1)
        self.assertTrue(validate_manifest(manifest, gold, pred).reportable)
        data = json.loads(manifest.read_text()); data["repair_calls"] = 0; manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "repair call counter"): validate_manifest(manifest, gold, pred)
        gold, pred, manifest = fixture("validation", fallback=1)
        with self.assertRaises(ValueError): validate_manifest(manifest, gold, pred)
        gold, pred, manifest = fixture(); data = json.loads(manifest.read_text())
        data["output_hash"] = "0" * 64; manifest.write_text(json.dumps(data))
        with self.assertRaises(ValueError): validate_manifest(manifest, gold, pred)

    def test_nonfinite_and_out_of_range_fraction_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf"), -0.01, 1.01):
            gold, pred, manifest = fixture(); data = json.loads(manifest.read_text())
            data["llm_derived_fraction"] = value; manifest.write_text(json.dumps(data))
            with self.subTest(value=value):
                with self.assertRaises(ValueError): validate_manifest(manifest, gold, pred)

    def test_ledger_identity_and_duplicate_run_id_rejected(self):
        gold, pred, manifest_path = fixture(run_id="same-run")
        manifest = validate_manifest(manifest_path, gold, pred); metrics = evaluate(gold, pred)
        ledger = Path(tempfile.mkdtemp()) / "results.tsv"
        solution_hash = "a" * 64
        _append_ledger(ledger, metrics, manifest, .9, 1.0, "validation", solution_hash)
        before = ledger.read_bytes()
        with self.assertRaisesRegex(ValueError, "duplicate ledger run_id"):
            _append_ledger(ledger, metrics, manifest, .9, 1.0, "validation", solution_hash)
        self.assertEqual(ledger.read_bytes(), before)
        with ledger.open() as handle:
            rows = list(csv.DictReader(handle, delimiter="\t"))
        self.assertEqual(rows[0]["input_label"], "validation")
        self.assertEqual(rows[0]["input_hash"], manifest.input_hash)
        self.assertEqual(rows[0]["solution_hash"], solution_hash)
        self.assertEqual(rows[0]["score"], rows[0]["normalized_score"])

    def test_direct_ledger_append_requires_solution(self):
        gold, predictions, manifest = fixture()
        ledger = Path(tempfile.mkdtemp()) / "results.tsv"
        result = subprocess.run(
            ["python3", "score_autoresearch.py", "--gold", str(gold),
             "--predictions", str(predictions), "--manifest", str(manifest),
             "--ledger", str(ledger)], cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--solution is required", result.stderr)
        self.assertFalse(ledger.exists())


if __name__ == "__main__": unittest.main()
