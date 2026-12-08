# Matched discovery-lane pilot · 2026-12-08

Public sources and benchmark methods only. This is a capped retrieval pilot, not a systematic review, independent model validation, or a treatment recommendation. It uses the three previously specified clinical scopes, but broad discovery terms require manual filtering for obesity, CKD etiology, and alcohol endpoints.

## Retrieval and disposition

- Ran the pinned `study_search.py` on each indication with `--limit 5`, both sources. All calls succeeded; three fixture tests passed. PubMed totals OA/CKD/AUD: 1,181/1,304/319. ClinicalTrials.gov totals: 1,086/1,113/393. The 30 returned records were reviewed as a first page, not counted as triplets. The first pages frequently returned rehabilitation, psychosocial or single-drug/background-treatment records.
- Matched PubMed comparison on the same day used the script's title/abstract indication, combination and trial terms, plus the pharmacotherapy filter below. Same cap (5 per indication, relevance order) in both arms; subgroup arm adds just the subgroup modifier. Reviewed the same capped pages. Total hits before the cap were 253/653/130 for base and 2/22/5 for subgroup. Base returned 15 records, subgroup 12, with two shared (both AUD). API elapsed 17.57 s vs 16.67 s across the three cases, excluding manual review time, which was not timed; do not report candidates per review-hour.
- **Positive public AUD example:** both paths retrieved [PMID 38597214](https://pubmed.ncbi.nlm.nih.gov/38597214/), a randomized three-arm phase II trial reporting an alcohol-consumption signal for extended-release prazosin plus cyproheptadine versus placebo. Neither constituent was tested alone, and the sex-specific thresholds in a drinking-risk subgroup do not establish a treatment-by-sex interaction. The [FDA Drugs@FDA record for extended-release Minipress XL](https://www.accessdata.fda.gov/scripts/cder/daf/index.cfm?event=overview.process&ApplNo=019775) is discontinued in openFDA; marketed prazosin entries in that exact-ingredient query were oral capsules. Exact trial formulation and patent/exclusivity are not cleared; do not substitute capsules and assume comparable human evidence. Example stays outside the submission shortlist.
- **Subgroup lane added evidence, not a candidate.** It surfaced the [CONFIDENCE sex analysis](https://academic.oup.com/ndt/article/41/11/2042/8551333), linked to a [three-arm diabetic CKD trial](https://www.nejm.org/doi/10.1056/NEJMoa2410659). Women had a larger UACR reduction across arms; treatment-by-sex interaction for the combination was not established (p=0.46). This is established-indication CKD research and a surrogate endpoint, not a new dual-generic candidate or evidence in non-diabetic CKD. No qualifying knee or AUD addition from the subgroup page.
- **Foreign label lane:** [Health Canada's Arthrotec monograph](https://pdf.hres.ca/dpd_pm/00074559.PDF) identifies diclofenac plus misoprostol, a known arthritis NSAID plus gastroprotection, not two repurposed mechanisms. EMA [Kerendia](https://www.ema.europa.eu/en/medicines/human/EPAR/kerendia) and [Jardiance](https://www.ema.europa.eu/en/medicines/human/EPAR/jardiance) are individual product records, not evidence of authorization for a combination product. EMA's [AUD guidance](https://www.ema.europa.eu/en/documents/scientific-guideline/guideline-development-medicinal-products-treatment-alcohol-dependence_en.pdf) is not an approval. Targeted checks, not exhaustive registry coverage; no additions.
- **DRACO lane:** checked released tables at [pinned upstream commit](https://github.com/jke20/DRACO-Drug-combinAtion-for-COnditions/tree/fc3373bc576e3e8c8da24405340783fbb89414d0/final_result_tables_mapping), not fresh inference. Threshold-table coverage: knee D020370 11 rows, CKD D051436 34 and diabetic nephropathy D003928 7 (do not add as distinct populations), AUD D000437 15. Exact AUD example appears in both orderings in the trial-conditioned table at the same published score and in neither the threshold nor top-three table. This is overlap with a trial-derived input list, not an independently discovered or clinically validated prediction. For a safety control, the diabetic-nephropathy top three include aliskiren plus losartan; [FDA labeling](https://www.accessdata.fda.gov/drugsatfda_docs/label/2025/020386s069lbl.pdf) contraindicates that coadministration in diabetes. No novel qualifying addition in this capped check. Neither a published score nor an absence from these tables establishes efficacy or no effect.

## Reproduce the matched PubMed pass

Use ESearch with `db=pubmed`, `retmax=5`, `sort=relevance`, `retmode=json` and ESummary for resulting PMIDs; searches used the literal names knee osteoarthritis, chronic kidney disease, alcohol use disorder. Base term:
```
"<indication>"[tiab] AND
(combin*[tiab] OR "add-on"[tiab] OR adjunct*[tiab] OR factorial[tiab]) AND
(clinical trial[pt] OR randomiz*[tiab] OR randomis*[tiab] OR "controlled trial"[tiab]) AND
(pharmacotherap*[tiab] OR "drug combinations"[mh] OR "drug therapy"[sh] OR "Drug Therapy, Combination"[mh])
```
Subgroup adds:
```
AND ((sex[tiab] OR gender[tiab] OR women[tiab] OR female[tiab])
     AND (interaction[tiab] OR subgroup*[tiab] OR stratifi*[tiab]))
```
Search date and ranking matter. One relevant abstract indexing under subgroup terminology is not itself evidence of effect modification. Inspect interactions and supplemental material. Compare from the same exact indication, eligibility rules and dated review budget before extrapolating.

## Separate women-specific scope

A [U.S. MEPS analysis](https://www.valueinhealthjournal.com/article/S1098-3015%2816%2900423-X/fulltext) estimates about $4.26B/year in unadjusted direct healthcare spending for endometriosis broadly; a [commercial claims study](https://pmc.ncbi.nlm.nih.gov/articles/PMC5859693/) corroborates elevated per-person direct costs. This supports investigating the separate [Other High-Cost Condition](https://regendrugschallenge.org/faqs/) route. It is not a current pain-specific national cost estimate or confirmation of ReGen eligibility, and this scope was not included in the matched pilot.

**Decision:** use indication-first human evidence as the intake, subgroup as a second pass, foreign records for labeling and safety, and fixed DRACO as a nomination/baseline layer only. No submission-ready pair from these capped lanes. Freeze a drug-specific query, widen review, include eligibility before model ordering, and run fresh DRACO separately with known/trial-derived triplets flagged.
