#!/usr/bin/env python3
"""Therapeutic coherence: is the partner a drug the patient would take anyway?

The sharper statement of the programme's own filter from the start - a
mechanistic justification for a condition with no real standard of care. The screens
are catching up to it.

The defect this fixes. Screen 5 ranked duloxetine + fluvoxamine first on the size of
the exposure change, with nothing in the pipeline asking whether a patient would want
both drugs. The interaction screen had the same hole: in four of its five candidates
the partner had no business being in the indication. Mechanism plus exposure rise is
not a product.

The test. Not "do both drugs share a disease" - duloxetine and fluvoxamine do, and
you would still never co-prescribe them. The test is whether the INHIBITOR is studied
in the condition INDEPENDENTLY of the substrate. A partner that only ever appears in
that condition alongside the substrate is there to raise exposure, not to treat.

Three tiers, and they are scored, not hard-filtered. The reason is empirical and is in
the write-up: Nuedexta, a real approved product, is a booster combination, so a hard
coherence gate would delete one of our own benchmarks. See `validate_against(...)`.

  therapeutic - both components are independently studied in a shared condition.
                The partner is a drug the patient would plausibly take anyway.
                This is Auvelity's shape: bupropion treats depression on its own.
  booster     - the substrate is studied in the condition, the inhibitor is not,
                except alongside the substrate. This is Nuedexta's shape: quinidine
                has no business in pseudobulbar affect except to block CYP2D6.
  unclear     - no shared condition in the trial record at all.

Source: ClinicalTrials.gov conditions, via screen2_trials_coadmin.json. The Orange Book
carries no indications, Drugs@FDA carries none in the files held here, and the labels
that would give approved indications are on accessdata.fda.gov and dailymed, both
blocked from this environment. So "studied in" is a proxy for "approved for", and it is
a loose one: a trial is not an approval, and absence from the trial record is not
absence of use.
"""
from collections import defaultdict

# A trial condition that names no disease. Without this filter every pair looks
# coherent, because phase 1 studies in healthy volunteers and dedicated interaction
# studies are recorded as "conditions" and almost every drug has them. Nuedexta was
# the proof: its only shared condition with dextromethorphan was "healthy".
NOT_A_DISEASE = {
    "healthy", "healthy subjects", "healthy volunteers", "healthy adults",
    "healthy participants", "healthy adult subjects", "healthy male subjects",
    "healthy volunteer", "normal volunteers", "drug interaction",
    "drug interactions", "drug-drug interaction", "drug-drug interactions",
    "pharmacokinetics", "pharmacokinetic", "pharmacokinetics of drugs",
    "bioequivalence", "bioavailability", "drug metabolism", "cyp2d6",
    "pharmacogenetics", "pharmacodynamics", "safety", "tolerability",
    "safety and tolerability", "drug safety", "adherence", "compliance",
    "anesthesia", "surgery", "healthy aging", "volunteers", "no condition",
    "not applicable", "none", "other", "drug effect", "drug use",
}


def _is_disease(cond):
    c = cond.strip().lower()
    if c in NOT_A_DISEASE:
        return False
    # a bare "healthy ..." label is a volunteer study, not an indication
    return not c.startswith("healthy")


def profiles(coadmin_pairs, normalise):
    """Per drug: the conditions it appears in, and which partner each came from.

    Keeping the partner lets a condition be attributed to the drug independently of
    any one co-administered partner, which is the whole point of the test.
    """
    by_drug = defaultdict(lambda: defaultdict(set))   # drug -> condition -> partners
    for row in coadmin_pairs:
        comps = [normalise(c) for c in row["pair"].split("+")]
        if len(comps) != 2:
            continue
        conds = {c.strip().lower() for st in row.get("studies", [])
                 for c in (st.get("conditions") or []) if c and c.strip()}
        conds = {c for c in conds if _is_disease(c)}
        a, b = comps
        for cond in conds:
            by_drug[a][cond].add(b)
            by_drug[b][cond].add(a)
    return by_drug


def _independent_conditions(by_drug, drug, excluding):
    """Conditions this drug is studied in, other than only alongside `excluding`."""
    out = set()
    for cond, partners in by_drug.get(drug, {}).items():
        if partners - {excluding}:
            out.add(cond)
    return out


def check(by_drug, a, b, inhibitor=None, substrate=None):
    """Returns (tier, score, detail)."""
    ia = _independent_conditions(by_drug, a, b)
    ib = _independent_conditions(by_drug, b, a)
    shared_independent = sorted(ia & ib)

    if shared_independent:
        return "therapeutic", 6, {
            "shared_conditions_both_studied_in": shared_independent[:8],
            "n": len(shared_independent),
            "reading": "both components are studied in a shared condition without each "
                       "other, so the partner is plausible therapy in its own right",
        }

    # no independently shared condition: is one of them a booster?
    if inhibitor and substrate:
        sub_alone = _independent_conditions(by_drug, substrate, inhibitor)
        inh_alone = _independent_conditions(by_drug, inhibitor, substrate)
        if sub_alone and not (inh_alone & sub_alone):
            return "booster", 2, {
                "substrate_conditions": sorted(sub_alone)[:6],
                "inhibitor_conditions": sorted(inh_alone)[:6],
                "reading": "the inhibitor is not studied in the substrate's conditions "
                           "except alongside it, so it looks present to raise exposure "
                           "rather than to treat. That is Nuedexta's shape, which is a "
                           "real product, so this is scored and not excluded.",
            }
    return "unclear", 0, {"reading": "no shared condition in the trial record"}


def coverage(by_drug):
    return {
        "source": "ClinicalTrials.gov conditions via screen2_trials_coadmin.json",
        "drugs_with_a_condition_profile": len(by_drug),
        "proxy_warning": "'studied in' stands in for 'approved for'. The Orange Book "
                         "carries no indications and the label sources that do "
                         "(accessdata.fda.gov, dailymed) are blocked from this "
                         "environment. A trial is not an approval, and absence from "
                         "the trial record is not absence of use.",
        "scored_not_filtered": "A hard coherence gate removes Nuedexta, an approved "
                               "marketed product, because it is a booster combination. "
                               "That is the empirical reason this is a score.",
    }
