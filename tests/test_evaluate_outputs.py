import json
import tempfile
import unittest
from pathlib import Path

from evaluate_outputs import evaluate

ROOT = Path(__file__).resolve().parents[1]


class EvaluateTests(unittest.TestCase):
    def setUp(self):
        self.gold = ROOT / "data/v2/validation.jsonl"
        self.rows = [json.loads(x) for x in self.gold.read_text().splitlines()]

    def write(self, rows):
        handle = tempfile.NamedTemporaryFile("w", delete=False)
        with handle:
            for row in rows: handle.write(json.dumps(row) + "\n")
        return Path(handle.name)

    def predictions(self):
        return [{"example_id": x["example_id"], "impact_severity": x["gold"]["impact_severity"], "action_required": x["gold"]["action_required"]} for x in self.rows]

    def test_perfect_reordered_exact_coverage(self):
        metrics = evaluate(self.gold, self.write(list(reversed(self.predictions()))))
        self.assertEqual(metrics["coverage"], 1.0)
        self.assertEqual(metrics["severity_accuracy"], 1.0)

    def test_missing_duplicate_extra_alias_nested_and_blank_fail(self):
        variants = []
        base = self.predictions()
        variants.append(base[:-1])
        variants.append(base + [base[0]])
        variants.append(base + [{"example_id": "extra", "impact_severity": "NONE", "action_required": "NO ACTION"}])
        variants.append([{"id": x["example_id"], "impact_severity": x["impact_severity"], "action_required": x["action_required"]} for x in base])
        variants.append([{"example_id": x["example_id"], "prediction": {"impact_severity": x["impact_severity"], "action_required": x["action_required"]}} for x in base])
        for rows in variants:
            with self.subTest(kind=len(rows)):
                with self.assertRaises(ValueError): evaluate(self.gold, self.write(rows))
        path = self.write(base); path.write_text(path.read_text() + "\n")
        with self.assertRaises(ValueError): evaluate(self.gold, path)


if __name__ == "__main__": unittest.main()
