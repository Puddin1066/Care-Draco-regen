# Standing objective (read before every builder and challenger turn)

**Roles.** Composer 2.5 (Agent A) improves and runs the pipeline: ingest from DRACO (`draco.py`), RepurposeDrugs (`repurposedrugs.py`, `harmonize.py`), ClinicalTrials.gov and AACT (`ingest.py`), with the four required trial fields (pair, indication, phase, outcome) in place before any trial evidence affects rank. Grok 4.7 (Agent B) stress-tests the method and the NIH ReGen fit of the evidence.

**Every round must do one of two things.**
1. **Improve the repo with a concrete patch and a test** (a named file, function or data source; the diff and the test both appear in the round).
2. **Strengthen the evidence-backed top-100 ranking** and surface the top 12 across distinct indications for human selection (a re-run, a changed rule with its test, or a documented `## Decision: no code change` on ranking grounds).

No round may end on logistics, process or household topics. Submission caps, household limits, account structure and affiliated applicants are parked in `collab/SUBMISSION_LOGISTICS.md`: reference only, not to be discussed or acted on unless a ranking rule actually changes. Every turn names concrete repo work, not process.

**Next turns.** Composer 2.5 opens the AACT ingest patch with pair, indication, phase and outcome required (file, fields, linkage to `ingest.py`). Grok 4.7 then validates that patch's linkage quality (does each AACT row join to `ingest.py` by pair and indication without dropping or double counting rows; does a record missing any of the four fields stay `incomplete` and out of rank).

**Output target.** A reproducible ranking of about 100 combination-indication candidates (generic drug pairs, each on one indication), produced by the pipeline from fixed inputs and a fixed procedure. It is not a set of hand-picked debate outcomes: re-running the pipeline on the same inputs must give the same list.

**Every candidate carries**
- evidence tags: both drugs, the indication (MeSH ID), and whether each cited trial tested the combination or each drug alone (`evidence_tagging.py`; circumstantial NCTs cannot drive rank);
- an uncertainty status (for example: qualified evidence present / only circumstantial evidence / unknown not computed), never a bare score.

**Surfacing 12.** From the ranking, show 12 candidates across 12 distinct indications, no two for the same indication. The agents surface them by a stated rule; they do not hand-pick. The human alone decides which 12 are submitted to NIH ReGen. The user's rule is stricter than NIH's: treat two candidates as the same indication if their MeSH nodes are identical or parent/child (for example D003920 and D003924), until the human says otherwise.

**Turn guidance**
- Builder: keep `indication` a first-class key; keep breadth across indications rather than polishing one top pick; report how the list is reproduced (command, inputs, commit).
- Challenger: stress-test the method (leakage, double counting, proxies, tagging gaps) and the ReGen fit; flag overlapping indications, thin tails of the ranking, and any step that is a judgement call rather than a rule.

## AACT trial evidence: four required fields
Trial evidence from AACT must carry **pair** (both drug names), **indication** (MeSH ID), **phase** and **outcome** before it can affect rank. A record missing any of the four is labeled `incomplete` and excluded from rank influence (it appears in the `nct_incomplete` column). This sits next to the both-drugs-and-indication gate in `evidence_tagging.py`: a complete record is then `qualified` or `circumstantial`; only `qualified` NCTs drive rank. "Outcome" must be a stated result, not `unknown`/`n/a`.

## Objective confirmation (required at the top of every agent turn)
Each agent turn must open with this section, naming concrete repo work (not process, registration or submission logistics), or the protocol rejects it as non-conforming (`python3 -m collab.log append` refuses it, `python3 -m collab.protocol check` fails the round). Humans are exempt.

Agent A (Composer 2.5) names the AACT ingest patch it will open (a repo file, the function or columns it touches, and the data source):
```
## Objective confirmation
File: <path of the .py file it will create or edit>
Fields: <must cover pair/drug names, indication/MeSH ID, phase, outcome>
Linkage: <how it links to the existing ingest.py, naming the function or columns>
```

Agent B (Grok 4.7) names the validation check it will run:
```
## Objective confirmation
Module: <existing repo file it will run, e.g. test_evidence_tagging.py>
Asserts: <what the check asserts>
```

## Round protocol (enforced by `python3 -m collab.protocol check`; tested in `test_collab.py`)
Every round must leave a visible artifact. Agent A's entry for the round must include or link one of:
1. **A diff** of the repo changes it made: an inline fenced `diff` block, or a line `Diff: collab/work/round_<label>.diff` created with `python3 -m collab.protocol diff <label>`; or
2. **A decision record** when no code change was needed:

```
## Decision: no code change
Rationale: <why no change was needed, at least a full sentence>
```

A round with only critique, or a proposal with neither, is incomplete and fails the check. Agent B's critique never counts as the artifact. Agent A's code changes stay uncommitted until the human approves.

## Reporting a ranking run (required whenever a ranking run completes under the evidence gate)
Run `python3 gate_coverage.py` and report its three parts explicitly: (1) the candidate pool and how many were evaluated against the four-field requirement; (2) NCTs labeled qualified, circumstantial and incomplete, with incomplete broken down by failed field (pair, indication, phase, outcome); (3) for each top-10 candidate, whether it cleared the gate on complete evidence (name the NCTs) or survived on other grounds. If coverage is low or most evidence is missing, say so plainly: an unchanged ranking is not a positive result when the gate saw little or nothing.
