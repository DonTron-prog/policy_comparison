import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from autoresearch.solution import (
    DEFAULT_API_VERSION, DEFAULT_MODEL_DEPLOYMENT, DEFAULT_PROJECT_ENDPOINT,
    _azure_client, execute, parse_response,
)

ROOT = Path(__file__).resolve().parents[1]
VALID = '{"impact_severity":"NONE","action_required":"NO ACTION"}'
SMOKE = '{"ok": true}'


class Response:
    def __init__(self, text): self.output_text = text


class Responses:
    def __init__(self, behavior): self.behavior = behavior; self.calls = []
    def create(self, **kwargs):
        self.calls.append(kwargs)
        value = self.behavior(len(self.calls), kwargs)
        if isinstance(value, Exception): raise value
        return Response(value)


class Client:
    def __init__(self, behavior): self.responses = Responses(behavior)


def normal(n, kwargs):
    return SMOKE if n == 1 else VALID


class SolutionTests(unittest.TestCase):
    def paths(self):
        d = Path(tempfile.mkdtemp())
        return d, d/"out.jsonl", d/"manifest.json", d/"cache"

    def run_solution(self, behavior=normal, **kwargs):
        d, out, manifest, cache = self.paths(); client = Client(behavior); factories = []
        factory = lambda *args: (factories.append(args) or client)
        result, code = execute(ROOT/"data/v2/validation.jsonl", out, manifest, cache,
                               DEFAULT_PROJECT_ENDPOINT, DEFAULT_MODEL_DEPLOYMENT,
                               DEFAULT_API_VERSION, client_factory=factory, **kwargs)
        return result, code, out, manifest, cache, client, factories

    def test_exact_parser(self):
        self.assertEqual(parse_response('{"impact_severity":"LOW","action_required":"REVIEW"}', "x").impact_severity, "LOW")
        for text in ('{"impact_severity":"LOW","action_required":"REVIEW","note":"x"}', '```json {} ```', '{"impact_severity":"LOW","action_required":"UPDATE"}'):
            with self.assertRaises(ValueError): parse_response(text, "x")

    def test_no_llm_complete_nonreportable(self):
        result, code, out, _, _, client, factories = self.run_solution(no_llm=True)
        self.assertEqual(code, 0); self.assertEqual(result.output_count, 16); self.assertFalse(result.reportable)
        self.assertEqual(result.debug_rows, 16); self.assertEqual(factories, [])
        self.assertEqual(len(client.responses.calls), 0); self.assertEqual(len(out.read_text().splitlines()), 16)

    def test_one_repair_and_no_override(self):
        def invalid_primary(n, kwargs):
            if n == 1: return SMOKE
            return VALID if len(kwargs["input"]) == 4 else "bad"
        result, code, *rest = self.run_solution(invalid_primary)
        self.assertEqual((code, result.primary_calls, result.repair_calls, result.repair_rows), (0, 16, 16, 16))
        result, code, *rest = self.run_solution()
        self.assertEqual((result.primary_calls, result.repair_calls, result.primary_rows), (16, 0, 16))
        self.assertEqual(len(rest[-2].responses.calls), 17)  # smoke plus logical calls

    def test_cache_run_still_makes_real_smoke_but_no_logical_call(self):
        d, out, manifest, cache = self.paths(); factories = []
        first = Client(normal)
        execute(ROOT/"data/v2/validation.jsonl", out, manifest, cache, "e", "d", "a",
                client_factory=lambda *args: (factories.append(args) or first))
        second = Client(lambda n, kwargs: SMOKE if n == 1 else RuntimeError("logical call forbidden"))
        result, code = execute(ROOT/"data/v2/validation.jsonl", out, manifest, cache, "e", "d", "a",
                               client_factory=lambda *args: (factories.append(args) or second))
        self.assertEqual((len(factories), len(second.responses.calls), result.cache_rows, code), (2, 1, 16, 0))
        self.assertEqual((result.primary_calls, result.repair_calls), (0, 0))
        self.assertTrue(result.preflight_success)

    def test_smoke_failure_on_cached_run_preserves_both_artifacts(self):
        d, out, manifest, cache = self.paths()
        execute(ROOT/"data/v2/validation.jsonl", out, manifest, cache, "e", "d", "a",
                client_factory=lambda *args: Client(normal))
        old_output = out.read_bytes(); old_manifest = manifest.read_bytes()
        with self.assertRaises(ValueError):
            execute(ROOT/"data/v2/validation.jsonl", out, manifest, cache, "e", "d", "a",
                    client_factory=lambda *args: Client(lambda n, kwargs: '{"ok": false}'))
        self.assertEqual(out.read_bytes(), old_output); self.assertEqual(manifest.read_bytes(), old_manifest)

    def test_strict_cache_schema_and_provenance(self):
        for mutation in (
            lambda x: x.pop("source"),
            lambda x: x.update(source="cache"),
            lambda x: x.update(extra=True),
        ):
            with self.subTest(mutation=mutation):
                d, out, manifest, cache = self.paths()
                execute(ROOT/"data/v2/validation.jsonl", out, manifest, cache, "e", "d", "a",
                        client_factory=lambda *args: Client(normal))
                path = next(cache.glob("*.json")); payload = json.loads(path.read_text()); mutation(payload)
                path.write_text(json.dumps(payload))
                result, _ = execute(ROOT/"data/v2/validation.jsonl", out, manifest, cache, "e", "d", "a",
                                    client_factory=lambda *args: Client(normal))
                self.assertEqual((result.cache_rows, result.primary_rows), (15, 1))

    def test_repair_includes_bounded_actual_response_and_missing_marker(self):
        malformed = "not-json-" + "x" * 5000
        def behavior(n, kwargs):
            if n == 1: return SMOKE
            if len(kwargs["input"]) == 2: return malformed
            return VALID
        result, _, *rest = self.run_solution(behavior)
        client = rest[-2]
        repair_call = client.responses.calls[2]
        content = repair_call["input"][2]["content"]
        self.assertTrue(content.startswith("not-json-")); self.assertTrue(content.endswith("[truncated]"))
        self.assertLess(len(content), len(malformed)); self.assertEqual(result.repair_rows, 16)

        def no_text(n, kwargs):
            if n == 1: return SMOKE
            if len(kwargs["input"]) == 2: return RuntimeError("network")
            return VALID
        _, _, *rest = self.run_solution(no_text)
        self.assertIn("No textual primary response available", rest[-2].responses.calls[2]["input"][2]["content"])

    def test_azure_client_uses_project_default_and_inference_version_only(self):
        project_calls = []; openai_calls = []
        class Project:
            def __init__(self, **kwargs): project_calls.append(kwargs)
            def get_openai_client(self, **kwargs): openai_calls.append(kwargs); return "client"
        azure = types.ModuleType("azure"); azure_ai = types.ModuleType("azure.ai")
        projects = types.ModuleType("azure.ai.projects"); projects.AIProjectClient = Project
        identity = types.ModuleType("azure.identity")
        credential = object(); identity.DefaultAzureCredential = lambda: credential
        modules = {"azure": azure, "azure.ai": azure_ai, "azure.ai.projects": projects, "azure.identity": identity}
        with patch.dict(sys.modules, modules):
            self.assertEqual(_azure_client("endpoint", "deployment", "inference-v"), "client")
        self.assertEqual(project_calls, [{"endpoint": "endpoint", "credential": credential}])
        self.assertEqual(openai_calls, [{"api_version": "inference-v"}])


if __name__ == "__main__": unittest.main()
