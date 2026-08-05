"""Fixed experiment runner for the minimal AutoResearch demo."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

import solution

DEFAULT_ENDPOINT = "https://aifnd-smartrtr-zk576cntxhzjs.services.ai.azure.com/api/projects/smartrtr"
DEFAULT_MODEL = "gpt-4o-1"
DEFAULT_API_VERSION = "2025-03-01-preview"
DEV_PATH = Path("data/dev.jsonl")
PREDICTIONS_PATH = Path(".demo/dev_predictions.jsonl")
RESULTS_PATH = Path("results.tsv")


class EvaluatorError(RuntimeError):
    """Raised when a classifier violates an evaluator-enforced contract."""


class _OneCallResponses:
    """Narrow evaluator guardrail exposing only one Responses create call."""

    __slots__ = ("__create", "__called")

    def __init__(self, create: Callable[..., Any]) -> None:
        self.__create = create
        self.__called = False

    def create(self, *args: Any, **kwargs: Any) -> Any:
        if self.__called:
            raise EvaluatorError("classifier exceeded the one Responses request per row limit")
        self.__called = True
        return self.__create(*args, **kwargs)


class _OneCallClient:
    """Public classifier surface: ``client.responses.create(...)`` only."""

    __slots__ = ("responses",)

    def __init__(self, client: Any) -> None:
        # Resolve responses lazily so a zero-request heuristic needs no client API.
        self.responses = _OneCallResponses(lambda *args, **kwargs: client.responses.create(*args, **kwargs))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                raise ValueError(f"blank JSONL row {number}")
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f"JSONL row {number} is not an object")
            rows.append(value)
    if not rows:
        raise ValueError("dataset is empty")
    return rows


def validate_examples(rows: list[dict[str, Any]], *, labeled: bool) -> None:
    root = {"id", "regulation", "policy"} | ({"severity", "rationale"} if labeled else set())
    seen: set[str] = set()
    for row in rows:
        if set(row) != root or not isinstance(row["id"], str) or not row["id"]:
            raise ValueError("invalid example fields")
        if row["id"] in seen:
            raise ValueError("duplicate example id")
        seen.add(row["id"])
        for key, fields in (("regulation", {"title", "applies_to", "text"}), ("policy", {"title", "owner", "text"})):
            value = row[key]
            if not isinstance(value, dict) or set(value) != fields:
                raise ValueError(f"invalid {key} fields")
            if any(not isinstance(item, str) or not item.strip() for item in value.values()):
                raise ValueError(f"invalid {key} value")
        if labeled:
            if type(row["severity"]) is not str or not row["severity"]:
                raise ValueError("invalid label")
            if type(row["rationale"]) is not str or not row["rationale"]:
                raise ValueError("invalid label")


def strip_labels(row: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if key not in {"severity", "rationale"}}


def azure_settings() -> tuple[str, str, str]:
    return (
        os.getenv("AZURE_AI_PROJECT_ENDPOINT", DEFAULT_ENDPOINT),
        os.getenv("AZURE_AI_MODEL_DEPLOYMENT", DEFAULT_MODEL),
        os.getenv("AZURE_AI_API_VERSION", DEFAULT_API_VERSION),
    )


def build_azure_client(
    endpoint: str,
    api_version: str,
    *,
    credential_factory: Callable[[], Any] | None = None,
    project_client_cls: Any = None,
) -> Any:
    if credential_factory is None:
        from azure.identity import DefaultAzureCredential
        credential_factory = DefaultAzureCredential
    if project_client_cls is None:
        from azure.ai.projects import AIProjectClient
        project_client_cls = AIProjectClient
    project = project_client_cls(endpoint=endpoint, credential=credential_factory())
    return project.get_openai_client(api_version=api_version)


def validate_predictions(predictions: list[dict[str, str]], expected_ids: list[str]) -> None:
    if len(predictions) != len(expected_ids):
        raise ValueError("prediction coverage mismatch")
    ids: list[str] = []
    for row in predictions:
        if type(row) is not dict or set(row) != {"id", "prediction"}:
            raise ValueError("invalid prediction")
        if type(row["id"]) is not str or type(row["prediction"]) is not str:
            raise ValueError("invalid prediction")
        ids.append(row["id"])
    if ids != expected_ids or len(ids) != len(set(ids)):
        raise ValueError("prediction coverage mismatch")


def predict_rows(
    rows: list[dict[str, Any]],
    *,
    client: Any = None,
    model: str | None = None,
    classifier: Callable[[Any, str, dict[str, Any]], str] = solution.classify,
    client_factory: Callable[[str, str], Any] = build_azure_client,
    progress: Callable[[int, int], None] | None = None,
) -> list[dict[str, str]]:
    labeled = "severity" in rows[0]
    validate_examples(rows, labeled=labeled)
    endpoint, default_model, api_version = azure_settings()
    if client is None:
        client = client_factory(endpoint, api_version)
    chosen_model = model or default_model
    predictions = []
    for index, row in enumerate(rows, 1):
        row_client = _OneCallClient(client)
        prediction = classifier(row_client, chosen_model, strip_labels(row))
        if type(prediction) is not str:
            raise ValueError("classifier returned invalid prediction")
        predictions.append({"id": row["id"], "prediction": prediction})
        if progress is not None:
            progress(index, len(rows))
    validate_predictions(predictions, [row["id"] for row in rows])
    return predictions


def score_predictions(predictions: list[dict[str, str]], gold: list[dict[str, Any]]) -> tuple[int, int, float]:
    validate_predictions(predictions, [row["id"] for row in gold])
    if any(type(row.get("severity")) is not str or not row["severity"] for row in gold):
        raise ValueError("gold severity missing")
    correct = sum(prediction["prediction"] == row["severity"] for prediction, row in zip(predictions, gold))
    total = len(gold)
    return correct, total, correct / total


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows), encoding="utf-8")


RESULTS_HEADER = "experiment\taccuracy\tcorrect\ttotal\tnote"


def result_history(path: Path) -> list[tuple[int, float]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != RESULTS_HEADER:
        raise ValueError("invalid results ledger header")
    history: list[tuple[int, float]] = []
    for expected, line in enumerate(lines[1:], 1):
        fields = line.split("\t")
        if len(fields) != 5:
            raise ValueError("invalid results ledger row")
        try:
            number, accuracy = int(fields[0]), float(fields[1])
        except ValueError as exc:
            raise ValueError("invalid results ledger row") from exc
        if number != expected or not 0 <= accuracy <= 1:
            raise ValueError("invalid results ledger sequence")
        history.append((number, accuracy))
    return history


def append_result(path: Path, experiment: int, accuracy: float, correct: int, total: int, note: str) -> None:
    history = result_history(path)
    if experiment != len(history) + 1:
        raise ValueError("invalid results ledger sequence")
    if not path.exists():
        path.write_text(RESULTS_HEADER + "\n", encoding="utf-8")
    clean_note = str(note).replace("\t", " ").replace("\n", " ")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{experiment}\t{accuracy:.4f}\t{correct}\t{total}\t{clean_note}\n")


def format_result(number: int, correct: int, total: int, accuracy: float, previous: float | None) -> str:
    text = f"Experiment {number}: {correct}/{total} correct — {accuracy:.1%}"
    if previous is not None:
        text += f" (change from previous: {(accuracy - previous) * 100:+.1f} pp)"
    return text


def experiment(
    *,
    data_path: Path = DEV_PATH,
    output_path: Path = PREDICTIONS_PATH,
    results_path: Path = RESULTS_PATH,
    note: str = "",
    start: Callable[[int, int], None] | None = None,
    progress: Callable[[int, int], None] | None = None,
    **predict_kwargs: Any,
) -> tuple[int, int, int, float, float | None]:
    if type(note) is not str or not note.strip():
        raise ValueError("experiment note must be nonblank")
    rows = load_jsonl(data_path)
    validate_examples(rows, labeled=True)
    history = result_history(results_path)
    number = len(history) + 1
    previous = history[-1][1] if history else None
    if start is not None:
        start(number, len(rows))
    predictions = predict_rows(rows, progress=progress, **predict_kwargs)
    correct, total, accuracy = score_predictions(predictions, rows)
    write_jsonl(output_path, predictions)
    append_result(results_path, number, accuracy, correct, total, note)
    return number, correct, total, accuracy, previous


def main() -> int:
    parser = argparse.ArgumentParser(description="AutoResearch demo runner")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show-example")
    run = sub.add_parser("experiment")
    run.add_argument("--note", required=True)
    args = parser.parse_args()
    try:
        if args.command == "show-example":
            row = load_jsonl(Path("data/train.jsonl"))[0]
            print(json.dumps(row, indent=2, ensure_ascii=False))
        else:
            def announce(number: int, total: int) -> None:
                print(f"Starting experiment {number}: {total} calls", flush=True)

            def show_progress(done: int, total: int) -> None:
                print(".", end="", flush=True)
                if done == total:
                    print()

            number, correct, total, accuracy, previous = experiment(
                note=args.note, start=announce, progress=show_progress
            )
            print(format_result(number, correct, total, accuracy, previous))
        return 0
    except Exception as exc:
        print(f"experiment failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
