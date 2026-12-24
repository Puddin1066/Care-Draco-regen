"""The unmet-need column, computed rather than judged.

The problem it fixes: of 2,322 ranked candidates only 5 had an unmet-need
score, all 5 assigned by hand, so weighting unmet need changed almost nothing
and the "unmet-need-heavy" ranking was a trial-light ranking wearing another
name. Fifty more judged scores would only make a smaller version of that.

Why not the Orange Book. Checked, not assumed: products.txt carries
Ingredient, dosage form, applicant, strength and approval date and NO
indication field, and Drugs@FDA carries none either. The 2,892 patent use
codes carry a code and no text, and the text is not in the download. So "how
many approved products treat this condition" cannot be derived from them at
all, however convenient that would have been.

What is used instead. A phase 4 trial runs after approval, so for a condition
the count of DISTINCT ACTIVE INGREDIENTS appearing in its phase 4 studies is a
computable measure of how much approved therapy it already has. 36,293 phase 4
interventional studies were pulled from ClinicalTrials.gov for this.

What that proxy gets wrong, and it is stated in the write-up rather than
buried: a drug studied off-label in phase 4 counts as therapy for that
condition when it is not approved for it, which inflates the count; and a drug
approved long ago and never studied again does not appear, which deflates it.
It measures approved therapy in active clinical use, which is close to what
"standard of care" means but is not the same as an approval.

The distinction the count alone cannot make, and it matters: an indication
with many late-phase trials and no approved therapy is a FAILED indication,
not an untouched one. Those are scored apart.
"""

import json
import os
import re
import sys

ROOT = os.environ.get("CARE_DATA_ROOT", "/mnt/project-files")
OUT = os.path.join(ROOT, "scoring-grid", "output")

# Conditions that are not diseases. Every drug has trials in these, so they
# would make every candidate look well served. Screen 5 hit the same problem
# with its coherence gate: before healthy volunteers were excluded, every pair
# looked coherent.
NOT_A_DISEASE = {
    "healthy", "healthy volunteers", "healthy adults", "healthy subjects",
    "healthy participants", "pharmacokinetics", "pharmacokinetics of drug",
    "drug interaction", "drug interactions", "drug-drug interaction",
    "bioequivalence", "quality of life", "drug", "safety", "adherence",
    "anesthesia", "pharmacodynamics", "healthy volunteer", "normal volunteers",
}

SALT_SUFFIXES = [
    "hydrochloride", "hydrobromide", "hydroiodide", "sulfate", "sulphate",
    "phosphate", "maleate", "fumarate", "tartrate", "bitartrate", "citrate",
    "succinate", "acetate", "mesylate", "besylate", "tosylate", "napsylate",
    "pamoate", "palmitate", "stearate", "oxalate", "nitrate", "lactate",
    "gluconate", "carbonate", "bicarbonate", "chloride", "bromide", "iodide",
    "sodium", "potassium", "calcium", "magnesium", "meglumine", "trometamol",
    "tromethamine", "dihydrate", "monohydrate", "anhydrous", "trihydrate",
    "valerate", "propionate", "dipropionate", "furoate", "xinafoate",
    "embonate", "edisylate", "camsylate", "esylate", "isethionate",
    # Added after the substitution column could not score either
    # dextromethorphan benchmark: the Orange Book lists it only as
    # DEXTROMETHORPHAN POLISTIREX, an ion-exchange resin complex, and
    # "polistirex" was not being stripped.
    "polistirex", "polygalacturonate", "teoclate", "hyclate", "besilate",
    "mesilate", "dimesylate", "hemihydrate", "glucoheptonate", "edetate",
    "aspartate", "orotate", "saccharate", "xinafoate", "undecylenate",
]


def norm_ingredient(name):
    """Strip salts and adornments to a base ingredient name."""
    s = (name or "").upper()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^A-Z ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    words = s.split()
    while words and words[-1].lower() in SALT_SUFFIXES:
        words.pop()
    return " ".join(words)


def norm_condition(c):
    s = (c or "").lower().strip()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"[.,;:]+$", "", s)
    return s


def load_vocabulary():
    """Approved US active ingredients, from the Orange Book product file.

    This is the vocabulary used to find real ingredients inside the free-text
    intervention names a trial registry carries, which run to things like
    "Polyene phosphatidylcholine injection 930 mg QD".
    """
    vocab = set()
    path = os.path.join(ROOT, "care-pipeline/fto/data/products.txt")
    with open(path, encoding="utf-8", errors="replace") as fh:
        next(fh)
        for line in fh:
            parts = line.split("~")
            if not parts:
                continue
            for ing in parts[0].split(";"):
                base = norm_ingredient(ing)
                if len(base) >= 5 and " " not in base:
                    vocab.add(base)
    return vocab


