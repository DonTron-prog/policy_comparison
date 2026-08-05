import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.validate_dataset import validate_private, validate_public

ROOT = Path(__file__).resolve().parents[1]


class DatasetValidatorTests(unittest.TestCase):
    def test_public_validates(self):
        rows = validate_public(ROOT / "data/v2")
        self.assertEqual(len(rows["hidden_inputs.jsonl"]), 16)

    def test_hidden_label_or_digest_change_rejected(self):
        target = Path(tempfile.mkdtemp()) / "v2"; shutil.copytree(ROOT/"data/v2", target)
        rows = [json.loads(x) for x in (target/"hidden_inputs.jsonl").read_text().splitlines()]
        rows[0]["gold"] = {"impact_severity":"NONE"}
        (target/"hidden_inputs.jsonl").write_text("".join(json.dumps(x)+"\n" for x in rows))
        with self.assertRaises(ValueError): validate_public(target)

    def test_manifest_version_tampering_rejected(self):
        for field in ("dataset_version", "transformation_version"):
            target = Path(tempfile.mkdtemp()) / "v2"; shutil.copytree(ROOT/"data/v2", target)
            manifest = json.loads((target/"manifest.json").read_text()); manifest[field] = "wrong"
            (target/"manifest.json").write_text(json.dumps(manifest))
            with self.subTest(field=field):
                with self.assertRaises(ValueError): validate_public(target)

    def test_unexpected_public_file_rejected(self):
        target = Path(tempfile.mkdtemp()) / "v2"; shutil.copytree(ROOT/"data/v2", target)
        (target/"hidden_gold.jsonl").write_text("secret")
        with self.assertRaises(ValueError): validate_public(target)

    def test_private_path_with_git_ancestor_rejected_but_sibling_allowed(self):
        public_rows = validate_public(ROOT / "data/v2")
        ancestor = Path(tempfile.mkdtemp())
        (ancestor / ".git").mkdir()
        selected = ancestor / "private-store/data/v2"
        selected.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "ancestors.*outside Git"):
            validate_private(ROOT / "data/v2", selected, public_rows)

        separate_root = Path(tempfile.mkdtemp())
        (separate_root / "unrelated-repository/.git").mkdir(parents=True)
        selected = separate_root / "private-store/data/v2"
        selected.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "private path set mismatch"):
            validate_private(ROOT / "data/v2", selected, public_rows)


if __name__ == "__main__": unittest.main()
