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

## Foreign product cohorts

With the source DPD/FDA inventory, official France BDPM tables and centralized EMA medicine JSON downloaded and verified, generate a foreign product queue:

```sh
python -m regulatory.foreign_cohorts --inventory "$WORK/inventory.jsonl" \
  --fr "$WORK/fr-bdpm" --ema "$WORK/ema-central.json" --labels "$WORK/foreign-labels.json" \
  --date 2026-12-10 --out "$WORK/foreign"
python -m regulatory.foreign_trial_link --products "$WORK/foreign/foreign-queue.jsonl" \
  --links "$WORK/foreign-links.jsonl" --out "$WORK/foreign-pairs.jsonl"
```

Foreign labels use source, id, label_url, verified_on and configuration (single, fixed_multi_active, or copack). A clinical link requires a verified label configuration, exact proposed indication (indication_id), source product identifier (source and product_id), attributable_trial_ids, verified_on and a primary regimen_source. Append the linked records to the ANDA pair JSONL before running the common screen; each adjudication record uses its source-qualified drug_id and indication ID. Do not infer clinical support from an authorization record. A U.S. ingredient set match is not formulation or indication equivalence; no name match is not proof of never-approved. The filter uses France's active-substance entries, not therapeutic fraction entries, and rejects a co-pack from the fixed-dose lane even when regulators list more than one active.

The first combined test loaded 26,717 foreign source product records, not unique assets. Four labels were reviewed as controls; two foreign product–indication pairs were independently linked to trials and fed into the same gates as the 42,442 U.S. pairs. Overall seven received source adjudications, two were excluded and zero were rankable. Unreviewed product records remain in the private queue instead of being treated as candidates or known FDA gaps. Coverage is still partial.

## Retrieve outcome evidence for adjudication

Run `python -m regulatory.trial_results --ids "$WORK/review-nct-ids.txt" --out "$WORK/trial-snapshots"` with one exact NCT identifier per line. The command queries the official registry in bounded batches, verifies IDs and retains source hashes. Use the private `results-review.jsonl` to inspect assigned arms, primary endpoint definitions and posted primary analyses; absence of a result is a publication-search task, not a negative finding. Secondary outcomes are not surfaced as primary outcomes. A listed P value, NCT citation, or an analysis field is not a finding of benefit; adjudicate matched outcomes, design, comparator and magnitude first. Cross-index by PMID when available and use an intervention/indication search as well as registry references: some primary papers do not appear under an accession-only query.

### EEA national authorization coverage

Add `--article57 "$WORK/ema-article57.xlsx"` to the foreign cohort command (requires
`openpyxl`). The workbook includes national and central records, so its rows overlap
other sources. It is an authorization list, not a census of marketed or unique
products. The importer keeps country, original active expression, route and a
snapshot-bound row locator. It omits contact fields. A pipe separates different
pharmaceutical products; commas also occur within individual substance names.
Ambiguous expressions and incomplete rows stay available for label review but
never count as confirmed combination products. Exact name matches are triage
only; historical U.S. approval, formulation, indication and eligibility still
require verification.

## Commercial defensibility gate

Candidate reviews may include a `defensibility` array. Each signal has a
`kind` (see `regulatory/defensibility.py`), `status` (verified or hypothesis),
`market`, `product_scope`, `comparator`, `finding`, `available_on`,
`verified_on` and primary `sources` (HTTPS URLs). Make product scope specific to
the proposed presentation, route and indication. Use the same comparator and
scope to evaluate a path. Trial/data rights improve execution and do not by
themselves qualify. Document gaps, demonstrated product advantage and buyer or
payer preference separately; contingent patents, anticipated exclusivity and
unbuilt formulations are hypotheses. A verified interchangeable generic blocks
that same product path. The screen emits all scoped paths, including potential
alternatives and what remains unverified. It ranks only candidates with a
supported path and all the existing clinical, safety, regulatory and cost gates.
FTO remains separate. Missing signal records are unassessed, not failed.

### Protection strategy and U.S. Orange Book context

