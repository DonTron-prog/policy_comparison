# Agent Builder Demo Script: Regulatory Intelligence Policy Impact Monitor

This demo turns Sri Chitluri's PoC into a simple OpenAI Agent Builder workflow.

## Files created for the policy vector store

Upload these 10 files to a new vector store, for example named **Policy Impact Demo Policies**:

- `policy_comparison/demos/agent_builder/policy_vector_store_files/POL-CATALOG-0002.txt`
- `policy_comparison/demos/agent_builder/policy_vector_store_files/POL-CATALOG-0005.txt`
- `policy_comparison/demos/agent_builder/policy_vector_store_files/POL-CATALOG-0008.txt`
- `policy_comparison/demos/agent_builder/policy_vector_store_files/POL-CATALOG-0011.txt`
- `policy_comparison/demos/agent_builder/policy_vector_store_files/POL-CATALOG-0014.txt`
- `policy_comparison/demos/agent_builder/policy_vector_store_files/POL-CATALOG-0017.txt`
- `policy_comparison/demos/agent_builder/policy_vector_store_files/POL-CATALOG-0020.txt`
- `policy_comparison/demos/agent_builder/policy_vector_store_files/POL-CATALOG-0023.txt`
- `policy_comparison/demos/agent_builder/policy_vector_store_files/POL-CATALOG-0026.txt`
- `policy_comparison/demos/agent_builder/policy_vector_store_files/POL-CATALOG-0029.txt`

These represent 10 synthetic internal policies across retention, breach notice, vendor sharing, biometrics, AI governance, access control, audit logging, privacy notice, incident response, and data minimization.

---

# Recommended Agent Builder workflow

```text
User enters a Federal Register title
   ↓
Agent 1: Federal Register Search Agent
   ↓
Agent 2: Policy Search Agent, using uploaded vector store
   ↓
Agent 3: Impact Assessor Agent
   ↓
Final structured JSON alert
```

For a simpler build, you can combine all three roles into one agent with both **web search** and **file search** tools. For teaching, the three-agent version is easier to explain.

---

# Agent 1: Federal Register Search Agent

## Purpose

Find the Federal Register update named by the user and convert it into a clean regulation object.

## Input

User gives a title or approximate title, for example:

```text
Search Federal Register for "Firearm Records Retention Periods" and assess policy impact.
```

## Tools

Enable one of these:

1. **Web search tool** restricted/preferred to `federalregister.gov`, or
2. A custom API tool that calls:

```text
https://www.federalregister.gov/api/v1/documents.json?conditions[term]=<USER_TITLE>
```

## System prompt

```text
You are a Federal Register Search Agent.

Your job is to find the Federal Register document that best matches the user's provided title or topic.

Steps:
1. Search Federal Register or federalregister.gov for the title/topic.
2. Select the best matching document.
3. Extract the document title, document number if available, agency, publication date, document type, abstract/summary, Federal Register URL, and relevant regulation text.
4. If no good match is found, say that no reliable Federal Register match was found.
5. Do not make up legal text, dates, agencies, or document IDs.
6. Return only structured JSON.
```

## Agent 1 output format

```json
{
  "found": true,
  "regulation": {
    "regulation_id": "FR-2026-xxxxx",
    "title": "Federal Register title",
    "agency_names": ["Agency name"],
    "publication_date": "YYYY-MM-DD",
    "document_type": "Rule / Proposed Rule / Notice / Other",
    "abstract": "Short official summary or abstract.",
    "regulation_text": "Title, agency, type, and useful summary text.",
    "source_url": "https://www.federalregister.gov/..."
  }
}
```

If not found:

```json
{
  "found": false,
  "reason": "No reliable Federal Register match found."
}
```

---

# Agent 2: Policy Search Agent

## Purpose

Use the uploaded policy vector store to find internal policies that may be relevant to the regulation.

## Input

The `regulation` object from Agent 1.

## Tools

Enable **File Search** connected to the vector store containing the 10 `.txt` policy files.

## System prompt

```text
You are a Policy Search Agent.

Your job is to search the internal policy vector store for policies that may be relevant to the supplied Federal Register update.

Steps:
1. Read the regulation title, abstract, and regulation text.
2. Search the policy vector store for potentially relevant internal policies.
3. Return the top candidate policies with policy ID, title, owner, relevant excerpt, and why the policy may be relevant.
4. Retrieval is not the same as impact. Do not decide that a policy needs updating. Only return candidates for the Impact Assessor.
5. Do not invent policies. Use only policies found in the vector store.
6. If no policy appears relevant, return an empty candidate_policies list.
```

