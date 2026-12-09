# CARE Phase 1 — clinically supported generic singleton opportunities

This supersedes the pair-first screen for initial discovery. No therapeutic enhancer library, DRACO, CombDNF, TxGNN, combination enumeration, training or numerical ranking in Phase 1.

## Sources
- RePairDB v1 DOI 10.17632/8wjx8yb55n.1: https://data.mendeley.com/datasets/8wjx8yb55n/1 . Acquire original dataset and guide; preserve original columns and identifiers.
- Orange Book: https://www.fda.gov/drugs/drug-approvals-and-databases/orange-book-data-files . Products.txt, patent.txt, exclusivity.txt, snapshot date. ANDA type A, active RX/OTC, preserve route/formulation and product numbers; verify standalone product. No split of fixed combinations into purported standalone approvals.
- FDA label bulk and Drugs@FDA: https://open.fda.gov/data/downloads/ . Label indications, application numbers, source dates. DrugCentral https://www.drugcentral.org/download is a supplementary curated crosswalk, not definitive FDA evidence.
- ReGEN: https://regendrugschallenge.org/challenge-priorities/ and https://regendrugschallenge.org/faqs/ . Review current rules and date, cost burden and disease class, formulation, patent/exclusivity and evidence requirements. Keep evidence and status per criterion.

## Sequence
1. Acquire and hash source snapshots; record file sizes, row counts, column mapping and license. Do not claim ingestion from a URL alone.
2. Resolve ingredient identities with curated alias/identifier mappings; retain salt/route differences and unresolved matches. Normalize disease IDs and preserve population/subtype. Do not infer approval gaps from absent matches.
3. Intersect RePairDB singleton rows with verified standalone Orange Book generics. Keep original evidence fields and provenance.
4. Exclude already FDA-approved uses after label review; hold unresolved indication matches separately. Track routine off-label use independently. Geography does not determine FDA approval.
5. Verify positive human efficacy with original trial results/publications, not phase, completion or registration alone. Preserve negative efficacy and safety evidence, sample sizes, comparator, endpoints and effect sizes.
6. Assess unmet need and ReGEN criteria; preserve burden sources, SOC deficiencies and each eligibility gate. Keep commercially interesting but ReGEN-ineligible candidates separately identifiable.
7. Deliver one sortable CARE_phase1_singletons.csv (one row per ingredient/indication/population/route, with evidence aggregated); use transparent evidence/status columns rather than a weighted score. Only call candidates qualified when generic eligibility, positive human clinical evidence, unmet need and US approval gap are verified. ReGEN eligibility separate.
8. Record audit counts and unresolved/excluded rows; retain stable anchor IDs for Phase 2. No TE matching before real data acceptance.

## Status
As of 2026-12-09, source pages identified. Actual RePairDB CSV and Orange Book snapshot not accessible in current chat runtime/library. Earlier acquisition failed. FDA bulk label ingestion not verified. No populated combined Phase 1 table yet. Do not substitute synthetic records or empty table as success.
