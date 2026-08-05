"""Fully offline coverage for the minimal AutoResearch demo."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import judge
import runner
import solution

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_LABELS = ("NONE", "LOW", "MEDIUM", "HIGH")
EXPECTED_ACTIONS = {"NONE": "NO ACTION", "LOW": "REVIEW", "MEDIUM": "UPDATE", "HIGH": "UPDATE"}


def private_fixture(row: dict, severity: str, index: int) -> dict:
    """Expand a compact public row into the private dataset's old schema."""
    return {
        "dataset_version": "2",
        "domain": "fixture",
        "example_id": row["id"],
        "regulation": {
            "agency_names": ["Fixture Agency"],
            "applies_to": row["regulation"]["applies_to"],
            "document_type": "Final rule",
            "effective_date": "2028-01-01",
            "publication_date": "2027-01-01",
            "regulation_id": f"REG-{index}",
            "regulation_text": row["regulation"]["text"],
            "source": "synthetic",
            "status": "final_rule",
            "title": row["regulation"]["title"],
        },
        "policy": {
            "domain_tags": ["fixture"],
            "full_text": row["policy"]["text"],
            "last_reviewed": "2027-01-01",
            "owner": row["policy"]["owner"],
            "policy_id": f"POL-{index}",
            "title": row["policy"]["title"],
        },
        "gold": {
            "absence_note": None,
            "action_required": EXPECTED_ACTIONS.get(severity, "LEGACY UNUSED"),
            "impact_severity": severity,
            "policy_evidence": ["private fixture evidence"],
            "rationale": f"secret-{index}",
            "regulation_evidence": ["private fixture evidence"],
        },
    }


