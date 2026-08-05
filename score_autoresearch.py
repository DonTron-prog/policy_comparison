from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluate_outputs import evaluate


def composite_score(metrics: dict[str, Any]) -> float:
    return (
        0.55 * metrics["severity_accuracy"]
        + 0.35 * metrics["action_accuracy"]
        - 0.05 * metrics["false_positive_rate"]
        - 0.05 * metrics["false_negative_rate"]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Score autoresearch predictions with one scalar objective.")
    parser.add_argument("--gold", required=True, type=Path, help="Gold JSONL dataset path.")
    parser.add_argument("--predictions", required=True, type=Path, help="Prediction JSONL path.")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print full metrics as JSON. By default, prints a compact one-line summary.",
    )
    args = parser.parse_args()

    metrics = evaluate(args.gold, args.predictions)
    metrics["score"] = composite_score(metrics)

    if args.json:
        print(json.dumps(metrics, indent=2, sort_keys=True))
    else:
        print(
            "score={score:.6f} severity_accuracy={severity_accuracy:.6f} "
            "action_accuracy={action_accuracy:.6f} false_positive_rate={false_positive_rate:.6f} "
            "false_negative_rate={false_negative_rate:.6f} evaluated_examples={evaluated_examples} "
            "missing_predictions={missing_predictions}".format(**metrics)
        )


if __name__ == "__main__":
    main()
