"""Fully offline coverage for the minimal AutoResearch demo."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import subprocess
import sys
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

    def test_predict_rows_strips_labels_and_exposes_only_responses(self) -> None:
        source = runner.load_jsonl(ROOT / "data/dev.jsonl")[:2]
        seen: list[dict] = []
        client = type("Client", (), {"marker": "hidden", "chat": object()})()

        def classify(actual_client, model, example):
            self.assertIsNot(actual_client, client)
            self.assertFalse(hasattr(actual_client, "marker"))
            self.assertFalse(hasattr(actual_client, "chat"))
            self.assertFalse(hasattr(actual_client, "_client"))
            self.assertFalse(hasattr(actual_client.responses, "chat"))
            self.assertFalse(hasattr(actual_client.responses, "_responses"))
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

    def test_blank_note_is_rejected_before_data_client_or_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ledger = root / "results.tsv"
            output = root / "predictions.jsonl"
            classifier = mock.Mock(return_value="NONE")
            with mock.patch.object(runner, "load_jsonl") as load:
                with self.assertRaisesRegex(ValueError, "note must be nonblank"):
                    runner.experiment(
                        data_path=ROOT / "missing.jsonl",
                        output_path=output,
                        results_path=ledger,
                        note="  \t ",
                        classifier=classifier,
                        client_factory=mock.Mock(),
                    )
            load.assert_not_called()
            classifier.assert_not_called()
            self.assertFalse(ledger.exists())
            self.assertFalse(output.exists())

    def test_second_responses_request_for_a_row_is_rejected(self) -> None:
        class Responses:
            def __init__(self):
                self.calls = 0

            def create(self, **kwargs):
                self.calls += 1
                return object()

        responses = Responses()
        client = type("Client", (), {"responses": responses})()

        def classify(actual_client, model, example):
            actual_client.responses.create(model=model)
            actual_client.responses.create(model=model)
            return "ANY_STRING"

        with self.assertRaisesRegex(runner.EvaluatorError, "one Responses request per row"):
            runner.predict_rows(
                runner.load_jsonl(ROOT / "data/dev.jsonl")[:1],
                client=client,
                classifier=classify,
            )
        self.assertEqual(responses.calls, 1)

    def test_zero_responses_requests_and_generic_prediction_are_allowed(self) -> None:
        source = runner.load_jsonl(ROOT / "data/dev.jsonl")[:1]
        predictions = runner.predict_rows(
            source,
            client=object(),
            classifier=lambda client, model, row: "GENERIC_PREDICTION",
        )
        self.assertEqual(predictions, [{"id": source[0]["id"], "prediction": "GENERIC_PREDICTION"}])

    def test_shell_syntax_and_experiment_argument_validation(self) -> None:
        for script in ("experiment.sh", "autoresearch.sh"):
            completed = subprocess.run(
                ["bash", "-n", str(ROOT / script)], capture_output=True, text=True, check=False
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
        for arguments in ([], ["   "], ["hypothesis: one", "extra"]):
            completed = subprocess.run(
                [str(ROOT / "experiment.sh"), *arguments],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 2)
            self.assertIn("usage:", completed.stderr)

    def test_autoresearch_fake_outer_loop_keeps_then_reverts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            (root / ".venv/bin").mkdir(parents=True)
            for name in ("autoresearch.sh", "experiment.sh", "runner.py"):
                (root / name).write_bytes((ROOT / name).read_bytes())
            (root / "AGENTS.md").write_text("Follow one trial.\n", encoding="utf-8")
            (root / "program.md").write_text("One trial.\n", encoding="utf-8")
            (root / ".gitignore").write_text("__pycache__/\n.demo/\n", encoding="utf-8")
            (root / "solution.py").write_text(
                "def classify(client, model, example):\n    return 'NONE'\n", encoding="utf-8"
            )
            (root / "results.tsv").write_text(runner.RESULTS_HEADER + "\n", encoding="utf-8")

            real_python = Path(sys.executable)
            fake_python = root / ".venv/bin/python"
            fake_python.write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                "if [[ ${1:-} == runner.py ]]; then\n"
                "  rows=$(( $(wc -l < results.tsv) - 1 )); number=$((rows + 1))\n"
                "  if (( number == 1 )); then score=0.5000; correct=16; "
                "elif (( number == 2 )); then score=0.7500; correct=24; "
                "else score=0.5938; correct=19; fi\n"
                "  note=${4:-fake}; printf '%s\\t%s\\t%s\\t32\\t%s\\n' "
                "\"$number\" \"$score\" \"$correct\" \"$note\" >> results.tsv\n"
                "  exit 0\n"
                "fi\n"
                f"exec {real_python!s} \"$@\"\n",
                encoding="utf-8",
            )
            fake_opencode = Path(directory) / "opencode"
            fake_opencode.write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                "root=$3\n"
                "mkdir -p \"$root/.demo\"\n"
                "number=$(( $(grep -c '^# fake candidate' \"$root/solution.py\" || true) + 1 ))\n"
                "printf '\\n# fake candidate %s\\n' \"$number\" >> \"$root/solution.py\"\n"
                "printf 'hypothesis: fake candidate %s\\n' \"$number\" > \"$root/.demo/hypothesis.txt\"\n",
                encoding="utf-8",
            )
            for path in (root / "autoresearch.sh", root / "experiment.sh", fake_python, fake_opencode):
                path.chmod(0o755)

            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "fixture"], cwd=root, check=True)
            completed = subprocess.run(
                ["./autoresearch.sh", "2"],
                cwd=root,
                env={**os.environ, "OPENCODE_BIN": str(fake_opencode)},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("trial 1 keep", completed.stdout)
            self.assertIn("trial 2 revert", completed.stdout)
            ledger_lines = (root / "results.tsv").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(ledger_lines), 4)  # header + baseline + one row per turn
            self.assertTrue(ledger_lines[1].endswith("\thypothesis: unchanged control baseline"))
            self.assertTrue(ledger_lines[2].endswith("\thypothesis: fake candidate 1"))
            self.assertTrue(ledger_lines[3].endswith("\thypothesis: fake candidate 2"))
            selected = (root / "solution.py").read_text(encoding="utf-8")
            self.assertIn("# fake candidate 1", selected)
            self.assertNotIn("# fake candidate 2", selected)

    def test_autoresearch_rejects_staged_changes_at_start(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            (root / ".venv/bin").mkdir(parents=True)
            (root / "autoresearch.sh").write_bytes((ROOT / "autoresearch.sh").read_bytes())
            (root / "autoresearch.sh").chmod(0o755)
            (root / ".venv/bin/python").write_text(
                f"#!/usr/bin/env bash\nexec {sys.executable} \"$@\"\n", encoding="utf-8"
            )
            (root / ".venv/bin/python").chmod(0o755)
            (root / "solution.py").write_text("baseline\n", encoding="utf-8")
            (root / "results.tsv").write_text(runner.RESULTS_HEADER + "\n", encoding="utf-8")
            (root / ".gitignore").write_text(".venv/\n.demo/\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "fixture"], cwd=root, check=True)
            (root / "solution.py").write_text("staged candidate\n", encoding="utf-8")
            subprocess.run(["git", "add", "solution.py"], cwd=root, check=True)

            completed = subprocess.run(
                ["./autoresearch.sh", "1"],
                cwd=root,
                env={**os.environ, "OPENCODE_BIN": "/bin/true"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("staged changes are not allowed", completed.stderr)

    def test_autoresearch_nonzero_opencode_restores_solution_and_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            (root / ".venv/bin").mkdir(parents=True)
            (root / "autoresearch.sh").write_bytes((ROOT / "autoresearch.sh").read_bytes())
            (root / "autoresearch.sh").chmod(0o755)
            (root / ".venv/bin/python").write_text(
                f"#!/usr/bin/env bash\nexec {sys.executable} \"$@\"\n", encoding="utf-8"
            )
            (root / ".venv/bin/python").chmod(0o755)
            solution_before = b"selected solution\n"
            ledger_before = (
                runner.RESULTS_HEADER + "\n1\t0.5000\t16\t32\tcontrol baseline\n"
            ).encode()
            (root / "solution.py").write_bytes(solution_before)
            (root / "results.tsv").write_bytes(ledger_before)
            (root / ".gitignore").write_text(".venv/\n.demo/\n", encoding="utf-8")
            fake_opencode = Path(directory) / "opencode"
            fake_opencode.write_text(
                "#!/usr/bin/env bash\n"
                "root=$3\n"
                "printf 'broken candidate\\n' > \"$root/solution.py\"\n"
                "printf 'corrupt\\n' >> \"$root/results.tsv\"\n"
                "mkdir -p \"$root/.demo\"\n"
                "printf 'failed hypothesis\\n' > \"$root/.demo/hypothesis.txt\"\n"
                "exit 7\n",
                encoding="utf-8",
            )
            fake_opencode.chmod(0o755)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "fixture"], cwd=root, check=True)

            completed = subprocess.run(
                ["./autoresearch.sh", "1"],
                cwd=root,
                env={**os.environ, "OPENCODE_BIN": str(fake_opencode)},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("exited with status 7", completed.stderr)
            self.assertEqual((root / "solution.py").read_bytes(), solution_before)
            self.assertEqual((root / "results.tsv").read_bytes(), ledger_before)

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