## Agent 2 output format

```json
{
  "candidate_policies": [
    {
      "policy_id": "POL-CATALOG-0002",
      "policy_title": "Information Governance Procedure 0002",
      "owner": "Privacy Office",
      "relevant_excerpt": "Excerpt from policy file...",
      "why_candidate": "The regulation and policy both concern retention obligations."
    }
  ]
}
```

---

# Agent 3: Impact Assessor Agent

## Purpose

Compare the regulation against the retrieved policies and decide whether any policy needs review or update.

## Input

- The `regulation` object from Agent 1
- The `candidate_policies` array from Agent 2

## Tools

No tool is required if Agent 2 already provides the policy excerpts. You may allow file search if you want Agent 3 to verify policy text.

## System prompt

```text
You are a Regulatory Impact Assessor Agent.

Your job is to decide whether a Federal Register update materially impacts any retrieved internal policies.

Decision rules:
1. Do not assume impact based only on shared keywords.
2. Identify whether the regulation creates or changes an obligation relevant to the policy.
3. Compare that obligation to the policy text.
4. Use these impact severity labels exactly:
   - NONE: the regulation is outside the policy domain or does not create a relevant policy obligation.
   - LOW: the regulation is relevant, but the policy already covers the core obligation.
   - MEDIUM: the regulation is relevant and the policy omits an important operational requirement.
   - HIGH: the regulation is relevant and the policy directly conflicts with a likely requirement.
5. Use these action labels exactly:
   - NO ACTION: use when no policy is materially impacted.
   - REVIEW: use when a policy owner should inspect the issue.
   - UPDATE: use when the policy likely needs a concrete text or control change.
6. If no policy is materially impacted, return an empty impacted_policies array and overall_action = "NO ACTION".
7. Do not provide legal advice. Phrase findings as compliance-review support.
8. Return only valid JSON matching the output schema.
```

## Final output format

```json
{
  "regulation_id": "FR-2026-xxxxx",
  "regulation_title": "Federal Register title",
  "source": "Federal Register",
  "source_url": "https://www.federalregister.gov/...",
  "publication_date": "YYYY-MM-DD",
  "summary": "Plain-language 2-3 sentence summary of the regulatory update.",
  "impacted_policies": [
    {
      "policy_id": "POL-CATALOG-0002",
      "policy_title": "Information Governance Procedure 0002",
      "owner": "Privacy Office",
      "impact_severity": "MEDIUM",
      "action_required": "REVIEW",
      "rationale": "The regulation appears relevant to retention obligations, and the policy assigns retention owners but omits operational details needed for implementation."
    }
  ],
  "overall_action": "REVIEW",
  "limitations": "This is an automated screening result for human compliance review, not legal advice."
}
```