def drugs_in(text, vocab):
    """Which approved ingredients a free-text intervention name mentions."""
    s = norm_ingredient(text)
    if not s:
        return set()
    if s in vocab:
        return {s}
    found = set()
    for word in s.split():
        if word in vocab:
            found.add(word)
    return found


def build_condition_index(vocab):
    """condition -> distinct approved ingredients studied in it at phase 4."""
    path = os.path.join(OUT, "phase4_studies.json")
    data = json.load(open(path))
    index = {}
    for study in data["studies"]:
        ings = set()
        for d in study.get("drugs") or []:
            ings |= drugs_in(d, vocab)
        for c in study.get("conditions") or []:
            key = norm_condition(c)
            if not key or key in NOT_A_DISEASE:
                continue
            # Index the condition even when no intervention matched the
            # vocabulary. Indexing only conditions that HAVE approved therapy
            # drops the strongest unmet-need signal there is, by turning
            # "nothing approved" into missing data. That was the first
            # version's bug and it inverted the column: no candidate could
            # score above 75, because a condition with no approved therapy
            # simply was not there to be found.
            e = index.setdefault(key, {"ingredients": set(), "n_studies": 0})
            e["ingredients"] |= ings
            e["n_studies"] += 1
    return {
        k: {"n_ingredients": len(v["ingredients"]), "n_studies": v["n_studies"],
            "ingredients": sorted(v["ingredients"])[:40]}
        for k, v in index.items()
    }, data["n_studies"]


def late_phase_index():
    """condition -> late-phase trial count, from the co-administration corpus.

    Used only to tell a failed indication from an untouched one. It is the
    combination corpus, so it under-counts monotherapy work in a condition;
    it is a floor, not a census.
    """
    path = os.path.join(ROOT, "care-pipeline/screens/screen2_trials_coadmin.json")
    data = json.load(open(path))
    index = {}
    for row in data["pairs"]:
        for s in row.get("studies") or []:
            phases = s.get("phases") or []
            if not any(p in ("PHASE2", "PHASE3") for p in phases):
                continue
            for c in s.get("conditions") or []:
                key = norm_condition(c)
                if not key or key in NOT_A_DISEASE:
                    continue
                index[key] = index.get(key, 0) + 1
    return index


# Bands follow the project's own unmet-need scale, restated as counts:
#   100 nothing approved and no standard of care
#    85 tried and failed: late-phase work, still nothing approved
#    75 one approved ingredient, so a named gap has no product
#    50 two or three, the add-on step has no product
#    25 four to nine, condition well served
#     0 ten or more, crowded
def score_condition(n_ingredients, late_phase):
    if n_ingredients == 0:
        return (85, "late-phase work but no approved therapy in use: a failed "
                    "indication, not an untouched one") if late_phase >= 5 else \
               (100, "no approved therapy appears in phase 4 use")
    if n_ingredients == 1:
        return 75, "one approved ingredient in phase 4 use"
    if n_ingredients <= 3:
        return 50, f"{n_ingredients} approved ingredients in phase 4 use"
    if n_ingredients <= 9:
        return 25, f"{n_ingredients} approved ingredients in phase 4 use"
    return 0, f"{n_ingredients} approved ingredients in phase 4 use, crowded"


def candidate_conditions():
    """condition -> how many of the pair's OWN studies were in that condition.

    The count matters. A pair's unmet-need score should describe the
    indication it would actually be developed for, which is where the pair
    itself has been studied most, not whichever of its twenty condition
    strings happens to be the most obscure. Taking the most unmet condition
    makes any pair with one rare string look maximally unmet.
    """
    out = {}

    def add(pair, conds):
        key = "+".join(sorted(p.strip().upper() for p in pair.split("+") if p.strip()))
        d = out.setdefault(key, {})
        for c in conds or []:
            k = norm_condition(c)
            if k and k not in NOT_A_DISEASE:
                d[k] = d.get(k, 0) + 1

    t = json.load(open(os.path.join(
        ROOT, "care-pipeline/screens/screen_intersection_final.json")))
    for row in t["pool"]:
        for s in row.get("studies") or []:
            add(row["pair"], s.get("conditions") or [])

    s4 = json.load(open(os.path.join(ROOT, "patent-screen/output/stage4.json")))
    for row in s4["pairs"]:
        add(row["pair"], (row.get("coherence") or {}).get("trial_conditions") or [])

    return out


