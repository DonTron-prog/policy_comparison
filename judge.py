"""Operator-only beginning/final holdout judge with aggregate-only state."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Callable

import runner
import solution

HOLDOUT_PATH = Path("data/holdout.jsonl")
STATE_PATH = Path(".demo/holdout_state.json")
DEFAULT_PRIVATE_ROOT = Path("../policy_comparison_private")


class JudgeError(RuntimeError):
    pass


def solution_hash(path: Path = Path("solution.py")) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_hidden_gold(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    rows = runner.load_jsonl(path)
    inputs: list[dict[str, Any]] = []
    gold: list[dict[str, str]] = []
    for row in rows:
        try:
            compact = {
                "id": row["example_id"],
                "regulation": {
                    "title": row["regulation"]["title"],
                    "applies_to": row["regulation"]["applies_to"],
                    "text": row["regulation"]["regulation_text"],
                },
                "policy": {
                    "title": row["policy"]["title"],
                    "owner": row["policy"]["owner"],
                    "text": row["policy"]["full_text"],
                },
            }
            scoring = {"id": row["example_id"], "severity": row["gold"]["impact_severity"]}
        except (KeyError, TypeError) as exc:
            raise JudgeError("invalid private gold") from exc
        if type(scoring["severity"]) is not str or not scoring["severity"]:
            raise JudgeError("invalid private gold")
        inputs.append(compact)
        gold.append(scoring)
    try:
        runner.validate_examples(inputs, labeled=False)
    except (KeyError, TypeError, ValueError) as exc:
        raise JudgeError("invalid private gold") from exc
    return inputs, gold


def load_state(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise JudgeError("invalid judge state") from exc
    if not isinstance(state, dict) or not set(state) <= {"baseline", "final"}:
        raise JudgeError("invalid judge state")
    for value in state.values():
        if not isinstance(value, dict) or set(value) != {"count", "score", "solution_hash"}:
            raise JudgeError("invalid judge state")
        if type(value["count"]) is not int or type(value["score"]) not in (int, float):
            raise JudgeError("invalid judge state")
        if not isinstance(value["solution_hash"], str):
            raise JudgeError("invalid judge state")
    return state


def save_state(path: Path, state: dict[str, dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def evaluate(
    stage: str,
    *,
    private_root: Path = DEFAULT_PRIVATE_ROOT,
    holdout_path: Path = HOLDOUT_PATH,
    state_path: Path = STATE_PATH,
    solution_path: Path = Path("solution.py"),
    client: Any = None,
    model: str | None = None,
    classifier: Callable[[Any, str, dict[str, Any]], str] = solution.classify,
    client_factory: Callable[[str, str], Any] = runner.build_azure_client,
) -> dict[str, dict[str, Any]]:
    if stage not in {"baseline", "final"}:
        raise JudgeError("invalid stage")
    state = load_state(state_path)
    if stage == "baseline" and state:
        raise JudgeError("baseline already recorded")
    if stage == "final" and ("baseline" not in state or "final" in state):
        raise JudgeError("invalid final transition")

    inputs = runner.load_jsonl(holdout_path)
    runner.validate_examples(inputs, labeled=False)
    private_inputs, gold = load_hidden_gold(private_root / "data/v2/hidden_gold.jsonl")
    if inputs != private_inputs:
        raise JudgeError("private/public pairing mismatch")
    predictions = runner.predict_rows(
        inputs,
        client=client,
        model=model,
        classifier=classifier,
        client_factory=client_factory,
    )
    _, total, score = runner.score_predictions(predictions, gold)
    state[stage] = {"count": total, "score": score, "solution_hash": solution_hash(solution_path)}
    save_state(state_path, state)
    return state


def print_aggregate(state: dict[str, dict[str, Any]]) -> None:
    baseline = state["baseline"]
    print(f"baseline score={baseline['score']:.3f} count={baseline['count']}")
    if "final" in state:
        final = state["final"]
        print(f"final score={final['score']:.3f} count={final['count']}")
        print(f"delta={final['score'] - baseline['score']:+.3f}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate holdout judge")
    parser.add_argument("stage", choices=("baseline", "final"))
    parser.add_argument("--private-root", type=Path, default=DEFAULT_PRIVATE_ROOT)
    args = parser.parse_args()
    try:
        print_aggregate(evaluate(args.stage, private_root=args.private_root))
        return 0
    except Exception:
        print("holdout evaluation failed", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
