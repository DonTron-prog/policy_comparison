from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from schemas import DatasetExample, Prediction, load_jsonl

SEVERITIES = ["NONE", "LOW", "MEDIUM", "HIGH"]


def _unique(records: list[Any], label: str) -> dict[str, Any]:
    result = {}
    for record in records:
        if record.example_id in result:
            raise ValueError(f"duplicate example_id in {label}: {record.example_id}")
        result[record.example_id] = record
    return result


def evaluate(gold_path: Path, prediction_path: Path) -> dict[str, Any]:
    gold = _unique(load_jsonl(gold_path, DatasetExample), "gold")
    predictions = _unique(load_jsonl(prediction_path, Prediction), "predictions")
    missing = sorted(set(gold) - set(predictions))
    extra = sorted(set(predictions) - set(gold))
    if missing or extra:
        raise ValueError(f"prediction ID coverage mismatch: missing={missing}, extra={extra}")

    severity_correct = action_correct = false_positive = false_negative = 0
    none_count = non_none_count = 0
    confusion: dict[str, Counter[str]] = defaultdict(Counter)
    for example_id, example in gold.items():
        prediction = predictions[example_id]
        actual = example.gold
        severity_correct += prediction.impact_severity == actual.impact_severity
        action_correct += prediction.action_required == actual.action_required
        confusion[actual.impact_severity][prediction.impact_severity] += 1
        if actual.impact_severity == "NONE":
            none_count += 1
            false_positive += prediction.impact_severity != "NONE"
        else:
            non_none_count += 1
            false_negative += prediction.impact_severity == "NONE"

    count = len(gold)
    rate = lambda n, d: n / d if d else 0.0
    return {
        "gold_examples": count,
        "prediction_lines": count,
        "valid_prediction_rows": count,
        "evaluated_examples": count,
        "missing_predictions": 0,
        "extra_predictions": 0,
        "coverage": 1.0,
        "severity_accuracy": rate(severity_correct, count),
        "action_accuracy": rate(action_correct, count),
        "false_positive_rate": rate(false_positive, none_count),
        "false_negative_rate": rate(false_negative, non_none_count),
        "severity_confusion_matrix": {
            actual: {predicted: confusion[actual][predicted] for predicted in SEVERITIES}
            for actual in SEVERITIES
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fail-closed v2 policy-impact evaluator")
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--predictions", required=True, type=Path)
    args = parser.parse_args()
    try:
        metrics = evaluate(args.gold, args.predictions)
    except Exception as exc:
        print(f"evaluation rejected: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(metrics, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
