from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


DEFAULT_PROJECT_ENDPOINT = "https://aifnd-smartrtr-zk576cntxhzjs.services.ai.azure.com/api/projects/smartrtr"
DEFAULT_MODEL_DEPLOYMENT = "gpt-4o-1"

# When replacing the deterministic baseline with LLM calls, use Azure AI Foundry:
#
# import os
# from azure.ai.projects import AIProjectClient
# from azure.identity import DefaultAzureCredential
#
# project_endpoint = os.environ.get("PROJECT_ENDPOINT", DEFAULT_PROJECT_ENDPOINT)
# model_deployment = os.environ.get("MODEL_DEPLOYMENT", DEFAULT_MODEL_DEPLOYMENT)
# client = AIProjectClient(endpoint=project_endpoint, credential=DefaultAzureCredential())
# openai_client = client.get_openai_client()
# response = openai_client.responses.create(model=model_deployment, input=prompt)


SEVERITY_ACTION = {
    "NONE": "NO ACTION",
    "LOW": "REVIEW",
    "MEDIUM": "REVIEW",
    "HIGH": "UPDATE",
}

DOMAIN_KEYWORDS = {
    "retention": ["retention", "retain", "disposal", "records", "recordkeeping"],
    "breach": ["breach", "incident", "notification", "cyber incident"],
    "vendor": ["vendor", "third party", "service provider", "contractor", "sharing"],
    "biometric": ["biometric", "face", "fingerprint", "voiceprint"],
    "ai": ["artificial intelligence", " ai ", "automated decision", "algorithm", "model"],
    "access": ["access control", "identity", "authentication", "credential", "privileged"],
    "logging": ["audit", "logging", "monitoring", "log"],
    "notice": ["privacy notice", "consent", "disclosure", "privacy"],
    "incident": ["incident response", "cybersecurity", "security incident"],
    "minimization": ["minimization", "collection", "personal information", "privacy"],
}

CONFLICT_HINTS = [
    "may be kept indefinitely",
    "without privacy office approval",
    "wait up to 30 calendar days",
    "notice is optional",
    "reuse shared data",
    "without notice",
    "retained for product improvement",
    "no standalone notice is required",
    "without committee review",
    "human review is optional",
    "standing administrator access",
    "shared team accounts are allowed",
    "disable audit logging",
    "retained for 30 days",
    "deleted after closure",
    "only after technical remediation",
    "all future product changes",
    "bundled with account creation",
    "future analytics",
    "indefinitely",
]

GAP_HINTS = [
    "does not specify",
    "timing",
    "operational threshold",
    "consult the control owner",
]


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.lower()).strip()


def infer_domain_from_regulation(regulation: dict[str, Any]) -> str:
    text = normalize_text(f"{regulation.get('title', '')} {regulation.get('abstract', '')}")
    for domain, keywords in DOMAIN_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            return domain
    return "notice"


def infer_policy_domain(policy: dict[str, Any]) -> str | None:
    text = normalize_text(" ".join(policy.get("domain_tags", [])) + " " + policy.get("title", ""))
    for domain, keywords in DOMAIN_KEYWORDS.items():
        if domain in text or any(keyword.strip() in text for keyword in keywords):
            return domain
    return None


def predict(row: dict[str, Any]) -> dict[str, str]:
    policy = row["policy"]
    regulation = row["regulation"]
    policy_text = normalize_text(policy["full_text"])
    regulation_domain = infer_domain_from_regulation(regulation)
    policy_domain = infer_policy_domain(policy)

    if policy_domain != regulation_domain:
        severity = "NONE"
    elif any(hint in policy_text for hint in CONFLICT_HINTS):
        severity = "HIGH"
    elif any(hint in policy_text for hint in GAP_HINTS):
        severity = "MEDIUM"
    else:
        severity = "LOW"

    action = SEVERITY_ACTION[severity]
    if severity == "MEDIUM" and regulation_domain in {"breach", "biometric", "ai"}:
        action = "UPDATE"

    return {
        "example_id": row["example_id"],
        "impact_severity": severity,
        "action_required": action,
    }


def run(input_path: Path, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with input_path.open("r", encoding="utf-8") as source, output_path.open("w", encoding="utf-8") as target:
        for line in source:
            if not line.strip():
                continue
            row = json.loads(line)
            target.write(json.dumps(predict(row), sort_keys=True) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate policy impact predictions.")
    parser.add_argument("--input", required=True, type=Path, help="Input JSONL examples.")
    parser.add_argument("--output", required=True, type=Path, help="Output JSONL predictions.")
    args = parser.parse_args()
    run(args.input, args.output)


if __name__ == "__main__":
    main()
