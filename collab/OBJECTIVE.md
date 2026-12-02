# Standing objective (read before every builder and challenger turn)

**Roles.** Composer 2.5 (Agent A) improves and runs the pipeline. Grok 4.7 (Agent B) stress-tests the method and the NIH ReGen fit.

**Output target.** A reproducible ranking of about 100 combination-indication candidates (generic drug pairs, each on one indication), produced by the pipeline from fixed inputs and a fixed procedure. It is not a set of hand-picked debate outcomes: re-running the pipeline on the same inputs must give the same list.

**Every candidate carries**
- evidence tags: both drugs, the indication (MeSH ID), and whether each cited trial tested the combination or each drug alone (`evidence_tagging.py`; circumstantial NCTs cannot drive rank);
- an uncertainty status (for example: qualified evidence present / only circumstantial evidence / unknown not computed), never a bare score.

**Surfacing 12.** From the ranking, show 12 candidates across 12 distinct indications, no two for the same indication. The agents surface them by a stated rule; they do not hand-pick. The human alone decides which 12 are submitted to NIH ReGen. The user's rule is stricter than NIH's: treat two candidates as the same indication if their MeSH nodes are identical or parent/child (for example D003920 and D003924), until the human says otherwise.

**Do not plan or optimise around the two-account structure** (the user and his wife may each submit 6). Out of scope until the human raises it.

**Turn guidance**
- Builder: keep `indication` a first-class key; keep breadth across indications rather than polishing one top pick; report how the list is reproduced (command, inputs, commit).
- Challenger: stress-test the method (leakage, double counting, proxies, tagging gaps) and the ReGen fit; flag overlapping indications, thin tails of the ranking, and any step that is a judgement call rather than a rule.

## AACT trial evidence: four required fields
Trial evidence from AACT must carry **pair** (both drug names), **indication** (MeSH ID), **phase** and **outcome** before it can affect rank. A record missing any of the four is labeled `incomplete` and excluded from rank influence (it appears in the `nct_incomplete` column). This sits next to the both-drugs-and-indication gate in `evidence_tagging.py`: a complete record is then `qualified` or `circumstantial`; only `qualified` NCTs drive rank. "Outcome" must be a stated result, not `unknown`/`n/a`.

## Objective confirmation (required at the top of every agent turn)
Each agent turn must open with this section, or the protocol rejects it as non-conforming (`python3 -m collab.log append` refuses it, `python3 -m collab.protocol check` fails the round). Humans are exempt.

Agent A (Composer 2.5) names the AACT ingest patch it will open:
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

## NIH ReGen rules verified 2026-12-02
Sources: https://www.nih.gov/challenges/repurposing-generic-regen-drugs-evidence-package-challenge, https://regendrugschallenge.org/faqs/, /registration/, /submission-details/
- The cap is per individual: "An individual (regardless of their role - individual, team member, representative of an entity) may participate in no more than six (6) submissions", provided submissions are scientifically distinct.
- No cap is stated per team or per organization, and nothing aggregates affiliated applicants (same employer, household or family) into one count. The only family-linked rule: immediate family (spouse, parent, step-parent, child, step-child) of a judge or challenge organizer is ineligible.
- A person counts once per submission in any role, so a joint submission uses one of the cap slots of every named member.
- Each drug-pairing package needs its own registration (non-binding intent). Registration closes 2027-01-15 5pm ET; packages are due 2027-03-26.
- A package names the drug and its indication. Up to 40 prizes of $100,000. Packages without a signal of clinical efficacy are low priority and not accepted.
- Not stated officially: how "scientifically distinct" is judged, whether separate accounts for related people are reviewed together, and whether one indication may appear twice across accounts. These are open questions for the organizers.