Add `--orange-book /path/to/pinned-orange-book.zip` to the ranking command.
The decisions include a separate protection strategy, never a grant, FTO
opinion, or eligibility override. The ZIP hash identifies the snapshot; use
a snapshot available at your cutoff for retrospective work (a current ZIP
does not reconstruct historic listing, expiry, or delisting). The inventory
uses exact ingredient-string matching against the Orange Book, including
discontinued products, joining patent and exclusivity rows by application
type, application number and product number. An unmatched name does not
establish that the active moiety was never approved. Listing counts do not
establish an active claim or that it covers the proposed product or use.

Supply private curated `protection_scope` and `protection_facts` in the
review JSONL. Each fact needs the exact matching `scope`, `fact` (a name
listed in `RULES` in protection_strategy.py), `verified: true`,
`available_on`, and a nonempty list of HTTPS `sources`. Check that proposed
benefits and evidence apply to the intended formulation, route, and
population. Conflicting facts are called out, not scored away. Do not
treat an unassessed lane as feasible. Record patent claim scope and legal
status, alternate products/labels, approval and commercial outcomes in the
precedent ledger separately. Published clinical data and FDA approval are
not evidence of patent scope or sustainable pricing.

### Claim decision

Each screened pair receives `claim_decision` even when no supporting
product dossier exists yet. The algorithm does not fabricate a claim
for such rows: it returns `needs_scope` (or the failed clinical gate).
Once scoped, it evaluates the patent, licensing and statutory exclusivity
lanes separately and selects the first evidence-changing diligence action:

1. Failed development gate: stop the current case.
2. Missing scope: specify the U.S. product, route, indication, population
   and actual alternative. Keep evidence for different uses separate.
3. Pending decision-critical controlled readout: monitor before spending.
4. Equivalent approved presentation (even discontinued): verify rights
   availability before rebuilding. Approval of an equivalent form for
   another use does not establish efficacy in the target indication.
5. A practical generic substitute weakens that scope's patent business
   case. Unreviewed substitution is not evidence of no substitute.
6. Advance evidence-backed hypotheses in a deterministic priority order.
   Relative effort is an ordinal diligence stage, not a cost estimate.
   Refer viable claim concepts to counsel only after comparative advantage
   and substitution coverage are documented. FTO remains a separate review.

Additional verified scoped facts include `controlled_readout_pending`,
`equivalent_approved_form`, `practical_equivalent_substitute`,
`substitution_review_no_equivalent`, and `comparative_advantage_established`.
No route, forecast, or decision changes eligibility. Precedent links guide
review and are not legal opinions. Distinguish broad known use from a
novel narrow scope; a published broad use is not automatically disclosure
of every later formulation or patient selection.

### Define candidate product and proposed use

Run `python -m regulatory.product_scope --pairs <private-jsonl> --orange-book <frozen-zip> --foreign-controls <reviewed-controls-json> --registry <trial-snapshot-directory> --reviews <private-reviews-jsonl> --as-of YYYY-MM-DD --out <new-private-directory>`. Repeat `--registry` for multiple source snapshots. The run outputs a compressed JSONL (one record per supplied pair) and a hashed manifest.

Each record preserves the proposed use, attributable registry IDs, U.S.
ANDA dosage-form/route alternatives with strengths and application/product
references, exact foreign-label product where available, and any separate
curated scope. No arbitrary strength or route is chosen when options compete.
Match registry drug and indication names exactly and retain the actual trial
description; a registry match is not an efficacy finding, proof of the
studied formulation, or authorization. An ontology concept without an
attributable trial is not promoted to a clinical indication. Never feed
these draft scopes into eligibility as verified facts. Check route,
formulation, population and regimen against the exact study and label before
claim-level review. Keep full inventories with candidate identities private.

### Verify registered intervention and control assignments

