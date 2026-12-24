"""The substitution column, computed rather than judged.

The question behind it, which came from the programme's owner and is the
sharpest thing said about
this programme: why a pharmacy benefit manager cannot simply substitute two loose
prescriptions for the combination product. Discontinuation among real
combination products concentrates exactly where it can.

A SCORE AND NEVER A GATE. His dose-separability observation was turned into a
hard gate once already, and testing showed the gate explained only 5 of the 25
real survivors and that Auvelity itself fails it. So the four factors below
add up to a score, no factor can exclude a candidate, and nothing here acts
like a pass-fail test.

Computed from the Orange Book's dosage form, route and strength fields plus
the project's own trial corpus. Each factor is a claim about what the loose
components can and cannot do today, derived from what is actually marketed.
"""

import json
import os
import re

ROOT = os.environ.get("CARE_DATA_ROOT", "/mnt/project-files")
OUT = os.path.join(ROOT, "scoring-grid", "output")

NON_RETAIL_ROUTES = {
    "INJECTION", "INTRAVENOUS", "SUBCUTANEOUS", "INTRAMUSCULAR",
    "INTRATHECAL", "INTRAVITREAL", "INTRA-ARTERIAL", "EPIDURAL",
    "INTRAOCULAR", "INTRAPERITONEAL", "INFILTRATION", "IRRIGATION",
}

MODIFIED_RELEASE = ("EXTENDED RELEASE", "DELAYED RELEASE", "CONTROLLED RELEASE",
                    "SUSTAINED RELEASE", "FILM, EXTENDED RELEASE")


# Salt stripping must match the rest of the project, or products.txt's
# a product file's salt-form name never joins to a candidate's base name. The
# first run of this column skipped 2,555 of 4,058 pairs for exactly that.
_SALTS = None


def norm(name):
    global _SALTS
    if _SALTS is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_un", os.path.join(os.path.dirname(__file__), "unmet_need.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _SALTS = mod.norm_ingredient
    return _SALTS(name)


def load_forms():
    """ingredient -> the dosage forms, routes and strengths actually marketed."""
    forms = {}
    path = os.path.join(ROOT, "care-pipeline/fto/data/products.txt")
    with open(path, encoding="utf-8", errors="replace") as fh:
        next(fh)
        for line in fh:
            p = line.split("~")
            if len(p) < 5:
                continue
            ingredients = [norm(i) for i in p[0].split(";")]
            df_route = (p[1] or "").upper()
            df, _, route = df_route.partition(";")
            strength = (p[4] or "").strip()
            # Single-ingredient products only: a product that is already a
            # combination says nothing about what the loose components give.
            if len(ingredients) != 1:
                continue
            ing = ingredients[0]
            if not ing:
                continue
            e = forms.setdefault(ing, {"forms": set(), "routes": set(),
                                       "strengths": set()})
            e["forms"].add(df.strip())
            e["routes"].add(route.strip())
            if strength:
                e["strengths"].add(strength)
    return forms


def _has_modified_release(fs):
    return any(any(m in f for m in MODIFIED_RELEASE) for f in fs)


def _only_non_retail(routes):
    oral = {r for r in routes if r in ("ORAL", "SUBLINGUAL", "BUCCAL")}
    return bool(routes) and not oral and bool(routes & NON_RETAIL_ROUTES)


def _n_strengths(strengths):
    return len(strengths)


def score_pair(a, b, forms, loose_practice):
    """Four factors, additive, 0 to 100. Higher means harder to substitute."""
    fa = forms.get(a)
    fb = forms.get(b)
    if not fa or not fb:
        return None, {"reason": "one or both components are not marketed alone, "
                               "so what the loose pair can give is unknown"}

    factors = {}
    score = 0

    # 1. Release-profile headroom. If neither component is sold in a modified
    # release form, a combination can offer a profile two loose prescriptions
    # cannot reproduce. If both already come modified-release, the prescriber
    # can assemble it today.
    mr_a, mr_b = _has_modified_release(fa["forms"]), _has_modified_release(fb["forms"])
    if not mr_a and not mr_b:
        factors["release_headroom"] = (30, "neither component is marketed in a "
                                           "modified-release form, so a release "
                                           "profile is available to own")
        score += 30
    elif mr_a != mr_b:
        factors["release_headroom"] = (15, "one component already comes in a "
                                           "modified-release form")
        score += 15
    else:
        factors["release_headroom"] = (0, "both components already come in "
                                          "modified-release forms")

    # 2. Channel. Where a component is not dispensed through retail pharmacy at
    # all, no benefit manager adjudicates the switch.
    if _only_non_retail(fa["routes"]) or _only_non_retail(fb["routes"]):
        factors["channel"] = (25, "a component is not dispensed through retail "
                                  "pharmacy, so no benefit manager adjudicates")
        score += 25
    else:
        factors["channel"] = (0, "both components are retail oral products")

    # 3. Is the loose combination already what happens? Generalises a finding
    # this project reached by hand on one pair: where two loose prescriptions
    # ARE the standard of care, the product is defending nothing.
    n = loose_practice.get(pair_key(a, b), 0)
    if n == 0:
        factors["loose_use"] = (25, "no record of the loose pair in routine "
                                    "post-approval use")
        score += 25
    elif n <= 3:
        factors["loose_use"] = (15, f"the loose pair appears in {n} post-approval "
                                    "studies")
        score += 15
    elif n <= 10:
        factors["loose_use"] = (5, f"the loose pair appears in {n} post-approval "
                                   "studies, so co-prescription is familiar")
        score += 5
    else:
        factors["loose_use"] = (0, f"the loose pair appears in {n} post-approval "
                                   "studies: co-prescribing it is already practice")

    # 4. Strength granularity. Many marketed strengths make any ratio easy to
    # assemble from loose tablets; few make it hard. Scored, never a gate: the
    # tested version of this as a gate explained only a fifth of the real
    # survivors and excluded Auvelity itself.
    least = min(_n_strengths(fa["strengths"]), _n_strengths(fb["strengths"]))
    if least <= 2:
        factors["strength_granularity"] = (20, f"the narrower component has "
                                               f"{least} marketed strengths, so "
                                               "a ratio is hard to assemble loose")
        score += 20
    elif least <= 5:
        factors["strength_granularity"] = (10, f"the narrower component has "
                                               f"{least} marketed strengths")
        score += 10
    else:
        factors["strength_granularity"] = (0, f"the narrower component has "
                                              f"{least} marketed strengths, so "
                                              "any ratio can be assembled loose")

    return min(100, score), {
        "factors": {k: {"points": v[0], "why": v[1]} for k, v in factors.items()},
        "components_marketed_alone": True,
    }


