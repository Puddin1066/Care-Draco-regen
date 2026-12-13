# CARE regulatory precedent execution ledger

**Scope:** Phase II feasibility and commercial discovery. This is separate from NIH ReGen eligibility, the anchor-only initial ReGen lane, and clinical prescribing. No website or deployment changes.

## Verified intake, December 10, 2026

- The existing `registry_intake.py` / `aact_intake.py` / `ctrdata_intake.R` are discovery inputs; `opportunity_screen/screen.py` consumes adjudicated trial labels. Do not infer evidence from their registry leads. `capital/` and the capital benchmark distinguish grants from actual expenditures. The previous `rank.py` is not a regulatory eligibility model. The site already describes the Phase II goal, not FDA authorization.
- Downloaded Health Canada DPD, FDA Orange Book, and Drugs@FDA bulk extracts. The pilot preserves raw ingredient, route/form, strength, Canadian status histories, U.S. application/product identifiers and marketing statuses. Source locators, extraction date and archive digests are attached to each record. FDA original approval dates here are application-level, not approval for an individual product, indication or proposed formulation.
- Mendeley dataset-level metadata returned the RePairDB v1 CSV listing and publisher hash; the official payload request was denied (HTTP 403). No RePairDB rows ingested; direct clinical registries and primary outcome papers remain usable. No modeling dependency added.
- Candidate gaps are a **lexical review queue**. In particular, distinct public records can represent the same product, ingredient synonym mismatches inflate the unmatched set, and two source-listed actives can be in different tablets in a co-pack. Do not call the queue fixed-dose, off-patent, novel, or clinically eligible. No rank or candidate dossier is committed here.

## Reproduce the product slice and evidence gate

Obtain the official archives from the six URLs in `regulatory/inventory.py`, preserving their bytes and the recorded UTC extraction date. Save as `hc.zip`, `hc_ap.zip`, `hc_dr.zip`, `hc_ia.zip`, `orange.zip`, and `drugsatfda.zip`. Use a new output directory in authorized private storage **outside the checkout**; do not send through public GitHub Actions.

```sh
umask 077
python -m regulatory.inventory --snapshots /private/path/snapshots --out /private/path/run-01 --date 2026-12-10
python -m regulatory.eligibility --input /private/path/adjudicated.jsonl --output /private/path/gates.jsonl --as-of 2026-12-10
python -m unittest test_regulatory_inventory test_rank test_registry_intake
(cd capital && python -m unittest test_run)
```

Inventory outputs: product rows, an unranked review queue, source/row counts and hashes. Optional `--aliases` takes a JSON array with synonym, canonical, source and verified_on. Never erase salts via a blanket string rule. Adjudication takes private JSONL, one asset/indication/formulation per record, with an `id` and `adjudication` keyed by the mandatory gates. Each gate can carry a status (pass/fail/unknown), basis, primary source list, date evidence was available, and verification date. One verified failure blocks ranking; missing, registration-only, model-only and post-cutoff observations cannot pass a gate. An all-pass machine result is a prediction based on human adjudication, not FDA authorization.

## Next checkpoints

1. Expand the dated precedent cohort to 30–50, including public approval reviews, sponsor disclosures of holds, and Phase II programs with unknown IND status or failed outcomes. Separate the evidence available at filing from later development outcomes. Family-split related programs; exclude later outcomes from input features, and retain unknown cost or regulatory status.
2. Extend the inventory to EU and national product-level sources, then resolve ingredient and presentation by verified identifier and dosage form. Follow up on no matches with independent FDA labels and withdrawn/discontinued history. Distinguish same ingredient set, equivalent finished product, indications, and actual marketing. Parks include co-packs, insufficient FDA-history resolution, absent clinical signal, and standalone Phase I expected.
3. Join actual assigned trial arms with adjudicated outcomes; run with positive, negative and inconclusive controls before commercial and clinical diligence. Keep data/GCP access, comparative exposure/CMC, and candidate-specific cost separate from prediction or study registration. Do not rank or produce positive dossiers until the hard gates are supported.

### Exact-indication cost evidence

`python -m regulatory.regen_pool --help` includes `--indication-burden`, an
optional **private** JSONL input. A row contains `indication`, `verified`,
`available_on` (ISO date), `sources` (HTTPS URLs), `geography` (`US`),
`measure` (`annual_healthcare_cost_usd`), `estimate_year`,
`annual_cost_usd` (integer or decimal string), and `method`.
Use `direct_exact` for a direct estimate for the identified condition. Use
`documented_allocation` with `parent_indication`, `indication_share`
(decimal string), `allocation_rationale`, and separately sourced support for the
overall spend and the attributable share. This is an analyst-reviewed evidence
input, not an automated evaluation of the cited studies.