class DemoTests(unittest.TestCase):
    def test_dataset_shape_balance_and_compact_schema(self) -> None:
        expected = {"train": 32, "dev": 32, "holdout": 32}
        all_ids: set[str] = set()
        policy_texts: set[str] = set()
        split_rows: dict[str, list[dict]] = {}
        for split, count in expected.items():
            rows = runner.load_jsonl(ROOT / f"data/{split}.jsonl")
            split_rows[split] = rows
            self.assertEqual(len(rows), count)
            runner.validate_examples(rows, labeled=split != "holdout")
            ids = [row["id"] for row in rows]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertTrue(all(re.fullmatch(r"ex-[0-9a-f]{32}", identifier) for identifier in ids))
            self.assertFalse(all_ids.intersection(ids))
            all_ids.update(ids)
            texts = [row["policy"]["text"] for row in rows]
            self.assertEqual(len(texts), len(set(texts)))
            self.assertFalse(policy_texts.intersection(texts))
            policy_texts.update(texts)
            if split == "holdout":
                self.assertTrue(all("severity" not in row and "rationale" not in row for row in rows))
            else:
                self.assertEqual(Counter(row["severity"] for row in rows), {label: count // 4 for label in EXPECTED_LABELS})

        dev_families: dict[tuple[str, str], list[dict]] = {}
        for row in split_rows["dev"]:
            key = (row["regulation"]["title"], row["regulation"]["text"])
            dev_families.setdefault(key, []).append(row)
        self.assertEqual(len(dev_families), 8)
        for family in dev_families.values():
            self.assertEqual(len(family), 4)
            self.assertEqual({row["severity"] for row in family}, set(EXPECTED_LABELS))

        holdout_families = Counter(
            (row["regulation"]["title"], row["regulation"]["text"])
            for row in split_rows["holdout"]
        )
        self.assertEqual(len(holdout_families), 8)
        self.assertEqual(set(holdout_families.values()), {4})

    def test_predict_rows_strips_labels_and_uses_injected_client(self) -> None:
        source = runner.load_jsonl(ROOT / "data/dev.jsonl")[:2]
        seen: list[dict] = []
        client = object()

        def classify(actual_client, model, example):
            self.assertIs(actual_client, client)
            self.assertEqual(model, "offline-model")
            self.assertNotIn("severity", example)
            self.assertNotIn("rationale", example)
            seen.append(example)
            return "UNLISTED_PREDICTION"

        predictions = runner.predict_rows(source, client=client, model="offline-model", classifier=classify)
        self.assertEqual(len(seen), 2)
        self.assertEqual(predictions[0], {"id": source[0]["id"], "prediction": "UNLISTED_PREDICTION"})
        self.assertIn("severity", source[0])  # stripping does not mutate the dataset

    def test_validation_coverage_unknown_prediction_scoring_and_ledger(self) -> None:
        gold = runner.load_jsonl(ROOT / "data/dev.jsonl")[:2]
        predictions = [
            {"id": gold[0]["id"], "prediction": gold[0]["severity"]},
            {"id": gold[1]["id"], "prediction": "ARBITRARY_UNKNOWN_LABEL"},
        ]
        runner.validate_predictions(predictions, [row["id"] for row in gold])
        correct, total, accuracy = runner.score_predictions(predictions, gold)
        self.assertEqual((correct, total, accuracy), (1, 2, 0.5))

        bad_schema = [dict(row) for row in predictions]
        bad_schema[0]["unexpected"] = "extra"
        with self.assertRaises(ValueError):
            runner.validate_predictions(bad_schema, [row["id"] for row in gold])
        with self.assertRaises(ValueError):
            runner.validate_predictions(predictions[:1], [row["id"] for row in gold])
        with self.assertRaises(ValueError):
            runner.validate_predictions(list(reversed(predictions)), [row["id"] for row in gold])
        with self.assertRaises(ValueError):
            runner.validate_predictions([predictions[0], predictions[0]], [row["id"] for row in gold])
        wrong_type = [dict(row) for row in predictions]
        wrong_type[0]["prediction"] = 1
        with self.assertRaises(ValueError):
            runner.validate_predictions(wrong_type, [row["id"] for row in gold])

        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "results.tsv"
            runner.append_result(ledger, 1, accuracy, correct, total, "line\nbreak")
            runner.append_result(ledger, 2, 0.75, 24, 32, "second")
            lines = ledger.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], "experiment\taccuracy\tcorrect\ttotal\tnote")
            self.assertEqual([item[0] for item in runner.result_history(ledger)], [1, 2])
            self.assertEqual(len(lines), 3)
            self.assertEqual(len(lines[1].split("\t")), 5)
            with self.assertRaises(ValueError):
                runner.append_result(ledger, 4, 1.0, 32, 32, "skipped number")

    def test_experiment_numbering_progress_output_and_note(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ledger = root / "results.tsv"
            output = root / "predictions.jsonl"
            starts: list[tuple[int, int]] = []
            progress: list[tuple[int, int]] = []
            kwargs = {
                "data_path": ROOT / "data/dev.jsonl",
                "output_path": output,
                "results_path": ledger,
                "client": object(),
                "classifier": lambda client, model, row: "NONE",
                "start": lambda number, total: starts.append((number, total)),
                "progress": lambda done, total: progress.append((done, total)),
            }
            first = runner.experiment(note="baseline", **kwargs)
            second = runner.experiment(note="changed prompt", **kwargs)
            self.assertEqual(starts, [(1, 32), (2, 32)])
            self.assertEqual(progress[:2], [(1, 32), (2, 32)])
            self.assertEqual(progress[-1], (32, 32))
            self.assertEqual(len(progress), 64)
            self.assertEqual([item[0] for item in runner.result_history(ledger)], [1, 2])
            self.assertIn("\tbaseline", ledger.read_text(encoding="utf-8"))
            text = runner.format_result(*second)
            self.assertRegex(text, r"^Experiment 2: \d+/32 correct — \d+\.\d% \(change from previous: [+-]\d+\.\d pp\)$")
            self.assertEqual(len(output.read_text(encoding="utf-8").splitlines()), 32)

    def test_blank_note_is_accepted_recorded_and_does_not_block_calls(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ledger = root / "results.tsv"
            output = root / "predictions.jsonl"
            classifier = mock.Mock(return_value="NONE")
            result = runner.experiment(
                data_path=ROOT / "data/dev.jsonl",
                output_path=output,
                results_path=ledger,
                note="",
                client=object(),
                classifier=classifier,
            )
            self.assertEqual(result[0], 1)
            self.assertEqual(classifier.call_count, 32)
            self.assertTrue(ledger.read_text(encoding="utf-8").splitlines()[1].endswith("\t"))
            self.assertEqual(len(output.read_text(encoding="utf-8").splitlines()), 32)

    def test_experiment_cli_presents_start_progress_and_change(self) -> None:
        captured: dict[str, object] = {}

        def fake_experiment(**kwargs):
            captured.update(kwargs)
            kwargs["start"](3, 32)
            for done in range(1, 33):
                kwargs["progress"](done, 32)
            return 3, 24, 32, 0.75, 0.5

        stdout = io.StringIO()
        with mock.patch.object(runner, "experiment", side_effect=fake_experiment), \
             mock.patch("sys.argv", ["runner.py", "experiment", "--note", "prompt update"]), \
             contextlib.redirect_stdout(stdout):
            self.assertEqual(runner.main(), 0)
        self.assertEqual(captured["note"], "prompt update")
        self.assertEqual(stdout.getvalue().splitlines(), [
            "Starting experiment 3: 32 calls",
            "." * 32,
            "Experiment 3: 24/32 correct — 75.0% (change from previous: +25.0 pp)",
        ])

    def test_azure_settings_and_lazy_client_construction(self) -> None:
        calls: dict[str, object] = {}
        credential = object()
        openai_client = object()

        class Project:
            def __init__(self, *, endpoint, credential):
                calls.update(endpoint=endpoint, credential=credential)

            def get_openai_client(self, *, api_version):
                calls["api_version"] = api_version
                return openai_client

        result = runner.build_azure_client(
            "https://example.test/project",
            "2099-preview",
            credential_factory=lambda: credential,
            project_client_cls=Project,
        )
        self.assertIs(result, openai_client)
        self.assertEqual(calls, {"endpoint": "https://example.test/project", "credential": credential, "api_version": "2099-preview"})
        with mock.patch.dict(os.environ, {"AZURE_AI_MODEL_DEPLOYMENT": "override-model"}, clear=False):
            self.assertEqual(runner.azure_settings()[1], "override-model")

    def test_judge_transitions_aggregate_state_and_redacted_output(self) -> None:
        public_rows = runner.load_jsonl(ROOT / "data/holdout.jsonl")
        severities = [EXPECTED_LABELS[index % 4] for index in range(len(public_rows))]
        severities[0] = "PRIVATE_CUSTOM_LABEL"
        private_rows = [
            private_fixture(row, severity, index)
            for index, (row, severity) in enumerate(zip(public_rows, severities))
        ]
        by_id = {row["id"]: severity for row, severity in zip(public_rows, severities)}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            private = root / "private/data/v2"
            private.mkdir(parents=True)
            (private / "hidden_gold.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in private_rows), encoding="utf-8"
            )
            state_path = root / ".demo/holdout_state.json"
            candidate = root / "solution.py"
            candidate.write_text("baseline", encoding="utf-8")

            baseline = judge.evaluate(
                "baseline",
                private_root=root / "private",
                holdout_path=ROOT / "data/holdout.jsonl",
                state_path=state_path,
                solution_path=candidate,
                client=object(),
                classifier=lambda client, model, row: "NONE",
            )
            self.assertEqual(set(baseline["baseline"]), {"count", "score", "solution_hash"})
            with self.assertRaises(judge.JudgeError):
                judge.evaluate("baseline", private_root=root / "private", state_path=state_path)

            candidate.write_text("final", encoding="utf-8")
            final = judge.evaluate(
                "final",
                private_root=root / "private",
                holdout_path=ROOT / "data/holdout.jsonl",
                state_path=state_path,
                solution_path=candidate,
                client=object(),
                classifier=lambda client, model, row: by_id[row["id"]],
            )
            self.assertEqual(final["final"]["score"], 1.0)
            self.assertNotEqual(final["baseline"]["solution_hash"], final["final"]["solution_hash"])
            persisted = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(set(persisted), {"baseline", "final"})
            self.assertFalse(any(path.name.endswith("predictions.jsonl") for path in root.rglob("*")))
            with self.assertRaises(judge.JudgeError):
                judge.evaluate("final", private_root=root / "private", state_path=state_path)

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                judge.print_aggregate(final)
            text = output.getvalue()
            self.assertIn("baseline score=", text)
            self.assertIn("final score=", text)
            self.assertIn("delta=", text)
            self.assertNotIn("ex-", text)
            self.assertNotIn("secret", text)
            self.assertNotIn("HIGH", text)

    def test_judge_rejects_same_id_content_mutation_before_inference(self) -> None:
        public_rows = runner.load_jsonl(ROOT / "data/holdout.jsonl")
        private_rows = [private_fixture(row, "NONE", index) for index, row in enumerate(public_rows)]
        private_rows[0]["policy"]["full_text"] += " Mutated private text."
        calls = []
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            private = root / "private/data/v2"
            private.mkdir(parents=True)
            (private / "hidden_gold.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in private_rows), encoding="utf-8"
            )
            with self.assertRaisesRegex(judge.JudgeError, "pairing mismatch"):
                judge.evaluate(
                    "baseline",
                    private_root=root / "private",
                    holdout_path=ROOT / "data/holdout.jsonl",
                    state_path=root / "state.json",
                    solution_path=ROOT / "solution.py",
                    client=object(),
                    classifier=lambda client, model, row: calls.append(row) or "NONE",
                )
        self.assertEqual(calls, [])

    def test_judge_cli_failure_is_generic(self) -> None:
        stderr = io.StringIO()
        with mock.patch.object(judge, "evaluate", side_effect=RuntimeError("sensitive row ex-secret")), \
             mock.patch("sys.argv", ["judge.py", "baseline"]), contextlib.redirect_stderr(stderr):
            self.assertEqual(judge.main(), 1)
        self.assertEqual(stderr.getvalue().strip(), "holdout evaluation failed")

    def test_solution_responses_json_mode(self) -> None:
        class Responses:
            def create(self, **kwargs):
                self.kwargs = kwargs
                return type("Response", (), {"output_text": '{"severity":"MEDIUM"}'})()

        responses = Responses()
        client = type("Client", (), {"responses": responses})()
        example = runner.strip_labels(runner.load_jsonl(ROOT / "data/train.jsonl")[0])
        self.assertEqual(solution.classify(client, "offline", example), "MEDIUM")
        self.assertEqual(responses.kwargs["text"], {"format": {"type": "json_object"}})
        self.assertEqual(responses.kwargs["model"], "offline")


if __name__ == "__main__":
    unittest.main()