Run `python -m regulatory.arm_review --scopes <scope-output.jsonl.gz> --registry <pinned-trial-snapshot> --as-of YYYY-MM-DD --out <new-private-directory>`. Repeat the registry argument for additional snapshots. The audit emits one row per candidate–study link for which a pinned record was retrieved. It requires matching intervention and arm cross-references, accepts an ordinary trailing strength suffix in exact drug names, and separates coassigned treatments, comparator-only exposure, a different registered condition, and unresolved roles. It retains trial eligibility, primary endpoints and arm descriptions. Registry arm links are not outcome adjudication, exact FDA product bridging or treatment advice.

### ReGen challenge lens (separate from CARE commercial ranking)

`regulatory.regen_judge.evaluate(record, cutoff)` evaluates CARE's conservative
interpretation of the [NIH announcement](https://www.nih.gov/challenges/repurposing-generic-regen-drugs-evidence-package-challenge)
and [challenge FAQ](https://regendrugschallenge.org/faqs/), not NIH numerical
weights or an official ruling. Every gate and axis needs an exact matching
product/use scope, public source, verification and date. A failed gate
precludes ranking. Missing evidence remains unknown. For combinations, only
mark the generic, protection and existing-formulation gates passed if each
ingredient and the exact regimen satisfy the relevant rules; assess human
efficacy of the combination, not evidence for the ingredients in isolation.
Validate off-label prevalence separately from whether the use is cited in
a guideline. Do not read a registry arm match as a positive human result.
For unpublished or speculative findings, separately review NIH disclosure
terms before any registration or submission.

### Apply the ReGen screen to the frozen pool

Run `python -m regulatory.regen_pool --scopes <product-output.jsonl.gz> --arm-audit <arm-output.jsonl.gz> --orange-book <frozen-zip> --trial-results <verified-results.jsonl> --reviewed <optional-private-keyed-overlays.jsonl> --as-of YYYY-MM-DD --out <new-private-directory>`.
Repeat the results argument for additional snapshots. Each manual overlay
contains a unique `candidate_key` and a scoped `evidence` object for the
ReGen rubric. The original scope is preserved if a clinical proposal is
narrower than the source disease anchor. The output contains a row per
pair and a separate deterministic evidence-review queue, not a prize rank.
Exact matches to a conservative subset of NIH priority names can satisfy
the burden gate. Orange Book listings are context flags, not a decision
on patent or exclusivity applicability. A randomized arm match with posted
primary data prioritizes reading; it is neither positive nor negative by
itself. Missing registry snapshots and uncertain condition mappings remain
unresolved. No candidate identities or private assessment outputs belong
on the public repository.

### Trial feasibility and execution gates

Run `python -m regulatory.trial_plan --reviews <private-scoped-evidence.jsonl> --as-of YYYY-MM-DD --out <new-private-directory>`.
Facts cannot be borrowed from another drug, dose form or population. The
planner can stop the current scope, wait for a matching trial, review
existing data, identify an exposure/safety bridge, or move to a protocol
concept. It does not approve enrollment, place orders, or contact sites.

For low-capital planning, submit scoped readout options with measurement
type, role, clinical fit and dated evidence. Patient-relevant outcomes and
surrogates independently accepted for that decision can be primary options.
An exploratory blood or imaging result is not a shortcut to a clinical
benefit claim. Readout burden is ordinal, not a cost estimate: confirm
sites, adherence, duration, qualified assay logistics, and real quotes.
The sample-size helper is an illustrative equal-allocation, continuous
parallel-superiority normal approximation with sourced threshold, SD,
two-sided alpha, power and attrition, not a validated SAP. For crossover,
event, time-to-event, clustered, repeated-measures or adaptive designs,
use an appropriate independent biostatistical design and analysis.
Budget output requires sourced fixed and per-participant costs and stated
contingency; no invented inputs. Keep sponsor/regulatory status and ethics,
supply, safety, site and financing work packages separate from design.
See FDA's [IND exemption criteria](https://www.fda.gov/drugs/investigational-new-drug-ind-application/ind-application-procedures-exemptions-ind-requirements)
and [ICH development guidance links](https://www.fda.gov/drugs/guidances-drugs/guidance-documents-rare-disease-drug-development).