No match, unsupported allocation, newer-than-cutoff evidence, or an amount at
or below $1B confers no cost-based pass. Broader condition costs do not transfer
to subtypes by name. The input hash goes into the run manifest. This affects
only the indication gate; it does not verify efficacy, eligibility of any drug,
clinical feasibility, or freedom to operate. Keep patient populations, drug
identities, screening outputs and actual evidence files out of the public repo.
See the [challenge priorities](https://regendrugschallenge.org/challenge-priorities/)
and [FAQ](https://regendrugschallenge.org/faqs/).

### ReGen program decisions

`python -m regulatory.regen_program --programs PROGRAMS.jsonl --trials TRIALS.jsonl --generics GENERICS.jsonl --indications INDICATIONS.jsonl --enhancers ENHANCERS.jsonl --as-of YYYY-MM-DD --out /tmp/private-new-output`

This is a conservative downstream decision tool. It expects **curated JSONL
exports**, not raw registry snapshots or a drop-in replay of legacy CSVs. The
four input data pools are unchanged; the program file defines which hypothesis
to assess. Every exact scope defines `indication_id`, `population_id`,
`background_id`, `comparator_id`, `endpoint_id`, and `regimen` (objects
with `generic_id`, `formulation_id`, `route_id`, `dose_schedule_id`).
These are analyst-curated stable IDs; a synonym, different route, materially
different background, subgroup, or near match does not get inferred. Endpoint
ID includes timepoint and estimand. Choose program scope before reviewing data.
Use `scope_token(program)` for the existing `regen_review` format and for
the `development_evidence` keys `exposure`, `safety`,
`target_engagement`, and `component_contribution`. Each must link this
exact scope, evidence date, HTTPS sources, a verified flag, and a supported
or concern state. Missing files or facts are not exemptions.

Programs require unique `program_id`, `effect_scale_id`, and a prespecified
positive `minimum_worthwhile_effect` on that scale. Trials repeat the exact
scope and identify `study_id`, reconciled independent `cohort_id`,
`effect_scale_id`, `status`, `design`, `outcome_kind`, `prespecified`,
and `credible_for_decision`. Use the same correctly aligned benefit-oriented
scale for point estimate and confidence interval (`effect`, `ci_low`,
`ci_high`); positive favors tested treatment. The credible flag requires
review of bias, precision, assessment timepoint, and the actual comparator.
One cohort is counted once even if two publications report it. Missing results,
imprecise results, and meaningful effects ruled out by precise estimates are
different. The rule does not perform a meta-analysis. Curated systematic RWE
may contribute when appropriate; surrogate or mechanistic evidence is retained
as context only in the conservative advance rule, not a blanket NIH exclusion.

Generic and indication rows key on their canonical IDs; enhancer rows require
`generic_ids` for the exact partners. Context rows use `verified`,
`available_on`, and `sources`. The output hashes all inputs, keeps every
decision in a private audit and limits the advance-for-review shortlist to six.
Known safety or challenge failures stop advancement; no entry is automatically
submitted. Empty shortlist does not mean no viable assets. A fixed-dose product
or novel IP is not required for this review, and neither PK plausibility nor
an Australian feasibility ranking can overrule missing clinical evidence.
See the [official criteria](https://regendrugschallenge.org/judging-criteria/).

### Open registry comparison intake

Run `python -m regulatory.open_trial_comparisons --snapshot <snapshot.json> --out <new-private-directory>`.
Repeat `--snapshot` for additional ClinicalTrials.gov v2 responses or local wrappers
with a `pages` array. Identical study records deduplicate by NCT ID; conflicting
versions require explicit resolution before a run.

Exact unique outcome-group titles may link to protocol labels automatically.
For a mismatch or a pooled treatment strategy, `--review <private-review.json>`
accepts an array whose entries have `trial_id`, zero-based `outcome_index`
(within all posted outcomes), `endpoint`, `basis`, and `groups`. Each `groups`
key is a registry outcome-group ID; its value has the exact reported `title`
and an `arms` array of exact protocol labels. A pooled outcome stays one
result. See the synthetic fixtures in `test_regulatory_open_trial_comparisons.py`.

The manifest reports distinct registry IDs separately from result rows.
The output is evidence intake, not a generic match, independent-cohort verdict,
efficacy assessment, or nomination. Keep review files, snapshots and output
outside the repo; pass adjudicated comparisons to the ReGen program screen.

### CARE Dev Program

See the [parallel ReGen and commercial workflow](../docs/CARE_DEV_PROGRAM.md).
