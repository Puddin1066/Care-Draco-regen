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
