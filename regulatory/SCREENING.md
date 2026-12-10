# CARE: generate, qualify, rank

Run the inventory stage first. Then, from the repo root, with output paths in an authorized private directory outside Git:

```sh
umask 077
python -m regulatory.evidence_index \
  --inventory "$WORK/inventory.jsonl" \
  --repairdb reproductions/repairdb/reference/repairdb_v1.0.0.csv.xz \
  --out "$WORK/leads.jsonl" --anda-index "$WORK/anda-index.json"
python -m regulatory.screen_and_rank \
  --pairs "$WORK/leads.jsonl" --reviews "$WORK/reviews.jsonl" \
  --as-of 2026-12-10 --out "$WORK/decisions"
```

This initial cohort is standalone FDA Orange Book ANDA records × RePairDB. The FDA inventory also reads Drugs@FDA, but that source is not automatically adjudicated for each proposed new indication. Candidate keys are the reference drug and disease IDs. Optionally pass a verified alias file to the join using `--aliases`. Each entry requires trial_name, anda_name, a primary source URL, verified_on, and mapping_scope=ingredient_identity_only. Salt or moiety name harmonization is not evidence of a formulation match. Pair scope (indication, population, formulation, exact regimen, studied endpoint) still must be reviewed explicitly before a gate is marked passing.

The private reviews file adds dated, pre-cutoff evidence by gate (`regulatory/eligibility.py`), not evidence inferred from registry status, computational scores or an absence of reported failures. Judge clinically meaningful results rather than statistical significance alone. The ranked file contains at most 20 passing records. To be ranked an all-gates-pass record additionally needs a linked attributable trial and sourced cost-to-proof-of-concept, clinical-evidence and unmet-need inputs. Ranking order: lowest estimated base cost first, then higher evidence grade, higher unmet-need grade, then stable ID tie-break. No model score offsets a failed gate. A predicted feasible candidate is not FDA-authorized.

The initial pass processed 42,442 matched pairs, incorporating two source-reviewed aliases. Only five pairs had manual evidence adjudication. One was excluded and none were rankable. That is not a negative outcome for the other 42,437 pairs. The international approval and combination cohorts still require label and formulation adjudication before this can be considered a complete three-cohort screen. Do not commit the private reviews, decisions or rankings.