def pair_key(a, b):
    return "+".join(sorted([a, b]))


def loose_practice_index():
    """pair -> phase 4 studies of the two together, from the phase 4 corpus.

    A phase 4 study of both drugs is post-approval co-administration, which is
    the closest computable thing to "prescribing them loose is already what
    happens".
    """
    import collections
    path = os.path.join(OUT, "phase4_studies.json")
    if not os.path.exists(path):
        return {}
    data = json.load(open(path))
    counts = collections.Counter()
    for study in data["studies"]:
        ings = set()
        for d in study.get("drugs") or []:
            n = norm(d)
            for word in n.split():
                if len(word) >= 5:
                    ings.add(word)
        ings = sorted(ings)
        for i in range(len(ings)):
            for j in range(i + 1, len(ings)):
                counts[pair_key(ings[i], ings[j])] += 1
    return counts


def candidate_pairs():
    pairs = set()
    t = json.load(open(os.path.join(
        ROOT, "care-pipeline/screens/screen_intersection_final.json")))
    for row in t["pool"]:
        pairs.add(tuple(sorted(norm(c) for c in row["pair"].split("+"))))
    s4 = json.load(open(os.path.join(ROOT, "patent-screen/output/stage4.json")))
    for row in s4["pairs"]:
        pairs.add(tuple(sorted(norm(c) for c in row["pair"].split("+"))))
    inter = json.load(open(os.path.join(
        ROOT, "interaction-screen/interaction_screen_output.json")))
    for row in inter["ranked"]:
        pairs.add(tuple(sorted(norm(c) for c in row["pair"].split("+"))))
    # The three benchmarks too, so the validation compares candidates that
    # were all measured on this column rather than some of them.
    for b in ("BUPROPION+DEXTROMETHORPHAN", "DEXTROMETHORPHAN+QUINIDINE",
              "BUPROPION+NALTREXONE"):
        pairs.add(tuple(sorted(norm(c) for c in b.split("+"))))
    return {p for p in pairs if len(p) == 2 and all(p)}


def main():
    forms = load_forms()
    print(f"ingredients marketed as single-ingredient products: {len(forms)}")

    loose = loose_practice_index()
    print(f"pairs seen together in phase 4: {len(loose)}")

    pairs = candidate_pairs()
    scored, skipped = {}, 0
    for a, b in pairs:
        s, detail = score_pair(a, b, forms, loose)
        if s is None:
            skipped += 1
            continue
        scored[pair_key(a, b)] = {"score": s, **detail}

    bands = {}
    for v in scored.values():
        k = str(10 * (v["score"] // 10))
        bands[k] = bands.get(k, 0) + 1

    result = {
        "name": "substitution resistance, computed from what is marketed",
        "a_score_never_a_gate": (
            "The dose-separability version of this was tested as a hard gate "
            "and removed: it explained 5 of the 25 real survivors and excluded "
            "Auvelity itself. No factor here can exclude a candidate."
        ),
        "factors": {
            "release_headroom": "up to 30, from marketed dosage forms",
            "channel": "up to 25, from marketed routes",
            "loose_use": "up to 25, from phase 4 co-administration",
            "strength_granularity": "up to 20, from marketed strengths",
        },
        "limits": [
            "it reads what is marketed, not what could be formulated",
            "phase 4 co-administration is a proxy for routine co-prescription "
            "and under-counts practice that was never studied",
            "a component not marketed alone cannot be scored at all, because "
            "what the loose pair gives is then unknown",
            "it says nothing about whether a formulation claim is actually "
            "available, which needs the patent claims nobody has read",
        ],
        "counts": {
            "candidate_pairs": len(pairs),
            "scored": len(scored),
            "skipped_component_not_marketed_alone": skipped,
        },
        "band_distribution": bands,
        "scores": scored,
    }
    with open(os.path.join(OUT, "substitution.json"), "w") as fh:
        json.dump(result, fh, indent=1)

    print(f"pairs scored: {len(scored)} of {len(pairs)}")
    print(f"skipped, a component not marketed alone: {skipped}")
    print("band distribution:")
    for k in sorted(bands, key=lambda x: -int(x)):
        print(f"  {k:>4}: {bands[k]}")
    return result


if __name__ == "__main__":
    main()
