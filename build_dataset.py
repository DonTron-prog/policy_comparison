from __future__ import annotations

import argparse
import hashlib
import html
import json
import random
import re
import textwrap
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from schemas import DatasetExample


QUERY_TERMS = [
    "privacy",
    "data security",
    "cybersecurity",
    "artificial intelligence",
    "biometric",
    "breach notification",
    "data retention",
]

ROOT = Path(__file__).resolve().parent
RAW_PATH = ROOT / "data" / "raw" / "federal_register_updates.json"
POLICY_PATH = ROOT / "data" / "policies" / "synthetic_policies.json"
DATASET_DIR = ROOT / "data" / "dataset"
ALL_PATH = DATASET_DIR / "all_examples.jsonl"


DOMAIN_KEYWORDS = {
    "retention": ["retention", "retain", "disposal", "records", "recordkeeping"],
    "breach": ["breach", "incident", "notification", "cyber incident"],
    "vendor": ["vendor", "third party", "service provider", "contractor", "sharing"],
    "biometric": ["biometric", "face", "fingerprint", "voiceprint"],
    "ai": ["artificial intelligence", " ai ", "automated decision", "algorithm"],
    "access": ["access control", "identity", "authentication", "credential"],
    "logging": ["audit", "logging", "monitoring", "log"],
    "notice": ["privacy notice", "consent", "disclosure", "privacy"],
    "incident": ["incident response", "cybersecurity", "security incident"],
    "minimization": ["minimization", "collection", "personal information", "privacy"],
}


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    value = html.unescape(value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def fetch_federal_register_records(per_query: int = 12, limit: int = 35) -> list[dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    fields = [
        "abstract",
        "agencies",
        "document_number",
        "html_url",
        "publication_date",
        "title",
        "type",
    ]
    for term in QUERY_TERMS:
        params = {
            "conditions[term]": term,
            "per_page": str(per_query),
            "order": "newest",
            "fields[]": fields,
        }
        encoded = urllib.parse.urlencode(params, doseq=True)
        url = f"https://www.federalregister.gov/api/v1/documents.json?{encoded}"
        with urllib.request.urlopen(url, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
        for item in payload.get("results", []):
            title = clean_text(item.get("title"))
            abstract = clean_text(item.get("abstract"))
            if not title or len(abstract) < 40:
                continue
            agency_names = [
                clean_text(agency.get("name"))
                for agency in item.get("agencies", [])
                if clean_text(agency.get("name"))
            ]
            document_number = clean_text(item.get("document_number"))
            regulation_id = f"FR-{document_number}" if document_number else f"FR-{len(records) + 1:05d}"
            document_type = clean_text(item.get("type")) or "Unknown"
            agency_text = ", ".join(agency_names) if agency_names else "Unknown"
            regulation_text = (
                f"Title: {title}\n"
                f"Agency: {agency_text}\n"
                f"Type: {document_type}\n"
                f"Summary: {abstract}"
            )
            records[regulation_id] = {
                "regulation_id": regulation_id,
                "title": title,
                "abstract": abstract,
                "publication_date": clean_text(item.get("publication_date")),
                "agency_names": agency_names,
                "document_type": document_type,
                "html_url": item.get("html_url"),
                "source": "federal_register",
                "regulation_text": regulation_text,
            }
            if len(records) >= limit:
                return list(records.values())
    return list(records.values())


def paragraph(*parts: str) -> str:
    return "\n\n".join(textwrap.fill(part.strip(), width=100) for part in parts)


CONTROL_ADMINISTRATION_TEXT = (
    "The control owner maintains implementation evidence, exception records, training notes, and review "
    "results for audit readiness. Exceptions must identify the affected system, data categories, business "
    "justification, compensating safeguards, expiration date, and approving leader. Material changes to "
    "products, vendors, data flows, or legal obligations trigger an out-of-cycle review. Employees receive "
    "role-appropriate guidance, control metrics are reviewed by management, and unresolved risks are tracked "
    "until closure."
)


GAP_COMPLETIONS = {
    "retention": (
        "The policy assigns owners and requires retention schedules. It omits the service-level target for "
        "turning a new legal trigger into disposal jobs, backup expiry, customer disclosures, and processor "
        "instructions."
    ),
    "breach": (
        "The policy identifies the escalation team and case file expectations. The external notice clock, "
        "regulator routing, and customer-message approval sequence are handled through ad hoc legal direction."
    ),
    "vendor": (
        "The policy requires vendor review before sharing data. Independent-use limits, subprocessor change "
        "notice, and post-termination verification are delegated to individual contract negotiations."
    ),
    "biometric": (
        "The policy treats biometric templates as sensitive data. Standalone notice records, renewal of "
        "permission, and destruction evidence after purpose expiry are only partially covered."
    ),
    "ai": (
        "The policy requires registration of high-impact systems. The review package omits deployment-stage "
        "evidence, user appeal records, and several change-management thresholds."
    ),
    "access": (
        "The policy states least-privilege expectations. Review sampling, emergency access evidence, and "
        "approval traceability are maintained in local procedures rather than the central policy."
    ),
    "logging": (
        "The policy lists events that should be logged. Coverage validation, retention exceptions, and "
        "escalation thresholds for missing telemetry are not fully specified in the central control text."
    ),
    "notice": (
        "The policy describes notice and consent responsibilities. Jurisdiction-specific timing, notice "
        "versioning, and withdrawal evidence requirements are deferred to product guidance."
    ),
    "incident": (
        "The policy describes incident coordination. Materiality review, contract notice, regulator notice, "
        "and executive escalation checkpoints are not all captured in the main procedure."
    ),
    "minimization": (
        "The policy requires purpose statements and field reviews. Approval thresholds, analytics exceptions, "
        "and deprecation deadlines are partly delegated to implementation playbooks."
    ),
}


GENERIC_TITLES = [
    "Enterprise Control Standard",
    "Information Governance Procedure",
    "Operational Risk Control",
    "Data Handling Standard",
    "Compliance Operating Procedure",
    "Control Owner Playbook",
    "Governance and Assurance Standard",
]


def make_policy(
    policy_id: str,
    title: str,
    owner: str,
    domain_tags: list[str],
    last_reviewed: str,
    variant_type: str,
    body: str,
) -> dict[str, Any]:
    full_text = paragraph(body, CONTROL_ADMINISTRATION_TEXT)
    return {
        "policy_id": f"{policy_id}-{variant_type.upper()}",
        "base_policy_id": policy_id,
        "variant_type": variant_type,
        "title": f"{title} ({variant_type})",
        "owner": owner,
        "domain_tags": domain_tags,
        "last_reviewed": last_reviewed,
        "full_text": full_text,
    }


def make_visible_policy(policy: dict[str, Any], example_id: str) -> dict[str, Any]:
    stable_source = f"{example_id}:{policy['policy_id']}"
    opaque_id = hashlib.sha256(stable_source.encode("utf-8")).hexdigest()[:12].upper()
    title_index = int(hashlib.sha256(f"title:{stable_source}".encode("utf-8")).hexdigest(), 16) % len(GENERIC_TITLES)
    return {
        "policy_id": f"POL-{opaque_id}",
        "title": f"{GENERIC_TITLES[title_index]} {opaque_id[:4]}",
        "owner": policy["owner"],
        "domain_tags": ["governance", "controls"],
        "last_reviewed": policy["last_reviewed"],
        "full_text": policy["full_text"],
    }


def make_visible_policy_catalog(policies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    visible: list[dict[str, Any]] = []
    for index, policy in enumerate(policies, start=1):
        visible.append(
            {
                "policy_id": f"POL-CATALOG-{index:04d}",
                "title": f"{GENERIC_TITLES[(index - 1) % len(GENERIC_TITLES)]} {index:04d}",
                "owner": policy["owner"],
                "domain_tags": ["governance", "controls"],
                "last_reviewed": policy["last_reviewed"],
                "full_text": policy["full_text"],
            }
        )
    return visible


def create_synthetic_policies() -> list[dict[str, Any]]:
    specs = [
        (
            "POL-RETENTION-001",
            "Customer Data Retention Policy",
            "Privacy Office",
            ["privacy", "retention", "records"],
            "2026-02-12",
            "retention",
            "Customer personal data is retained only for documented business, legal, security, or customer-support purposes. Each system owner maintains a retention schedule that names the data category, collection purpose, retention period, disposal trigger, and accountable approver. Privacy reviews verify that new products collect only approved categories and that retention periods are disclosed in the customer-facing notice before launch.",
            "Records are reviewed quarterly, and expired data is deleted or irreversibly de-identified within 30 days unless Legal places a documented hold. Backups follow the same schedule through rolling expiration. Exceptions require Privacy Office approval, a risk rationale, and a compensating control. Data inventories must show where customer data is stored, which teams can access it, and which processors receive it.",
            "Customer records are useful for analytics and can remain available after account closure until the analytics team decides they no longer have business value. Product teams can lengthen retention windows on their own when future use is plausible. Disposal is performed only when storage systems need capacity or when a customer submits a verified deletion request that Legal approves.",
        ),
        (
            "POL-BREACH-001",
            "Breach Notification Policy",
            "Security Incident Response",
            ["privacy", "breach", "incident-response"],
            "2026-01-20",
            "breach",
            "Security and privacy incidents are triaged within 24 hours of discovery by the incident commander, privacy counsel, and the affected system owner. The team determines whether personal data, regulated data, or customer commitments are implicated, preserves evidence, and records the decision in the incident case file. Potentially reportable breaches are escalated to Legal and Privacy immediately.",
            "When notice is legally required, external notifications are drafted and approved in time to meet the strictest applicable deadline, including a 72-hour target for regulators unless counsel documents a shorter or longer controlling requirement. Customer notices describe the incident, affected data, mitigation steps, and contact channel. Post-incident reviews assign corrective actions and owners.",
            "The response team may wait up to 30 calendar days before notifying regulators so that root cause analysis can be completed. Customer notice is optional when the company believes remediation is underway. Incident files should avoid preliminary details until the final report has been approved by executive leadership.",
        ),
        (
            "POL-VENDOR-001",
            "Vendor Data Sharing Policy",
            "Third Party Risk",
            ["privacy", "vendors", "data-sharing"],
            "2026-03-04",
            "vendor",
            "Business owners must complete a privacy and security review before sharing customer, employee, or prospect data with a vendor. The review records the purpose of sharing, categories of data, processing locations, subprocessors, retention commitments, and whether the vendor uses data for independent purposes. High-risk vendors require Security, Privacy, and Legal approval before contract signature.",
            "Contracts must require confidentiality, purpose limitation, appropriate safeguards, breach cooperation, deletion or return at termination, audit rights, and flow-down terms for subprocessors. Vendors may not use company data to train models, enrich profiles, or market to individuals unless the approved use case and notice language expressly allow it. Annual reassessment is required for critical vendors.",
            "Approved vendors may reuse shared data to improve their own services unless the business owner opts out in the order form. Subprocessors can be added without notice when the vendor states that its program is certified. Deletion at termination is handled through the vendor's standard retention practices without separate verification.",
        ),
        (
            "POL-BIOMETRIC-001",
            "Biometric Data Handling Policy",
            "Privacy Engineering",
            ["privacy", "biometric", "sensitive-data"],
            "2026-01-08",
            "biometric",
            "Biometric identifiers and biometric templates are treated as sensitive personal data. Collection requires Privacy Office approval, a documented necessity analysis, and a user-facing notice that describes the biometric data collected, the purpose, retention period, sharing recipients, and available alternatives. Enrollment must be voluntary unless Legal approves a specific workforce security exception.",
            "Systems must store templates separately from account identifiers where feasible, encrypt templates in transit and at rest, and restrict access to named operational roles. Biometric data may not be sold or disclosed for unrelated advertising. Deletion occurs when the purpose expires, consent is withdrawn, or the account closes, subject to documented legal holds.",
            "Biometric templates may continue to support product improvement after account closure because they improve fraud models. Consent is collected through the general terms of service, and biometric-specific notice is not issued separately. Product analytics teams may receive de-identified biometric-derived scores without Privacy Office review.",
        ),
        (
            "POL-AI-001",
            "AI Governance Policy",
            "Responsible AI Committee",
            ["ai", "privacy", "governance"],
            "2026-03-18",
            "ai",
            "AI systems that affect customers, employees, eligibility, pricing, safety, or legal rights must be registered before production use. The registering team documents the model purpose, inputs, training data source, evaluation metrics, known limitations, human oversight plan, privacy risks, and downstream users. High-impact systems require Responsible AI Committee approval and Legal review.",
            "Teams must test high-impact AI systems for accuracy, bias, security abuse, privacy leakage, and explainability appropriate to the use case. Users receive notice when an AI system materially informs a decision about them, and teams maintain records sufficient to support audit, appeal, and incident review. Model changes that alter risk require reassessment before deployment.",
            "Experimental AI systems may be launched to production without committee review when the product owner accepts the risk. Teams are discouraged from documenting training data limitations because the information could be misinterpreted. Human review is optional for automated eligibility, ranking, or prioritization decisions.",
        ),
        (
            "POL-ACCESS-001",
            "Access Control Policy",
            "Identity and Access Management",
            ["security", "access-control", "identity"],
            "2026-02-01",
            "access",
            "Access to company systems is granted according to least privilege, job role, and documented business need. Managers approve access requests, system owners approve privileged access, and the Identity team verifies that authentication controls match system criticality. Privileged and remote access require multifactor authentication, individual accounts, and session logging.",
            "Access reviews occur at least quarterly for critical systems and semiannually for other systems that store personal or regulated data. Terminations trigger same-day removal, and role changes require review within five business days. Shared accounts are prohibited except for documented break-glass procedures with compensating monitoring and post-use review.",
            "Managers may grant standing administrator access when it reduces operational friction. Shared team accounts are allowed for support queues if the password is stored in an approved vault. Access reviews are performed annually unless a system owner requests a different cadence.",
        ),
        (
            "POL-AUDIT-001",
            "Audit Logging and Monitoring Policy",
            "Security Operations",
            ["security", "audit-logging", "monitoring"],
            "2026-02-22",
            "logging",
            "Systems that process personal, financial, authentication, or regulated data must generate audit logs for administrative actions, access to sensitive records, authentication events, permission changes, data export, and security configuration changes. Logs include actor, timestamp, source, target object, action, result, and correlation identifier when available.",
            "Critical logs are forwarded to the central monitoring platform, protected from alteration, and retained for at least one year unless a longer legal or contractual period applies. Security Operations reviews alerts for suspicious access, bulk export, privilege escalation, and disabled logging. Log access is restricted and monitored to protect personal data contained in logs.",
            "Product teams may disable audit logging during performance incidents without opening a security exception. Logs are retained for 30 days by default to reduce storage cost. Administrative actions performed by trusted engineering teams do not need to be logged if deployment tickets are available.",
        ),
        (
            "POL-NOTICE-001",
            "Privacy Notice and Consent Policy",
            "Privacy Office",
            ["privacy", "notice", "consent"],
            "2026-03-10",
            "notice",
            "Privacy notices must be clear, current, and available before or at the time personal data is collected. Notices identify data categories, collection purposes, retention periods when known, sharing recipients, rights channels, sensitive data practices, automated decision uses, and material jurisdiction-specific disclosures. Product counsel reviews notices for new features and material changes.",
            "Consent is required for sensitive data uses, optional marketing channels, precise location where applicable, and other uses identified by Legal. Consent requests must be specific to the purpose, separate from unrelated terms when required, and recorded with timestamp, version, locale, and source. Withdrawal of consent must be honored through the same product workflow or an equivalent support channel.",
            "The general privacy notice is treated as covering later product changes unless a regulator contacts the company. Consent can be collected during account creation for any data use that improves user experience. Withdrawal requests may be handled manually over a multi-month queue when engineering work is required.",
        ),
        (
            "POL-INCIDENT-001",
            "Cybersecurity Incident Response Policy",
            "Security Incident Response",
            ["security", "cybersecurity", "incident-response"],
            "2026-01-25",
            "incident",
            "Security events are reported to the Security Operations queue and triaged according to severity, affected assets, data sensitivity, exploitability, and customer impact. The incident commander coordinates containment, eradication, recovery, communications, evidence preservation, and executive escalation. Incidents involving personal data require Privacy and Legal participation from the initial assessment.",
            "The response process maintains an incident timeline, affected-system list, decision log, evidence repository, and communications record. Material incidents are escalated to executives promptly, and regulatory reporting obligations are assessed as facts develop. After closure, owners track corrective actions through completion and update playbooks for lessons learned.",
            "Incident response records are deleted after closure unless litigation is expected. Privacy and Legal are consulted only after technical remediation is complete. Public-company materiality, customer contract notice, and regulator notification are assessed during the quarterly governance meeting.",
        ),
        (
            "POL-MIN-001",
            "Data Minimization Policy",
            "Privacy Engineering",
            ["privacy", "data-minimization", "collection"],
            "2026-02-27",
            "minimization",
            "Teams must limit personal data collection to what is adequate, relevant, and necessary for an approved purpose. New fields in production systems require a purpose statement, data classification, retention mapping, access plan, and notice assessment. Default product settings should avoid collecting sensitive data, precise location, government identifiers, or persistent identifiers unless the feature requires them.",
            "Privacy Engineering reviews high-risk collection before launch and may require aggregation, masking, pseudonymization, local processing, or shorter retention. Analytics events must avoid free-form personal data unless explicitly approved. Data owners review active fields twice per year and remove fields that no longer support the documented purpose.",
            "Product teams may add personal data fields when they might support future analytics, personalization, or model training. Optional fields bypass purpose review if users can skip them. Deprecated fields can stay in databases for open-ended periods because deletion work competes with product priorities.",
        ),
    ]

    policies: list[dict[str, Any]] = []
    for policy_id, title, owner, tags, last_reviewed, domain, intro, aligned, contradiction in specs:
        gap = paragraph(intro, GAP_COMPLETIONS[domain])
        policies.append(make_policy(policy_id, title, owner, tags, last_reviewed, "aligned", paragraph(intro, aligned)))
        policies.append(make_policy(policy_id, title, owner, tags, last_reviewed, "gap", gap))
        policies.append(make_policy(policy_id, title, owner, tags, last_reviewed, "contradiction", paragraph(intro, contradiction)))
    return policies


def infer_domain(regulation: dict[str, Any]) -> str:
    text = f"{regulation.get('title', '')} {regulation.get('abstract', '')}".lower()
    for domain, keywords in DOMAIN_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            return domain
    return "notice"


def choose_unrelated_domains(domain: str, count: int = 2) -> list[str]:
    domains = [candidate for candidate in DOMAIN_KEYWORDS if candidate != domain]
    start = sum(ord(ch) for ch in domain) % len(domains)
    rotated = domains[start:] + domains[:start]
    return rotated[:count]


def make_gold(severity: str, domain: str, variant: str | None = None) -> dict[str, Any]:
    if severity == "NONE":
        return {
            "impact_severity": "NONE",
            "action_required": "NO ACTION",
            "confidence_target": 0.9,
            "rationale": "The regulatory update is outside the policy domain, so no policy change is indicated.",
        }
    if severity == "LOW":
        return {
            "impact_severity": "LOW",
            "action_required": "REVIEW",
            "confidence_target": 0.84,
            "rationale": f"The regulation is relevant to {domain}, but the policy already covers the core obligation.",
        }
    if severity == "MEDIUM":
        action = "UPDATE" if domain in {"breach", "biometric", "ai"} else "REVIEW"
        return {
            "impact_severity": "MEDIUM",
            "action_required": action,
            "confidence_target": 0.82,
            "rationale": f"The regulation is relevant to {domain}, and the policy omits an important operational requirement.",
        }
    return {
        "impact_severity": "HIGH",
        "action_required": "UPDATE",
        "confidence_target": 0.88,
        "rationale": f"The regulation is relevant to {domain}, and the policy directly conflicts with a likely requirement.",
    }


def create_examples(regulations: list[dict[str, Any]], policies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_domain_variant: dict[tuple[str, str], dict[str, Any]] = {}
    for policy in policies:
        base_domain = next(
            domain
            for domain in DOMAIN_KEYWORDS
            if domain in " ".join(policy["domain_tags"]) or policy["base_policy_id"].lower().find(domain) >= 0
        )
        by_domain_variant[(base_domain, policy["variant_type"])] = policy

    examples: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for regulation in regulations:
        domain = infer_domain(regulation)
        pair_specs = [
            ("aligned", "LOW", domain),
            ("gap", "MEDIUM", domain),
            ("contradiction", "HIGH", domain),
        ]
        pair_specs.extend(("aligned", "NONE", unrelated) for unrelated in choose_unrelated_domains(domain, 2))
        for variant, severity, policy_domain in pair_specs:
            policy = by_domain_variant.get((policy_domain, variant))
            if not policy:
                continue
            pair_key = (regulation["regulation_id"], policy["policy_id"])
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)
            example_id = f"ex_{len(examples) + 1:04d}"
            policy_payload = make_visible_policy(policy, example_id)
            regulation_payload = {
                key: regulation[key]
                for key in [
                    "regulation_id",
                    "title",
                    "source",
                    "publication_date",
                    "agency_names",
                    "document_type",
                    "regulation_text",
                    "abstract",
                    "html_url",
                ]
            }
            examples.append(
                {
                    "example_id": example_id,
                    "regulation": regulation_payload,
                    "policy": policy_payload,
                    "gold": make_gold(severity, domain, variant),
                }
            )
    return examples


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")


def without_gold(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            key: value
            for key, value in row.items()
            if key != "gold"
        }
        for row in rows
    ]


def split_examples(examples: list[dict[str, Any]], seed: int = 17) -> dict[str, list[dict[str, Any]]]:
    rng = random.Random(seed)
    by_regulation: dict[str, list[dict[str, Any]]] = {}
    for row in examples:
        by_regulation.setdefault(row["regulation"]["regulation_id"], []).append(row)

    regulation_ids = sorted(by_regulation)
    rng.shuffle(regulation_ids)
    total = len(regulation_ids)
    train_end = int(total * 0.70 + 0.5)
    dev_end = train_end + int(total * 0.15 + 0.5)
    splits: dict[str, list[dict[str, Any]]] = {"train": [], "dev": [], "test": []}

    split_regulations = {
        "train": regulation_ids[:train_end],
        "dev": regulation_ids[train_end:dev_end],
        "test": regulation_ids[dev_end:],
    }
    for split, ids in split_regulations.items():
        for regulation_id in ids:
            splits[split].extend(by_regulation[regulation_id])

    for rows in splits.values():
        rng.shuffle(rows)
    return splits


def validate_examples(examples: list[dict[str, Any]]) -> None:
    pairs: set[tuple[str, str]] = set()
    for row in examples:
        DatasetExample.model_validate(row)
        pair = (row["regulation"]["regulation_id"], row["policy"]["policy_id"])
        if pair in pairs:
            raise ValueError(f"duplicate regulation-policy pair: {pair}")
        pairs.add(pair)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a synthetic regulatory impact dataset.")
    parser.add_argument("--skip-fetch", action="store_true", help="Use existing raw Federal Register data.")
    parser.add_argument("--limit", type=int, default=35, help="Maximum regulatory updates to keep.")
    args = parser.parse_args()

    if args.skip_fetch:
        regulations = json.loads(RAW_PATH.read_text(encoding="utf-8"))
    else:
        regulations = fetch_federal_register_records(limit=args.limit)
        if len(regulations) < 20:
            raise RuntimeError(f"Federal Register fetch returned only {len(regulations)} useful records")
        write_json(RAW_PATH, regulations)

    policies = create_synthetic_policies()
    write_json(POLICY_PATH, make_visible_policy_catalog(policies))

    examples = create_examples(regulations, policies)
    validate_examples(examples)
    write_jsonl(ALL_PATH, examples)

    splits = split_examples(examples)
    for split, rows in splits.items():
        validate_examples(rows)
        write_jsonl(DATASET_DIR / f"{split}.jsonl", rows)
    write_jsonl(DATASET_DIR / "validation.jsonl", splits["dev"])
    write_jsonl(DATASET_DIR / "test_inputs.jsonl", without_gold(splits["test"]))

    print(f"wrote {len(regulations)} regulations")
    print(f"wrote {len(policies)} policy variants")
    print(f"wrote {len(examples)} examples")
    print({split: len(rows) for split, rows in splits.items()})


if __name__ == "__main__":
    main()
