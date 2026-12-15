# Synergy data provenance audit (2026-12-02)

Tags: [repo] verified by reading or running code and data in this repository; [web] verified against a public source on 2026-12-02; [unverified] from general knowledge, not checked here.

## Bottom line for ReGen
- No measured synergy data of any kind (DrugComb, LINCS pair signatures, DRACO synergy) is loaded in this pipeline today. The six lanes are not implemented in `evidence_components.py` yet, so no lane is backed by measured data. Until a source is loaded, every lane is `hypothesized` by default, and a lane may be marked `predicted` or `demonstrated` only with a named source row.
- DRACO is not a LINCS model and not a synergy model. DrugComb is not an input to anything in this repo.
- 591 of the 682 candidates are non-oncology (diabetes 363, chronic kidney disease 80, cardiovascular 42, substance use 35, neurologic 27, osteoarthritis 23, Alzheimer's 21 [repo, `private/evidence.csv`]). The other 91 are all renal cell carcinoma. Oncology-derived scores must not be presented as mechanistic evidence for the 591.

## 1. DRACO
- Dataset: published supplementary tables from https://github.com/jke20/DRACO-DRug-combinAtion-for-COnditions, commit `fc3373bc576e3e8c8da24405340783fbb89414d0`; `triplets_pass_threshold_w_names.csv` sha256 `4312b8e7...`, `top_3_triplets_per_condition_w_names.csv` `4430139d...`, `clinical_trials_with_proposed_second_drugs_w_names.csv` `c1f1443e...` [repo, `private/run_summary.json`]. Paper: Ke, Ge, Melamed, medRxiv 10.1101/2025.05.13.25327531, a preprint [web].
- Score used in this pipeline: the published table value (`draco_score` in `private/evidence.csv`, all 682 rows). Pretrained inference has not been run (`torch_available: false` in `run_summary.json`) [repo].
- Method: MLP (`DCP_MLP_avg_effect`, weights `DCP_MLP_avg_effect_0.001_500_512_128_0.5_2048_100_2024_0.8_0.1_0.8_weights_after_finetuning.pth`) over DRKG pretrained drug and condition embeddings, fine-tuned on a drug-condition trial graph; input is (drug 1, drug 2, condition) embeddings, output a probability [repo `upstream/final_model/DCP_functions.py`; web].
- Training population: 31,852 samples, 30,825 from CDCDB plus 1,043 from ClinicalTrials.gov; positives are drug pairs registered together in a trial for a condition; negatives are sampled 100:1 [web]. So the label is "this pair was tested together for this condition", not "this pair is synergistic or effective".
- Oncology share: by keyword match on MeSH terms, about 39% of the CDCDB drug-condition rows (54,989 of 140,926) and 34% of its trials (6,726 of 19,580) carry a cancer term [repo `upstream/cdcdb_triplets_preprocessing/drugcombo_max2_drugs_conditions_MeSH_IDs.txt`; keyword heuristic, not a MeSH tree walk]. Training spans the phenome, but cancer is the largest single block, and the repo's README evaluates the final model on OncoDrug+ (cancer-only) triplets [repo `upstream/README.md`].
- LINCS: DRKG's listed sources are DrugBank, GNBR, Hetionet, STRING, IntAct and DGIdb; LINCS is not a listed source [web]. Hetionet's compound-regulates-gene edges are reported to derive from LINCS L1000 [unverified]; if so, LINCS reaches DRACO only indirectly through embeddings, and not as a synergy measurement.
- DrugComb: not used in training [web, repo].
- Verdict: `draco_score` is a learned prior that a pair is the kind of combination people test for a condition. It carries no synergy lane. It belongs in the pair-rationale component as `predicted`, and it must not be shown as mechanistic evidence.

## 2. DrugComb (Loewe, Bliss, HSA, ZIP)
- Dataset: DrugComb v1.5 (released 2021-03, Nucleic Acids Research 10.1093/nar/gkab438): 739,964 combination experiments, 4,268 drugs, 288 cell lines, 17 tissues, from 26 to 37 studies; synergy scores HSA, Bliss, Loewe, ZIP and S [web].
- Population: in vitro cell-line screens, overwhelmingly cancer cell lines; the 2021 update adds some malaria and COVID-19 screens [web]. None of it is human diabetes, kidney, cardiovascular or dermatology tissue.
- In this repo: no DrugComb file, loader or field exists [repo]. Nothing is computed from it.
- Verdict: if loaded, DrugComb can back `direct synergy` and `potentiation` as `demonstrated` in vitro, with the cell line and tissue recorded. For a non-oncology indication that is cross-context extrapolation: it must be labelled `predicted` or `hypothesized`, never `demonstrated`, and never as evidence of clinical or indication-specific synergy. Its dominant predictor is cell-line identity, and performance falls to near chance for unseen cell lines [web, BMC Bioinformatics 2026], which weakens transfer further.

## 3. LINCS L1000
- Dataset: Enrichr mirror libraries `LINCS_L1000_Chem_Pert_Consensus_Sigs` (10,849 lines in `private/lincs/`, up and down gene sets per drug) and `Disease_Perturbations_from_GEO_up` / `_down` (839 terms each) [repo, `lincs_reversal.py` constants]. No version or hash is recorded for them [repo]; fetched from https://maayanlab.cloud/Enrichr [repo].
- Underlying data: L1000 expression signatures from chemical perturbation of mostly cancer-derived cell lines, consolidated across cell lines, doses and times [unverified]. Disease signatures are human GEO disease-versus-control sets [repo].
- Method: monotherapy signatures only. The pair signature is the union of the two monotherapy signatures, additivity assumed, opposing genes dropped; the score is the log2 ratio of reversal to concordant overlap against the disease signature, with a percentile against all single drugs [repo `REVERSAL_METHOD`, `combine_additive`, `reversal_score`]. The module labels every pair result INFERRED, never measured [repo].
- Coverage: only 6 of the 10 conditions have a human disease signature (diabetes mellitus D003920, type 2 diabetes D003924, Alzheimer's D000544, osteoarthritis D020370, Parkinson's D010300, renal cell carcinoma D002292), covering 525 of 682 rows; heart failure, chronic kidney disease (two MeSH ids) and alcohol use disorder have none, 157 rows [repo]. The reversal columns are not in `private/evidence.csv` at all today [repo].
- Misuse check: signature reversal asks whether a drug moves expression against a disease, a single-drug connectivity hypothesis. It is not a measure of two drugs interacting; the union construction has no interaction term by design. Using it for `direct synergy` or `potentiation` would be a misuse. It can support `complementary pathways` as `predicted` at most, for the 6 conditions that have a signature, and only with the INFERRED label and the cell-line caveat.

## 4. AACT and RepurposeDrugs clinical fields
- RepurposeDrugs: native clinical relationship exports `phase_pos_neg_invest_drug_disease_link.RDS` (27,856 monotherapy rows) and `phase_pos_neg_invest_drug_disease_link_combi.RDS` (283 combination rows) [repo `private/repurposedrugs_*.csv`]. Fields: phase, trial refs (NCT URLs), ingredients. Only 10 of the 682 candidates have a combination hit (`rd_combo_hit`) [repo]. No version or commit of the exports is recorded in `run_summary.json` [repo]. The prediction model (XGBoost) is not in the public repository and is not used [repo `README.md`]. These fields are observed registry status, not synergy.
- AACT: no AACT data is present in the repo, so there is no dataset name or snapshot to report. AACT is a daily restructured copy of ClinicalTrials.gov [unverified]; the ingest patch (`aact_ingest.py`) reads a local flat-file export and must record the snapshot date. Its fields (pair, indication, phase, outcome) are registry facts that support a pair-trial flag and failure analysis, not a synergy lane.

## Lane matrix: measured versus hypothesized by default
| Lane | Possible source | Loaded and computed today | Tier available now |
|---|---|---|---|
| Direct synergy (strict) | DrugComb Loewe/Bliss/HSA/ZIP; cancer cell lines | No | hypothesized |
| Potentiation | DrugComb ZIP with single-agent response; cancer cell lines | No | hypothesized |
| Complementary pathways | OptimusKG drug targets (`mechanism_notes`, all 682, real annotation); LINCS inferred reversal (6 conditions, not in evidence.csv) | Targets yes; LINCS not wired | hypothesized (targets); predicted only with a computed LINCS row |
| Resistance suppression | none in repo | No | hypothesized, literature citation required |
| Dose sparing | none; DrugComb dose-response matrices would apply to cancer only | No | hypothesized, literature citation required |
| Toxicity mitigation | none; OptimusKG `withdrawn` and `contraindicated` are single-drug safety flags, not mitigation | No | hypothesized, literature citation required |

DRACO and RepurposeDrugs are not rows in this matrix on purpose: DRACO is a pair-rationale prior, and RepurposeDrugs and AACT feed the per-drug and pair-trial components.

## Antagonism and stacked-toxicity screen
No antagonism or drug-drug interaction source exists in the repo and no such screen is implemented [repo]. The only real toxicity-related fields are per-drug (`OptimusKG_withdrawn`, `OptimusKG_contraindicated` from `gates_enrichment.OptimusKGIndex.assess_drug_disease`). Until a pair-level source is loaded (for example a drug-drug interaction database or DrugComb antagonism scores below the synergy threshold), the screen must report "not evaluated" for every candidate, never "no flag".

## Rule for the ranking and the viewer
A lane tag of `demonstrated` requires a named measured record whose context matches the indication; a DrugComb cancer cell-line score is never `demonstrated` for a non-oncology indication. Oncology-derived scores shown for non-oncology indications must carry an explicit "extrapolated from oncology cell-line or oncology-dominated training data" label.
