# DRACO + RepurposeDrugs for NIH ReGen

**Canonical project concept — 2026-12-01.** The repository is a thin research adapter around two existing published tools, not a new drug discovery platform. Objective: produce a ranked, auditable shortlist of two-drug repositioning hypotheses and up to six scientifically distinct ReGen evidence packages, subject to official rules. Research only; not treatment recommendations.

## Sources and architecture

- [DRACO upstream](https://github.com/jke20/DRACO-DRug-combinAtion-for-COnditions) ([paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC13274323/)): use original pretrained model, embeddings and native drug/condition inventories. Reported coverage: 1,942 drugs and 3,363 conditions. No retraining or expanded biological knowledge graph initially.
- [RepurposeDrugs upstream](https://github.com/IanevskiAleksandr/repurposedrugs) ([paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC11232279/), [portal](https://repurposedrugs.org/)): reuse original clinical relationship datasets and published prediction exports. README reports 4,314 compounds, 1,756 indications, 161 combinations and 28,148 relationships; published prediction coverage is narrower. Do not confuse database coverage with inference coverage.
- [Official ReGen judging criteria](https://regendrugschallenge.org/judging-criteria/), [priorities](https://regendrugschallenge.org/challenge-priorities/), [FAQ](https://regendrugschallenge.org/faqs/), [submission details](https://regendrugschallenge.org/submission-details/): source of truth for eligibility, clinical evidence and scoring. Snapshot dated criteria and verify each component separately. No invented judge preferences or award probabilities.

## Execution design

1. Build the only new discovery library: ReGen target diseases, with burden source, indication definition, eligibility rationale, and exact mapped IDs for both models. Unknown or ambiguous mappings remain visible. No arbitrary disease cap.
2. Inventory the native drug libraries and map active ingredients using stable IDs, normalized salts and synonyms. Report intersection, unmatched entities and coverage per disease. Do not limit DRACO to the RepurposeDrugs intersection or to positive monotherapy predictions. Verify generic status, patents/exclusivity, cross-class positioning and existing dosage forms using authoritative sources for shortlisted candidates; flag uncertain eligibility rather than invent facts.
3. Execute the models in parallel. DRACO: first import published supplementary tables, then run pretrained inference for target diseases across its native drug inventory in bounded batches. Retain all scores, including below 0.10 and known pairs for benchmarking, or explicitly record any storage cutoff. The original script enumerates unordered pairs, excludes known triplets, and saves scores above 0.10; reproduce selected published scores before altering the loop. Preserve upstream mapping order and checkpoint hashes, test swapped drug order, use evaluation mode and no gradients. Only load trusted serialized artifacts in an isolated environment.
4. RepurposeDrugs: import native RDS data and portal exports first. Use the hosted prediction form for missing high-priority drug–disease scores where supported and permitted. Do not assume a public bulk API or submit mass requests; verify usage terms, query limits, response schema, and combination support before automating. Cache permitted responses and distinguish observed clinical status from predicted approval. The public repository lacks the complete R prediction backend and pretrained XGBoost artifact; do not attempt reconstruction unless needed.
5. Join model outputs by verified drug and disease IDs. Keep DRACO pair score, per-disease percentile, RepurposeDrugs component scores and any available pair score separate. Missing predictions are not zero or grounds for automatic rejection. Do not average uncalibrated scores or infer synergy, efficacy or award likelihood. Retain known combination/training membership flags.
6. Benchmark using the existing seven commercial combination products once the exact cohort is recovered from the original project; do not silently substitute. Score exact drug–drug–indication triplets; separate in-training recognition from independent held-out evaluation. DREAM experimental synergy benchmark is optional, oncology-specific and not a blocker.
7. Rank eligible candidates against official ReGen criteria using verified human outcomes (positive, negative and inconclusive), combination-specific incremental benefit rationale, clinically achievable exposure, interactions and combined risk-benefit, feasible existing formulations, and patient stratification where relevant. When the proposed population includes adult women, apply the women's health perspective: a cited therapeutic signal in women that earlier trials did not target and that the labeled indications did not target. Also record burden, exposure, safety, reproductive class, and population drug interactions. Report that assessment separately from the provisional regen score, and sort those hits ahead of other rankable pairs. Clinical trial registration/status is not proof of efficacy. Explicitly separate formal eligibility from internal prioritization and model scores. Require source citations for all material claims. Use model rankings to prioritize review, not to replace evidence.
8. Produce a broad computational ranking, top 30 evidence-review candidates and up to six distinct submission-ready evidence packages; fewer if evidence is insufficient. Report exclusions, unknowns, coverage, provenance and reproducibility. No guarantee of award.

## Native assets and proposed adapter boundaries

| Resource | Role |
|---|---|
| DRACO final_model/DCP_functions.py, DCP_script.py, Model Evaluation.ipynb | Original architecture, mapping and execution reference |
| DRACO final_model/results/*architecture*.pth and *weights*.pth | Published pretrained model |
| DRACO embedding_training_and_finetuning/finetuned_emb_1.npy, trained_emb.npy | Embeddings; exact index mapping required |
| DRACO final_result_tables_mapping/*.csv | Published prediction tables; avoid redundant inference |
| RepurposeDrugs phase_pos_neg_invest_drug_disease_link.RDS | Native monotherapy relationship data |
| RepurposeDrugs phase_pos_neg_invest_drug_disease_link_combi.RDS | Native combination relationship data |
| RepurposeDrugs zia_single_json_combi_list.RDS | Additional native data; inspect schema before use |
| RepurposeDrugs hosted portal | Published exports and user-facing prediction form; backend server1.R is not in public tree |

Proposed thin modules: regen_diseases.py (target list), repurposedrugs.py (native imports and permitted hosted queries), draco.py (pretrained inference), harmonize.py (ID mapping), benchmark.py (reference tests), rank.py (evidence ranking), womens_health.py (adult women's benefit-risk lens). Existing bootstrap.py, ingest.py, rank.py and womens_health.py are preliminary scaffolding, not a completed dual-model implementation.

## Acceptance and current status

- Verified upstream DRACO file inventory and prediction loop; published top-three table retrieved previously. Actual model inference, mapping reconstruction and numerical reproduction remain untested.
- Verified RepurposeDrugs public source structure and prediction form; backend execution, live availability, export parsing, batch permission and arbitrary pair support remain untested.
- No measured cross-library overlap, complete eligible disease list, benchmark scores or verified ReGen candidate ranking yet.
- First execution milestone: reproduce published DRACO predictions, import RepurposeDrugs exports, map target diseases and report coverage. Then run broad screening and evidence review.
- Existing commands: `python bootstrap.py`, `python ingest.py`, `python rank.py evidence.csv` (after annotation). Ranking weights in existing code are provisional and must be reconciled with official criteria before use. Women's health is an internal prioritization lens (`docs/womens-health-perspective.md`, `womens_health.py`). A hit requires a cited female therapeutic signal plus a cited trial gap and a different labeled indication. It leaves provisional regen weights unchanged, keeps missing sex-specific data in review, and is not an official NIH criterion.
- The two-model discussion is specified in `docs/two-model-exchange-spec.md`. `exchange.py` runs that resolution on cited records: one clinical seat, one ReGen seat, an allowlisted broker, and the rating rubric. The default seats read records and do not call a model. Sources on the allowlist include Orange Book rows, ClinicalTrials.gov, a versioned ReGen criteria card (`criteria_card.py`, `docs/regen-criteria-card.md`), LactMed, FDA Drug Trials Snapshots, openFDA labels, Europe PMC, IHME GBD female burden, and AHRQ MEPS expenditures.
- This repository was public when last checked; keep proprietary candidate rankings, evidence packages and credentials outside public Git history. No GitHub Actions assumption; prefer local or authorized runtime execution.

