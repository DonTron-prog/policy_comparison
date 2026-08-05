#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
COMMON = (
    "README.md", "requirements.txt", "schemas.py", "evaluate_outputs.py", "score_autoresearch.py",
    "autoresearch/README.md", "autoresearch/program.md", "autoresearch/results.tsv",
    "autoresearch/solution.py", "data/v2/train.jsonl", "data/v2/validation.jsonl",
)
MODE_FILES = {"development": COMMON, "final": COMMON + ("data/v2/hidden_inputs.jsonl",)}
ARTIFACT_DIRS = ("autoresearch/outputs", "autoresearch/runs", "autoresearch/cache")
SOLUTION = "autoresearch/solution.py"


def export_readme(mode: str) -> str:
    input_command = "validation.jsonl" if mode == "development" else "hidden_inputs.jsonl"
    output_name = "validation" if mode == "development" else "hidden"
    scoring = """
This workspace contains no private scorer or gold. Return its predictions and manifest to the
trusted operator, who verifies them against the held development solution before aggregate scoring.
""" if mode == "final" else """
Inspect aggregate validation metrics (this does not append the trusted ledger):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 score_autoresearch.py --gold data/v2/validation.jsonl \\
  --predictions autoresearch/outputs/validation.jsonl \\
  --manifest autoresearch/runs/validation.manifest.json --json
```
"""
    return f"""# Policy Comparison AutoResearch {mode.title()} Workspace

This is an allowlisted {mode} export. Install dependencies before running it:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pip install -r requirements.txt
PYTHONDONTWRITEBYTECODE=1 python3 autoresearch/solution.py \\
  --input data/v2/{input_command} \\
  --output autoresearch/outputs/{output_name}.jsonl \\
  --manifest autoresearch/runs/{output_name}.manifest.json
```
{scoring}
Read `autoresearch/README.md` and `autoresearch/program.md` for the operating contract.
Mode bits are advisory, not a sandbox. Run this workspace in a container, VM, or distinct
unprivileged identity with only this export mounted. The trusted repository and private data
store must not be mounted or readable. In final mode the promoted solution is frozen.
"""


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def _trusted_bytes(relative: str, mode: str) -> bytes:
    if relative == "README.md":
        return export_readme(mode).encode("utf-8")
    source = ROOT / relative
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"allowlisted source is missing or a symlink: {relative}")
    return source.read_bytes()


def _ordinary_bytecode_cache(relative: str, expected_paths: set[str]) -> bool:
    """Recognize only PEP 3147-style caches for allowlisted Python modules."""
    path = PurePosixPath(relative)
    if len(path.parts) < 2 or path.parent.name != "__pycache__" or path.suffix != ".pyc":
        return False
    source_directory = path.parent.parent
    source_stems = {
        PurePosixPath(source).stem
        for source in expected_paths
        if PurePosixPath(source).suffix == ".py" and PurePosixPath(source).parent == source_directory
    }
    return any(path.name.startswith(stem + ".") for stem in source_stems)


