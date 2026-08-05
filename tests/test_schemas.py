import json
import unittest
from pathlib import Path
from pydantic import ValidationError

from schemas import DatasetExample, InputExample, Prediction, canonical_records_hash, load_jsonl, strip_gold

ROOT = Path(__file__).resolve().parents[1]


class SchemaTests(unittest.TestCase):
    def test_all_public_rows_validate_and_hidden_has_no_gold(self):
        train = load_jsonl(ROOT / "data/v2/train.jsonl", DatasetExample)
        validation = load_jsonl(ROOT / "data/v2/validation.jsonl", DatasetExample)
        hidden = load_jsonl(ROOT / "data/v2/hidden_inputs.jsonl", InputExample)
        self.assertEqual((len(train), len(validation), len(hidden)), (32, 16, 16))
        self.assertTrue(all(x.example_id.startswith("ex-") for x in train + validation + hidden))
        self.assertNotIn("gold", hidden[0].model_dump())

    def test_hidden_strip_hash_contract(self):
        validation = load_jsonl(ROOT / "data/v2/validation.jsonl", DatasetExample)
        stripped = [strip_gold(x) for x in validation]
        self.assertEqual(canonical_records_hash(stripped), canonical_records_hash([InputExample.model_validate(x.model_dump()) for x in stripped]))

    def test_prediction_rejects_extra_type_and_invalid_pair(self):
        with self.assertRaises(ValidationError):
            Prediction(example_id="x", impact_severity="LOW", action_required="UPDATE")
        with self.assertRaises(ValidationError):
            Prediction.model_validate({"example_id": 2, "impact_severity": "LOW", "action_required": "REVIEW"})
        with self.assertRaises(ValidationError):
            Prediction.model_validate({"example_id": "x", "impact_severity": "LOW", "action_required": "REVIEW", "note": "x"})


if __name__ == "__main__": unittest.main()