## Final output schema

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "regulation_id",
    "regulation_title",
    "source",
    "source_url",
    "publication_date",
    "summary",
    "impacted_policies",
    "overall_action",
    "limitations"
  ],
  "properties": {
    "regulation_id": { "type": "string" },
    "regulation_title": { "type": "string" },
    "source": { "type": "string" },
    "source_url": { "type": "string" },
    "publication_date": { "type": "string" },
    "summary": { "type": "string" },
    "impacted_policies": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "policy_id",
          "policy_title",
          "owner",
          "impact_severity",
          "action_required",
          "rationale"
        ],
        "properties": {
          "policy_id": { "type": "string" },
          "policy_title": { "type": "string" },
          "owner": { "type": "string" },
          "impact_severity": {
            "type": "string",
            "enum": ["LOW", "MEDIUM", "HIGH"]
          },
          "action_required": {
            "type": "string",
            "enum": ["REVIEW", "UPDATE"]
          },
          "rationale": { "type": "string" }
        }
      }
    },
    "overall_action": {
      "type": "string",
      "enum": ["NO ACTION", "REVIEW", "UPDATE"]
    },
    "limitations": { "type": "string" }
  }
}
```

Note: the final `impacted_policies` array excludes `NONE` rows. If nothing is impacted, return `impacted_policies: []` and `overall_action: "NO ACTION"`.

---

# Guardrails

Use these guardrails across the system:

1. **No hallucinated sources**  
   Only use Federal Register information found by the search/API tool.

2. **No invented policies**  
   Only use policy files retrieved from the vector store.

3. **No keyword-only impact**  
   A policy is not impacted merely because it shares terms like data, AI, privacy, security, retention, access, or notice.

4. **Human review framing**  
   The system supports compliance review; it does not give final legal advice.

5. **Consistent actions**  
   - No impacted policies -> `overall_action = "NO ACTION"`
   - One or more `UPDATE` items -> `overall_action = "UPDATE"`
   - Otherwise, one or more impacted items -> `overall_action = "REVIEW"`

6. **Use source citations**  
   Include the Federal Register URL in the final answer.

---

# Ten example prompts for testing

Use these as user prompts in Agent Builder.

1. ```text
   Search Federal Register for "Privacy Act Regulations" and assess whether any internal policies need review or update.
   ```

2. ```text
   Search Federal Register for "Privacy Act of 1974; System of Records" and check the policy library for potential impact.
   ```

3. ```text
   Search Federal Register for "Firearm Records Retention Periods" and tell me if any policies need updating.
   ```

4. ```text
   Search Federal Register for "Revision of Agency Information Collection Activity Under OMB Review: Critical Facility Information From the Top 100 Most Critical Pipeline Operators" and assess policy impact.
   ```

5. ```text
   Search Federal Register for "AI-Enabled Optimization of Early-Phase Clinical Trials Pilot Program; Request for Information" and compare it to our internal policies.
   ```

6. ```text
   Search Federal Register for "Name of Information Collection: NASA Visitor Management System" and identify any impacted policies.
   ```

7. ```text
   Search Federal Register for "Intent To Request Extension From OMB of One Current Public Collection of Information: Security Threat Assessment for Individuals Applying for a Hazardous Materials Endorsement for a Commercial Driver's License" and assess whether policy owner review is needed.
   ```

8. ```text
   Search Federal Register for "Definition of Business Premises" and determine whether any internal policies are materially impacted.
   ```

9. ```text
   Search Federal Register for "Notice Announcing Educational Technology, Media, and Materials for Individuals With Disabilities Program-Accessible Education Video Projects Competition" and return a policy impact alert if needed.
   ```

10. ```text
    Search Federal Register for "USCIS Immigration Fees and Related Procedures Required by H.R.1 Reconciliation Bill" and check whether any policies need action.
    ```

Expected teaching point: some prompts may produce `NO ACTION`. That is good. The demo should show that the agent can avoid false positives, not just find vaguely similar policies.

---

# Facilitator notes

## Demo flow

1. Show the 10 uploaded synthetic policy files in the vector store.
2. Explain that the user only gives a Federal Register title.
3. Run one likely relevant example, such as a privacy, AI, security, or retention title.
4. Show Agent 1 finding/importing the regulatory update.
5. Show Agent 2 retrieving candidate policy files.
6. Show Agent 3 deciding whether the retrieved policy actually needs review/update.
7. Run one likely unrelated example to demonstrate false-positive control.
8. Discuss the final JSON output as an alert that could be sent to a policy owner.

## What to emphasize

- Retrieval finds candidate policies; it does not prove impact.
- The impact assessment step is the key reasoning step.
- The system should say `NO ACTION` when a regulation is unrelated or merely shares vocabulary.
- Structured output makes the result usable in downstream workflows.
- This is compliance triage, not final legal advice.

## Common failure modes to watch for

- The agent marks every retrieved policy as impacted.
- The agent treats shared words as legal impact.
- The agent invents Federal Register details.
- The agent invents policies that were not uploaded.
- The agent returns prose instead of JSON.
- The agent gives final legal advice instead of recommending review.

---

# Learning objectives

By the end of the demo, learners should be able to:

1. Explain how an agentic workflow can combine external source search with internal document retrieval.
2. Distinguish candidate retrieval from actual impact assessment.
3. Configure a file-search-backed policy agent using synthetic policy documents.
4. Use structured outputs to make agent results evaluable and automation-ready.
5. Identify guardrails that reduce hallucination and false positives in compliance workflows.
6. Describe how the same workflow could be evaluated using the `policy_comparison` dataset.
