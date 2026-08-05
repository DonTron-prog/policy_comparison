from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from schemas import Action, DatasetExample, Severity


SEVERITIES: list[Severity] = ["NONE", "LOW", "MEDIUM", "HIGH"]
ACTIONS: list[Action] = ["NO ACTION", "REVIEW", "UPDATE"]


def load_gold(path: Path) -> dict[str, DatasetExample]:
    examples: dict[str, DatasetExample] = {}
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            example = DatasetExample.model_validate_json(line)
            if example.example_id in examples:
                raise ValueError(f"duplicate example_id in gold at line {line_number}: {example.example_id}")
            examples[example.example_id] = example
    return examples


def normalize_prediction(payload: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    example_id = payload.get("example_id") or payload.get("id")
    severity = payload.get("impact_severity")
    action = payload.get("action_required")
    if isinstance(payload.get("gold"), dict):
        severity = severity or payload["gold"].get("impact_severity")
        action = action or payload["gold"].get("action_required")
    if isinstance(payload.get("prediction"), dict):
        severity = severity or payload["prediction"].get("impact_severity")
        action = action or payload["prediction"].get("action_required")
    return example_id, severity, action


def load_predictions(path: Path) -> tuple[dict[str, tuple[str, str]], int, int]:
    predictions: dict[str, tuple[str, str]] = {}
    total_lines = 0
    parsed_lines = 0
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            total_lines += 1
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            parsed_lines += 1
            example_id, severity, action = normalize_prediction(payload)
            if example_id and severity in SEVERITIES and action in ACTIONS:
                predictions[example_id] = (severity, action)
    return predictions, parsed_lines, total_lines


def safe_rate(numerator: int, denominator: int) -> float:
    return 0.0 if denominator == 0 else numerator / denominator


def evaluate(gold_path: Path, prediction_path: Path) -> dict[str, Any]:
    gold = load_gold(gold_path)
    predictions, parsed_lines, total_lines = load_predictions(prediction_path)
    evaluated_ids = [example_id for example_id in gold if example_id in predictions]

    severity_correct = 0
    action_correct = 0
    false_positive = 0
    false_positive_denominator = 0
    false_negative = 0
    false_negative_denominator = 0
    confusion: dict[str, Counter[str]] = defaultdict(Counter)

    for example_id in evaluated_ids:
        example = gold[example_id]
        predicted_severity, predicted_action = predictions[example_id]
        gold_severity = example.gold.impact_severity
        gold_action = example.gold.action_required
        severity_correct += int(predicted_severity == gold_severity)
        action_correct += int(predicted_action == gold_action)
        confusion[gold_severity][predicted_severity] += 1

        if gold_severity == "NONE":
            false_positive_denominator += 1
            false_positive += int(predicted_severity != "NONE")
        else:
            false_negative_denominator += 1
            false_negative += int(predicted_severity == "NONE")

    matrix = {
        gold_label: {predicted_label: confusion[gold_label][predicted_label] for predicted_label in SEVERITIES}
        for gold_label in SEVERITIES
    }
    return {
        "gold_examples": len(gold),
        "prediction_lines": total_lines,
        "json_parse_rate": safe_rate(parsed_lines, total_lines),
        "valid_prediction_rows": len(predictions),
        "evaluated_examples": len(evaluated_ids),
        "missing_predictions": len(gold) - len(evaluated_ids),
        "severity_accuracy": safe_rate(severity_correct, len(evaluated_ids)),
        "action_accuracy": safe_rate(action_correct, len(evaluated_ids)),
        "false_positive_rate": safe_rate(false_positive, false_positive_denominator),
        "false_negative_rate": safe_rate(false_negative, false_negative_denominator),
        "severity_confusion_matrix": matrix,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate regulatory impact model JSONL outputs.")
    parser.add_argument("--gold", required=True, type=Path, help="Gold JSONL dataset path.")
    parser.add_argument("--predictions", required=True, type=Path, help="Prediction JSONL path.")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.gold, args.predictions), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
