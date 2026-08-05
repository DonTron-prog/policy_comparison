import hashlib
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.export_workspace import ARTIFACT_DIRS, MODE_FILES, ROOT, export, verify_fixed_workspace


class ExportTests(unittest.TestCase):
    def check_development(self):
        destination = Path(tempfile.mkdtemp()) / "development"
        manifest = export("development", destination)
        files = {p.relative_to(destination).as_posix() for p in destination.rglob("*") if p.is_file()}
        self.assertEqual(files, set(MODE_FILES["development"]) | {"workspace-manifest.json"})
        writable = [x["path"] for x in manifest["files"] if os.stat(destination/x["path"]).st_mode & stat.S_IWUSR]
        self.assertEqual(writable, ["autoresearch/solution.py"])
        verify_fixed_workspace(destination)
        return destination

    def test_exact_allowlists_promotion_and_final_freeze(self):
        development = self.check_development()
        promoted = development/"autoresearch/solution.py"
        promoted.write_text(promoted.read_text() + "\n# reviewed experiment\n")
        final = Path(tempfile.mkdtemp()) / "final"
        manifest = export("final", final, solution_from=promoted)
        files = {p.relative_to(final).as_posix() for p in final.rglob("*") if p.is_file()}
        self.assertEqual(files, set(MODE_FILES["final"]) | {"workspace-manifest.json"})
        self.assertEqual((final/"autoresearch/solution.py").read_bytes(), promoted.read_bytes())
        self.assertFalse(os.stat(final/"autoresearch/solution.py").st_mode & stat.S_IWUSR)
        self.assertIsNone(manifest["only_writable_source"])
        verify_fixed_workspace(final, "final", expected_solution=promoted)
        expected_hash = hashlib.sha256(promoted.read_bytes()).hexdigest()
        verify_fixed_workspace(final, "final", expected_solution_sha256=expected_hash)
        with self.assertRaisesRegex(ValueError, "requires exactly one"):
            verify_fixed_workspace(final, "final")
        self.assertEqual(len((final/"data/v2/hidden_inputs.jsonl").read_text().splitlines()), 16)
        self.assertFalse((final/"tests").exists()); self.assertFalse((final/"scripts").exists()); self.assertFalse((final/"demos").exists())

        frozen = final/"autoresearch/solution.py"; frozen.chmod(0o644); frozen.write_text("tampered\n")
        with self.assertRaisesRegex(ValueError, "fixed workspace file changed"):
            verify_fixed_workspace(final, "final", expected_solution=promoted)
        frozen.write_bytes(promoted.read_bytes())
        workspace_manifest = final/"workspace-manifest.json"; workspace_manifest.chmod(0o644)
        manifest_data = json.loads(workspace_manifest.read_text())
        next(item for item in manifest_data["files"] if item["path"] == "autoresearch/solution.py")["sha256"] = "0" * 64
        workspace_manifest.write_text(json.dumps(manifest_data))
        with self.assertRaisesRegex(ValueError, "workspace manifest record mismatch"):
            verify_fixed_workspace(final, "final", expected_solution=promoted)

    def test_fixed_file_verification_blocks_promotion(self):
        development = self.check_development()
        fixed = development/"data/v2/validation.jsonl"; fixed.chmod(0o644); fixed.write_text("tampered\n")
        with self.assertRaisesRegex(ValueError, "fixed workspace file changed"):
            verify_fixed_workspace(development)
        with self.assertRaises(ValueError):
            export("final", Path(tempfile.mkdtemp())/"final", solution_from=development/"autoresearch/solution.py")

    def test_export_readme_has_only_available_nonsecret_commands(self):
        development = self.check_development(); text = (development/"README.md").read_text()
        self.assertNotIn("make ", text); self.assertNotIn("scripts/", text)
        self.assertNotIn("PRIVATE_ROOT", text); self.assertNotIn("policy_comparison_private", text)
        self.assertIn("PYTHONDONTWRITEBYTECODE=1 python3 autoresearch/solution.py", text)
        self.assertIn("PYTHONDONTWRITEBYTECODE=1 python3 score_autoresearch.py", text)
        self.assertIn("PYTHONDONTWRITEBYTECODE=1 python3 autoresearch/solution.py",
                      (development/"autoresearch/README.md").read_text())
        for relative in ("requirements.txt", "autoresearch/solution.py", "score_autoresearch.py",
                         "data/v2/validation.jsonl"):
            self.assertTrue((development/relative).is_file())
        result = subprocess.run(["python3", "autoresearch/solution.py", "--help"], cwd=development,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_runtime_bytecode_is_removed_without_weakening_verification(self):
        development = self.check_development()
        environment = os.environ.copy()
        environment.pop("PYTHONDONTWRITEBYTECODE", None)
        environment.pop("PYTHONPYCACHEPREFIX", None)
        solution = subprocess.run([
            "python3", "autoresearch/solution.py", "--input", "data/v2/validation.jsonl",
            "--output", "autoresearch/outputs/validation.jsonl", "--manifest",
            "autoresearch/runs/validation.manifest.json", "--no-llm",
        ], cwd=development, env=environment, capture_output=True, text=True)
        self.assertEqual(solution.returncode, 0, solution.stderr)
        scorer = subprocess.run([
            "python3", "score_autoresearch.py", "--gold", "data/v2/validation.jsonl",
            "--predictions", "autoresearch/outputs/validation.jsonl", "--manifest",
            "autoresearch/runs/validation.manifest.json", "--json",
        ], cwd=development, env=environment, capture_output=True, text=True)
        self.assertEqual(scorer.returncode, 2)
        self.assertIn("debug/no-LLM runs are nonreportable", scorer.stderr)
        caches = list((development/"__pycache__").glob("*.pyc"))
        self.assertTrue(caches, "the unsuppressed Python runs should reproduce bytecode caches")

        verify_fixed_workspace(development)
        self.assertFalse(any(path.exists() for path in caches))
        final = Path(tempfile.mkdtemp())/"final"
        export("final", final, solution_from=development/"autoresearch/solution.py")
        verify_fixed_workspace(final, "final", expected_solution=development/"autoresearch/solution.py")

        unexpected = development/"unexpected.py"
        unexpected.write_text("raise RuntimeError('must not be trusted')\n")
        with self.assertRaisesRegex(ValueError, "unexpected workspace file: unexpected.py"):
            verify_fixed_workspace(development)
        unexpected.unlink()

        symlink = development/"__pycache__/schemas.cpython-test.pyc"
        symlink.parent.mkdir()
        symlink.symlink_to(development/"schemas.py")
        with self.assertRaisesRegex(ValueError, "workspace symlink rejected"):
            verify_fixed_workspace(development)
        symlink.unlink(); symlink.parent.rmdir()

        fixed = development/"schemas.py"; fixed.chmod(0o644); fixed.write_text("tampered\n")
        with self.assertRaisesRegex(ValueError, "fixed workspace file changed: schemas.py"):
            verify_fixed_workspace(development)

    def test_external_make_export_commands(self):
        root = Path(tempfile.mkdtemp())/"exports"
        development = subprocess.run(["make", "export-development", f"EXPORT_ROOT={root}"], cwd=ROOT,
                                     capture_output=True, text=True)
        self.assertEqual(development.returncode, 0, development.stderr)
        solution = root/"development/autoresearch/solution.py"
        final = subprocess.run(["make", "export-final", f"EXPORT_ROOT={root}", f"SOLUTION_FROM={solution}"],
                               cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(final.returncode, 0, final.stderr)
        self.assertTrue((root/"final/data/v2/hidden_inputs.jsonl").is_file())

    def test_nonempty_source_destination_and_unreviewed_final_rejected(self):
        destination = Path(tempfile.mkdtemp()); (destination/"x").write_text("x")
        with self.assertRaises(ValueError): export("development", destination)
        with self.assertRaises(ValueError): export("development", ROOT/"nested")
        with self.assertRaisesRegex(ValueError, "requires --solution-from"):
            export("final", Path(tempfile.mkdtemp())/"final")


if __name__ == "__main__": unittest.main()
