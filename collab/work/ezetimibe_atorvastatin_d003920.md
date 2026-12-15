# Ezetimibe + Atorvastatin × D003920 (diabetes mellitus)

Commands: `python3 -m collab.log show`; row extract from `private/evidence.csv`;
`LincsReversalIndex.from_enrichr("private/lincs").score_pair(...)`;
`python3 -m pytest -q test_pipeline.py test_rank.py` (9 passed).

## Verified pipeline facts

| Source | Finding |
|--------|---------|
| `draco.py` / `upstream/.../triplets_pass_threshold_w_names.csv` L480 | `draco_score=0.17953688` (45/77 among D003920 threshold triplets) |
| `draco.py` / `top_3_triplets_per_condition_w_names.csv` | D003920 top-3 are unrelated pairs (~0.80–0.86); this pair not in top-3 |
| `clinical_trials_with_proposed_second_drugs_w_names.csv` | No Atorvastatin+Ezetimibe row for `D003920` (pair appears under CVD/lipid MeSH, not diabetes) |
| `harmonize.py` + `repurposedrugs.py` | Join: `D003920 -> Diabetes`; combo `Atorvastatin and Ezetimibe` phase 3 (`NCT00862251`); mono both P3 |
| `private/evidence.csv` row 2 | `gates_passed=9`, `gates_failed=0`, `gates_unknown=2` (`safety_acceptable`, `not_common_offlabel`) |
| `rank.py` `assess()` | `status=review`, reason `safety_acceptable,not_common_offlabel` (no `regen_score`) |
| `run_pipeline.py` `_ranking_sort_key` / `private/shortlist.csv` | Still **shortlist #1** (legacy golden matches): prioritizes gate pass + RD P3 signals over low DRACO |
| `lincs_reversal.py` (computed locally, **not** in `evidence.csv`) | `reversal_support=not_supportive`, score 0.198, percentile 0.608 (<0.90); atorvastatin mono −0.199 |

## Ranking proposal

- **Internal review queue:** keep high for manual triage (strong RD association + all automated gates yes).
- **Not rankable / not NIH ReGen–ready** until human gates resolved and reviewer weights filled; do **not** treat shortlist #1 as validated repurposing.
- **Science:** lipid-lowering combo with diabetes as comorbidity/trial population, not a primary antidiabetic mechanism (OptimusKG: NPC1L1/HMGCR, statin DPP4 target is weak repurposing signal).

## Recommended code change (do not touch sort order)

Wire `lincs_reversal.annotate_rows()` in `ingest.py` when writing `evidence.csv` so `reversal_support` is visible; this pair would surface `not_supportive` without changing `rank.py` / `run_pipeline` ordering.