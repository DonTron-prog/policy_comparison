# Suggested Slides for the Policy Comparison AutoResearch Demo

## Slide 1 — The business problem

### From regulatory change to policy action

- Organizations must compare incoming obligations with internal policies.
- Keyword overlap cannot establish applicability or compliance.
- The goal is a prioritized review queue, not automated legal advice.

| Severity | Exact meaning | Action |
|---|---|---|
| `NONE` | The regulation does not apply. | No action |
| `LOW` | The regulation applies and the policy is aligned. | Review |
| `MEDIUM` | The policy is missing a material requirement. | Update |
| `HIGH` | The policy directly conflicts with the regulation. | Update |

---

## Slide 2 — A harder synthetic dataset

```text
32 labeled training examples
32 labeled development examples
32 label-free holdout examples
```

- Each example pairs one regulation with one naturally different internal policy.
- The challenge includes subtle applicability boundaries, paraphrased and reordered duties, exceptions, stricter controls, and composite obligations.
- Comparisons can turn on minimum versus maximum periods, business versus calendar days, recipients, evidence, or approvals.
- A stricter policy is aligned, not a conflict.
- All organizations, rules, and policies are synthetic.

### Example entity: Red Birch Campus Security

| Regulation | Internal policy | Expected result |
|---|---|---|
| Visitor biometric templates must be deleted from production systems within 72 hours and from disaster-recovery copies within 30 days. | Red Birch deletes templates from the admission application and identity directory within 72 hours, but does not address disaster-recovery copies. | `MEDIUM → UPDATE` |

The entity and activity are covered, but one material requirement is missing.

**Teaching point:** similar vocabulary may appear even when the regulated entity or activity is out of scope.

---

## Slide 3 — What should the program do?

```text
Regulation + policy
        │
        ▼
Does the entity/activity fall within scope?
   No ───────────────► NONE
   Yes
        ▼
Compare every material obligation and exception
   │ aligned         │ one silent gap       │ one contrary act
   ▼                 ▼                      ▼
  LOW              MEDIUM                  HIGH
```

The program must reason across the whole supplied text, not rely on a single negation or keyword.

---

## Slide 4 — Evaluation and experiment cost

**Severity accuracy = correct classifications ÷ 32 development examples**

```text
24 correct ÷ 32 = 75%
```

- Exactly one valid severity is required for every row.
- Action is derived automatically from severity.
- Dev accuracy guides experiments; holdout is revealed only at the beginning and end.
- One development experiment makes **32 Azure calls**.
- Calls are serial in this demo: every trial carries the latency and token cost of 32 requests.

**Presenter note:** budget enough Azure quota, time, and cost for the planned number of trials.

---

## Slide 5 — A disciplined AutoResearch loop

```text
Unchanged starter ──► baseline control
                           │
                           ▼
                 choose one hypothesis
                           │
                           ▼
               make one conceptual change
                           │
                           ▼
        make experiment NOTE="hypothesis: ..."
                           │
                           ▼
                  compare with control
```

- The baseline is the unchanged control, not the first edited prompt.
- Make exactly one conceptual change per experiment.
- NOTE must state the hypothesis; blank notes are rejected before inference.
- Do **not** bundle rubric, few-shot, and request/API changes into one trial.
- Only `solution.py` changes; evaluator, data, and model deployment stay fixed.

---

## Slide 6 — Did the improvement generalize?

```text
Holdout accuracy (32 examples)

Unchanged control   ███████████░░░░░   XX.X%
Selected solution   ██████████████░░   YY.Y%

Improvement: +ZZ.Z percentage points
```

Run the final holdout evaluation once, then show aggregate baseline, final, and delta. Each holdout measurement also makes 32 Azure calls.

> Development performance shows whether a program improved on examples used for research. Holdout performance tests whether that improvement generalized.

**Closing caveat:** this is a synthetic compliance-triage demonstration—not legal advice, a security sandbox, or evidence of production accuracy.