def verify_fixed_workspace(
    workspace: Path,
    mode: str = "development",
    *,
    expected_solution: Path | None = None,
    expected_solution_sha256: str | None = None,
) -> dict:
    """Verify an export against trusted files and an operator-held final solution.

    The development solution remains editable. Final verification requires exactly one operator-held
    solution path or SHA-256 and checks both the frozen bytes and their manifest record.
    """
    if mode not in MODE_FILES:
        raise ValueError(f"unknown workspace mode: {mode}")
    if mode == "development" and (expected_solution is not None or expected_solution_sha256 is not None):
        raise ValueError("development verification does not accept an expected solution")
    if mode == "final" and (expected_solution is None) == (expected_solution_sha256 is None):
        raise ValueError("final verification requires exactly one expected solution path or SHA-256")
    final_solution_hash = None
    if expected_solution is not None:
        if expected_solution.is_symlink() or not expected_solution.is_file():
            raise ValueError("expected solution is missing or a symlink")
        final_solution_hash = sha(expected_solution)
    elif expected_solution_sha256 is not None:
        final_solution_hash = expected_solution_sha256.lower()
        if len(final_solution_hash) != 64 or any(c not in "0123456789abcdef" for c in final_solution_hash):
            raise ValueError("expected solution SHA-256 is invalid")

    workspace = workspace.resolve()
    manifest_path = workspace / "workspace-manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("workspace manifest is missing or a symlink")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if set(manifest) != {"export_version", "mode", "files", "artifact_directories", "only_writable_source"}:
        raise ValueError("workspace manifest fields invalid")
    if manifest["export_version"] != "policy-impact-workspace/v2" or manifest["mode"] != mode:
        raise ValueError("workspace manifest identity mismatch")
    expected_paths = set(MODE_FILES[mode])
    records = manifest["files"]
    if (not isinstance(records, list) or len(records) != len(expected_paths)
            or {item.get("path") for item in records if isinstance(item, dict)} != expected_paths):
        raise ValueError("workspace manifest allowlist mismatch")
    by_path = {item["path"]: item for item in records}
    for relative in MODE_FILES[mode]:
        target = workspace / relative
        if target.is_symlink() or not target.is_file():
            raise ValueError(f"workspace file is missing or a symlink: {relative}")
        expected_writable = mode == "development" and relative == SOLUTION
        expected_record_hash = (
            final_solution_hash if mode == "final" and relative == SOLUTION
            else sha_bytes(_trusted_bytes(relative, mode))
        )
        if by_path[relative] != {"path": relative, "sha256": expected_record_hash, "writable": expected_writable}:
            raise ValueError(f"workspace manifest record mismatch: {relative}")
        if relative != SOLUTION or mode == "final":
            if sha(target) != expected_record_hash:
                raise ValueError(f"fixed workspace file changed: {relative}")
    if manifest["artifact_directories"] != list(ARTIFACT_DIRS):
        raise ValueError("artifact directory declaration mismatch")
    expected_editable = SOLUTION if mode == "development" else None
    if manifest["only_writable_source"] != expected_editable:
        raise ValueError("writable source declaration mismatch")
    allowed_files = expected_paths | {"workspace-manifest.json"}
    paths = list(workspace.rglob("*"))
    # Reject every symlink before cleanup so cache-shaped symlinks are never followed or removed.
    for path in paths:
        if path.is_symlink():
            relative = path.relative_to(workspace).as_posix()
            raise ValueError(f"workspace symlink rejected: {relative}")
    bytecode_caches = []
    for path in paths:
        relative = path.relative_to(workspace).as_posix()
        in_artifacts = any(relative == root or relative.startswith(root + "/") for root in ARTIFACT_DIRS)
        if path.is_file() and relative not in allowed_files and not in_artifacts:
            if _ordinary_bytecode_cache(relative, expected_paths):
                bytecode_caches.append(path)
            else:
                raise ValueError(f"unexpected workspace file: {relative}")
    # Bytecode is untrusted runtime residue. Remove it rather than reading, importing, or promoting it.
    for path in bytecode_caches:
        path.unlink()
    for directory in {path.parent for path in bytecode_caches}:
        try:
            directory.rmdir()
        except OSError:
            pass
    return manifest


def _promoted_solution(solution_from: Path) -> bytes:
    solution_from = solution_from.resolve()
    if solution_from.name != "solution.py" or solution_from.parent.name != "autoresearch":
        raise ValueError("--solution-from must name a development workspace autoresearch/solution.py")
    workspace = solution_from.parents[1]
    verify_fixed_workspace(workspace, "development")
    if solution_from.is_symlink() or not solution_from.is_file():
        raise ValueError("promoted solution is missing or a symlink")
    return solution_from.read_bytes()


def export(
    mode: str, destination: Path, force: bool = False,
    solution_from: Path | None = None,
) -> dict:
    source = ROOT.resolve(); destination = destination.resolve()
    if destination == source or source in destination.parents:
        raise ValueError("destination must be outside the source repository")
    if mode == "development" and solution_from is not None:
        raise ValueError("--solution-from is only valid for final export")
    promoted = None
    if mode == "final":
        if solution_from is None:
            raise ValueError("final export requires --solution-from after operator review")
        # Verify before touching an existing final destination.
        promoted = _promoted_solution(solution_from)
    if destination.exists() and any(destination.iterdir()):
        if not force: raise ValueError("destination is nonempty (use --force)")
        shutil.rmtree(destination)
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    for relative in MODE_FILES[mode]:
        data = promoted if relative == SOLUTION and promoted is not None else _trusted_bytes(relative, mode)
        target = destination / relative; target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        writable = mode == "development" and relative == SOLUTION
        target.chmod(0o644 if writable else 0o444)
        # The final record attests to the promoted bytes; development records trusted baseline bytes.
        records.append({"path": relative, "sha256": sha(target), "writable": writable})
    for relative in ARTIFACT_DIRS:
        target = destination / relative; target.mkdir(parents=True, exist_ok=True); target.chmod(0o755)
    manifest = {
        "export_version": "policy-impact-workspace/v2", "mode": mode, "files": records,
        "artifact_directories": list(ARTIFACT_DIRS),
        "only_writable_source": SOLUTION if mode == "development" else None,
    }
    manifest_path = destination / "workspace-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest_path.chmod(0o444)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an externally isolated allowlisted autoresearch workspace")
    parser.add_argument("--mode", choices=sorted(MODE_FILES), required=True)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--solution-from", type=Path,
                        help="reviewed development workspace autoresearch/solution.py (required for final)")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        manifest = export(args.mode, args.destination, args.force, args.solution_from)
    except Exception as exc:
        print(f"export rejected: {exc}", file=sys.stderr); return 2
    print(f"exported {args.mode}: {len(manifest['files'])} files to {args.destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