def main():
    vocab = load_vocabulary()
    print(f"ingredient vocabulary: {len(vocab)} approved US actives")

    index, n_phase4 = build_condition_index(vocab)
    print(f"phase 4 studies read: {n_phase4}")
    print(f"conditions with at least one approved ingredient: {len(index)}")

    late = late_phase_index()
    conds = candidate_conditions()
    print(f"candidates carrying a usable condition: {sum(1 for v in conds.values() if v)}")

    scored = {}
    absent = set()
    for pair, cs in conds.items():
        if not cs:
            continue
        rated = []
        for c, own_studies in cs.items():
            e = index.get(c)
            if e is None:
                # The string came from a trial record, so the condition is
                # real. Absent from the phase 4 corpus means no approved
                # therapy is in phase 4 use under that name. The naming risk
                # is stated in proxy_limits and not hidden: the same disease
                # may appear in phase 4 under a different string.
                absent.add(c)
                n_ing, n_p4, by_name = 0, 0, False
            else:
                n_ing, n_p4, by_name = e["n_ingredients"], e["n_studies"], True
            s, why = score_condition(n_ing, late.get(c, 0))
            rated.append({
                "condition": c,
                "score": s,
                "why": why,
                "n_ingredients": n_ing,
                "n_phase4_studies": n_p4,
                "late_phase_trials": late.get(c, 0),
                "pairs_own_studies_here": own_studies,
                "found_in_phase4_corpus": by_name,
            })
        # The column takes the PRINCIPAL indication: where this pair has been
        # studied most. The most unmet condition is carried alongside as an
        # upside flag, never as the score.
        principal = max(rated, key=lambda r: (r["pairs_own_studies_here"],
                                              r["n_phase4_studies"]))
        most_unmet = max(rated, key=lambda r: r["score"])
        entry = dict(principal)
        entry["n_conditions_considered"] = len(rated)
        if most_unmet["condition"] != principal["condition"]:
            entry["most_unmet_condition"] = {
                "condition": most_unmet["condition"],
                "score": most_unmet["score"],
                "why": most_unmet["why"],
                "found_in_phase4_corpus": most_unmet["found_in_phase4_corpus"],
            }
        scored[pair] = entry

    result = {
        "name": "unmet need, computed from approved therapy in phase 4 use",
        "sources": {
            "phase4": "ClinicalTrials.gov API v2, 36,293 phase 4 interventional studies",
            "vocabulary": "Orange Book products.txt ingredient column",
            "late_phase": "the project's own co-administration trial corpus",
        },
        "why_not_the_orange_book": (
            "Neither products.txt nor Drugs@FDA carries an indication field, "
            "and the 2,892 patent use codes carry a code with no text, so no "
            "count of approved products per condition can be derived from them."
        ),
        "proxy_limits": [
            "a drug studied off-label in phase 4 counts as therapy for that "
            "condition although it is not approved for it, inflating the count",
            "a drug approved long ago and never studied again does not appear, "
            "deflating the count",
            "it measures approved therapy in active clinical use, which is near "
            "to standard of care but is not an approval",
            "the late-phase counts come from the combination corpus only, so "
            "they are a floor on how much a condition has been tried",
        ],
        "counts": {
            "ingredient_vocabulary": len(vocab),
            "phase4_studies": n_phase4,
            "conditions_indexed": len(index),
            "candidates_with_a_condition": sum(1 for v in conds.values() if v),
            "candidates_scored": len(scored),
            "principal_indication_rule": "the condition where the pair itself was studied most",
            "condition_strings_absent_from_phase4": len(absent),
        },
        "band_distribution": _bands(scored),
        "scores": scored,
    }
    with open(os.path.join(OUT, "unmet_need.json"), "w") as fh:
        json.dump(result, fh, indent=1)

    print(f"candidates scored: {len(scored)}")
    print("band distribution:")
    for s, n in sorted(result["band_distribution"].items(), key=lambda kv: -int(kv[0])):
        print(f"  {s:>4}: {n}")
    return result


def _bands(scored):
    out = {}
    for v in scored.values():
        k = str(v["score"])
        out[k] = out.get(k, 0) + 1
    return out


if __name__ == "__main__":
    main()
