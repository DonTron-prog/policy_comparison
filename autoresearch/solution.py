#!/usr/bin/env python3
"""Sole agent-editable v2 prediction implementation."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

# Allow execution from an isolated workspace without installation.
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from schemas import (  # noqa: E402
    DatasetExample, InputExample, PAIR, Prediction, RunManifest, SCHEMA_VERSION,
    SCORE_VERSION, canonical_json, canonical_records_hash, load_jsonl, strip_gold,
)

DEFAULT_PROJECT_ENDPOINT = "https://aifnd-smartrtr-zk576cntxhzjs.services.ai.azure.com/api/projects/smartrtr"
DEFAULT_MODEL_DEPLOYMENT = "gpt-4o-1"
DEFAULT_API_VERSION = "2025-03-01-preview"
PROMPT_VERSION = "policy-impact-prompt/v2"

SYSTEM_PROMPT = """You are a regulatory-policy impact classifier. Compare only the supplied regulation and policy text. First determine applicability, then whether the policy already conforms, omits a material required control, or directly conflicts. Return JSON only, with exactly two keys: impact_severity and action_required.
Rubric (the only valid pairs):
NONE / NO ACTION: regulation is not applicable to the policy owner or activity.
LOW / REVIEW: applicable and substantively aligned; verify implementation.
MEDIUM / UPDATE: applicable but a material required control is missing or incomplete.
HIGH / UPDATE: policy expressly conflicts with or permits conduct forbidden by the regulation.
Do not infer obligations or facts absent from the supplied text."""
REPAIR_PROMPT = """Your prior response was invalid. Return one JSON object only, with exactly impact_severity and action_required. Allowed pairs are NONE/NO ACTION, LOW/REVIEW, MEDIUM/UPDATE, HIGH/UPDATE. No markdown or explanation."""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _inputs(path: Path, limit: int | None) -> list[InputExample]:
    try:
        rows = load_jsonl(path, InputExample)
    except ValueError:
        rows = [strip_gold(row) for row in load_jsonl(path, DatasetExample)]
    if limit is not None:
        if limit < 1: raise ValueError("--limit must be positive")
        rows = rows[:limit]
    ids = [row.example_id for row in rows]
    if len(ids) != len(set(ids)): raise ValueError("duplicate input example_id")
    return rows


def request_text(row: InputExample) -> str:
    return "Classify this canonical input:\n" + canonical_json(row)


def parse_response(text: str, example_id: str) -> Prediction:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("response is not JSON") from exc
    if not isinstance(payload, dict) or set(payload) != {"impact_severity", "action_required"}:
        raise ValueError("response must have exactly the two canonical fields")
    return Prediction(example_id=example_id, **payload)


def _response_text(response: Any) -> str:
    text = getattr(response, "output_text", None)
    if isinstance(text, str) and text.strip(): return text
    try:
        text = response.choices[0].message.content
    except Exception as exc:
        raise ValueError("Azure response has no textual output") from exc
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Azure response has no textual output")
    return text


def _cache_key(row: InputExample, endpoint: str, deployment: str, api_version: str) -> str:
    identity = {
        "schema_version": SCHEMA_VERSION, "score_version": SCORE_VERSION,
        "prompt_version": PROMPT_VERSION, "system_prompt": SYSTEM_PROMPT,
        "repair_prompt": REPAIR_PROMPT, "request": request_text(row),
        "endpoint": endpoint, "deployment": deployment, "api_version": api_version,
    }
    return hashlib.sha256(canonical_json(identity).encode()).hexdigest()


def _atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text); handle.flush(); os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)


def _azure_client(endpoint: str, deployment: str, api_version: str) -> Any:
    # The Project service and OpenAI inference service have different API versions.
    # Lazy imports keep offline validation and --no-llm usable without Azure packages.
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential
    project = AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential())
    return project.get_openai_client(api_version=api_version)


def _call(client: Any, deployment: str, messages: list[dict[str, str]]) -> str:
    response = client.responses.create(
        model=deployment,
        input=messages,
        temperature=0,
        text={"format": {"type": "json_object"}},
    )
    return _response_text(response)


def _smoke(client: Any, deployment: str) -> None:
    """Make one uncached inference call; it is not a logical row call."""
    text = _call(client, deployment, [
        {"role": "system", "content": "Return JSON only."},
        {"role": "user", "content": 'Return exactly this JSON object: {"ok": true}'},
    ])
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("Responses smoke response is not JSON") from exc
    if (not isinstance(payload, dict) or set(payload) != {"ok"}
            or type(payload["ok"]) is not bool or payload["ok"] is not True):
        raise ValueError('Responses smoke response must be exactly {"ok": true}')


def _cache_prediction(path: Path, key: str, example_id: str) -> Prediction:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) != {"cache_key", "prediction", "source"}:
        raise ValueError("cache fields invalid")
    if type(payload["cache_key"]) is not str or payload["cache_key"] != key:
        raise ValueError("cache identity mismatch")
    if payload["source"] not in ("primary", "repair"):
        raise ValueError("cache provenance invalid")
    prediction = Prediction.model_validate(payload["prediction"])
    if prediction.example_id != example_id:
        raise ValueError("cache example mismatch")
    return prediction


def _repair_content(text: str | None, failure: Exception) -> str:
    if text is None:
        return f"[No textual primary response available: {type(failure).__name__}]"
    # Bound untrusted model output before putting it back into a request.
    limit = 4096
    return text if len(text) <= limit else text[:limit] + "\n[truncated]"


def execute(
    input_path: Path, output_path: Path, manifest_path: Path, cache_dir: Path,
    endpoint: str, deployment: str, api_version: str, *, no_cache: bool = False,
    no_llm: bool = False, limit: int | None = None,
    client_factory: Callable[[str, str, str], Any] = _azure_client,
) -> tuple[RunManifest, int]:
    started = utcnow(); run_id = str(uuid.uuid4()); rows = _inputs(input_path, limit)
    client = None; preflight_success = False
    if not no_llm:
        # Client construction plus a real, uncached Responses call happen before cache
        # inspection and publication. Smoke traffic is intentionally excluded from the
        # logical per-row primary_calls and repair_calls counters.
        client = client_factory(endpoint, deployment, api_version)
        _smoke(client, deployment)
        preflight_success = True
    predictions: list[Prediction] = []
    provenance = []; errors = []
    counts = {"primary_calls": 0, "repair_calls": 0, "primary_rows": 0, "repair_rows": 0,
              "cache_rows": 0, "fallback_rows": 0, "debug_rows": 0}
    cache_dir.mkdir(parents=True, exist_ok=True)
    for row in rows:
        key = _cache_key(row, endpoint, deployment, api_version)
        prediction = None; source = "debug" if no_llm else "fallback"; error = None
        cache_path = cache_dir / f"{key}.json"
        if no_llm:
            prediction = Prediction(example_id=row.example_id, impact_severity="NONE", action_required="NO ACTION")
            counts["debug_rows"] += 1
        elif not no_cache and cache_path.is_file():
            try:
                prediction = _cache_prediction(cache_path, key, row.example_id)
                source = "cache"; counts["cache_rows"] += 1
            except Exception as exc:
                error = f"ignored invalid cache: {type(exc).__name__}"
        if prediction is None:
            messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": request_text(row)}]
            counts["primary_calls"] += 1
            primary_text = None
            try:
                primary_text = _call(client, deployment, messages)
                prediction = parse_response(primary_text, row.example_id)
                source = "primary"; counts["primary_rows"] += 1
            except Exception as first:
                counts["repair_calls"] += 1
                try:
                    repair = messages + [{"role": "assistant", "content": _repair_content(primary_text, first)}, {"role": "user", "content": REPAIR_PROMPT}]
                    prediction = parse_response(_call(client, deployment, repair), row.example_id)
                    source = "repair"; counts["repair_rows"] += 1
                    error = f"primary invalid: {type(first).__name__}"
                except Exception as second:
                    prediction = Prediction(example_id=row.example_id, impact_severity="NONE", action_required="NO ACTION")
                    source = "fallback"; counts["fallback_rows"] += 1
                    error = f"primary/repair failed: {type(first).__name__}/{type(second).__name__}"
                    errors.append(f"{row.example_id}: {error}")
            if source in ("primary", "repair") and not no_cache:
                _atomic_text(cache_path, canonical_json({"cache_key": key, "prediction": prediction.model_dump(mode="json"), "source": source}) + "\n")
        predictions.append(prediction)
        provenance.append({"example_id": row.example_id, "source": source, "cache_key": key if source == "cache" else None, "error": error})
    derived = counts["primary_rows"] + counts["repair_rows"] + counts["cache_rows"]
    required = math.ceil(0.95 * len(rows)); reportable = not no_llm and derived >= required
    prediction_text = "".join(canonical_json(item) + "\n" for item in predictions)
    manifest_data = {
        "schema_version": SCHEMA_VERSION, "score_version": SCORE_VERSION, "prompt_version": PROMPT_VERSION,
        "run_id": run_id, "started_at": started, "completed_at": utcnow(), "status": "completed",
        "mode": "no-llm" if no_llm else "llm", "input_path": str(input_path), "output_path": str(output_path),
        "input_hash": canonical_records_hash(rows), "output_hash": canonical_records_hash(predictions),
        "input_count": len(rows), "output_count": len(predictions), "input_ids": [x.example_id for x in rows],
        "output_ids": [x.example_id for x in predictions], "endpoint": endpoint, "deployment": deployment,
        "api_version": api_version, "preflight_success": preflight_success, "cache_enabled": not no_cache,
        **counts, "llm_derived_rows": derived, "llm_derived_fraction": derived / len(rows),
        "reportable": reportable,
        "reportability_reason": "reportable" if reportable else ("debug --no-llm run" if no_llm else f"{derived}/{len(rows)} LLM-derived; need {required}"),
        "rows": provenance, "errors": errors,
    }
    manifest = RunManifest.model_validate(manifest_data)
    # Each file is atomic; scorer cross-hashes the pair and rejects interrupted/mismatched pairs.
    _atomic_text(output_path, prediction_text)
    _atomic_text(manifest_path, json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n")
    return manifest, (0 if no_llm or reportable else 3)


def main() -> int:
    parser = argparse.ArgumentParser(description="Azure AI Foundry v2 policy-impact baseline")
    parser.add_argument("--input", required=True, type=Path); parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path); parser.add_argument("--cache-dir", type=Path, default=Path("autoresearch/cache"))
    parser.add_argument("--no-cache", action="store_true"); parser.add_argument("--limit", type=int)
    parser.add_argument("--endpoint", default=os.getenv("AZURE_AI_PROJECT_ENDPOINT", DEFAULT_PROJECT_ENDPOINT))
    parser.add_argument("--deployment", default=os.getenv("AZURE_AI_MODEL_DEPLOYMENT", DEFAULT_MODEL_DEPLOYMENT))
    parser.add_argument("--api-version", default=os.getenv("AZURE_AI_API_VERSION", DEFAULT_API_VERSION))
    parser.add_argument("--no-llm", action="store_true", help="debug only; output is explicitly nonreportable")
    args = parser.parse_args()
    try:
        manifest, code = execute(args.input, args.output, args.manifest, args.cache_dir, args.endpoint, args.deployment, args.api_version,
                                 no_cache=args.no_cache, no_llm=args.no_llm, limit=args.limit)
        print(f"run_id={manifest.run_id} rows={manifest.output_count} reportable={str(manifest.reportable).lower()} reason={manifest.reportability_reason}")
        return code
    except Exception as exc:
        print(f"run failed before atomic publication: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
