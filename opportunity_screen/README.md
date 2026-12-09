# CARE evidence-first opportunity screen

Run: python opportunity_screen/screen.py --input normalized_inputs --out opportunities.csv

No runtime dependencies beyond Python 3. No Actions workflow or model training required. Inputs are normalized CSV exports with stable curated ingredient/disease IDs. RePairDB original acquisition remains unresolved; never invent its schema. This is a downstream screen, not a raw-source importer.

| CSV | Columns | Meaning |
|---|---|---|
| generics.csv | drug_id,anda_evidence | Verified Orange Book ANDA evidence for each ingredient; current marketing status should be reviewed upstream |
| unmet.csv | disease_id,unmet_score,source | Human-reviewed unmet need score 0–100 and provenance |
| clinical.csv | disease_id,drug_a,drug_b,trial_id,outcome,experimental_regimen,foreign_only | drug_b blank for monotherapy; actual experimental regimen only; outcome positive/negative/unknown from reviewed human results; foreign_only yes only if all sites confirmed outside USA |
| predictions.csv (optional) | disease_id,drug_a,drug_b,model,score,source | Published model results with provenance; score preserved, not compared across models |
| us_review.csv (optional) | disease_id,drug_a,drug_b,approval_status,source | approved / not_approved_reviewed / unreviewed; source supports review of actual pair/indication |

Tier 1: positive actual pair foreign-only trial. Tier 2: positive actual pair trial anywhere. Tier 3: separate positive monotherapy evidence for both agents (at least two distinct trial IDs). Tier 4: positive monotherapy anchor and sourced model prediction. Exclude approved pair/indication. Unknown regulatory status remains explicitly unreviewed. Negative outcomes flagged and sorted behind unflagged candidates within review status. Trial IDs must be deduplicated across registries upstream. Neither registration, phase, completion, nor a model score establishes efficacy. No claim of synergy, IP novelty, patentability, or exclusivity. Candidate enumeration limited to evidence-backed monotherapies and supplied predictions, not whole generic Cartesian product.

Next: acquire and inspect RePairDB CSV and data dictionary; build verified source mappings and link results; acquire actual Orange Book; normalize international regimen evidence; validate FDA labels and prior art. Commercial readiness not established until those steps are completed.
