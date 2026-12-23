"""Grade generic pairs by the exposure change one component causes in the other.

The pattern this targets is a marketed combination of two already-approved generics
where one inhibits the enzyme that clears the other, so the pair produces an effect
neither component reaches alone (Auvelity, Nuedexta). The grading uses FDA's own
definitions rather than an invented scale: a strong inhibitor raises a sensitive
substrate's AUC at least fivefold and a moderate inhibitor two to five fold, while a
moderately sensitive substrate moves two to five fold with a strong inhibitor.

Candidate identities are deliberately absent from this module. It takes a role table
and a component list as inputs and returns graded pairs; the inputs and the outputs
stay out of this repository, per docs/CARE_DEV_PROGRAM.md and
docs/clinical-capital-benchmark.md.
"""

ENZYMES = ("1A2", "2B6", "2C8", "2C9", "2C19", "2D6", "3A")

# tier -> expected fold change in substrate AUC, as a floor rather than a point estimate
TIERS = {
    "A": ">=5x",
    "B": "2-5x",
    "C": "1.25-2x",
    "D": "<1.25-2x",
    "T": "not graded by FDA",
}

_GRADE = {
    ("sensitive", "strong"): "A",
    ("sensitive", "moderate"): "B",
    ("sensitive", "weak"): "D",
    ("moderately_sensitive", "strong"): "B",
    ("moderately_sensitive", "moderate"): "C",
    ("moderately_sensitive", "weak"): "D",
}

_RANK = {"A": 0, "B": 1, "C": 2, "D": 3, "T": 4}


def grade(substrate_sensitivity, inhibitor_strength):
    """Tier for one substrate sensitivity against one inhibitor strength."""
    try:
        return _GRADE[(substrate_sensitivity, inhibitor_strength)]
    except KeyError:
        raise ValueError(
            "unknown sensitivity or strength: %r, %r"
            % (substrate_sensitivity, inhibitor_strength)
        )


def pair_key(a, b):
    return "+".join(sorted((a, b)))


def pairs(roles, available, exclude=()):
    """Graded pairs from a role table.

    roles      {component: {"inhibits": {enzyme: strength},
                            "induces": {enzyme: strength},
                            "substrate_of": {enzyme: sensitivity},
                            "transporter_inhibits": [name],
                            "transporter_substrate_of": [name]}}
    available  components a combination may be built from; roles outside it are ignored
    exclude    pair keys, and component sets, already approved as combinations

    Returns a list of dicts ordered by expected effect, each carrying every mechanism
    found for that pair. Induction of the same enzyme by the inhibiting component is
    reported on the mechanism rather than used to drop the pair, because the net
    direction of a mixed inhibitor-inducer is not decidable from this table.
    """
    available = set(available)
    usable = {k: v for k, v in roles.items() if k in available}
    blocked = {k if isinstance(k, str) else pair_key(*k) for k in exclude}
    contained = [frozenset(k.split("+")) for k in blocked if "+" in k]

    found = {}
    for inh_name, inh in usable.items():
        for sub_name, sub in usable.items():
            if inh_name == sub_name:
                continue
            mechanisms = []
            for enzyme, strength in (inh.get("inhibits") or {}).items():
                sensitivity = (sub.get("substrate_of") or {}).get(enzyme)
                if not sensitivity:
                    continue
                tier = grade(sensitivity, strength)
                mechanisms.append({
                    "type": "cyp_inhibition",
                    "enzyme": enzyme,
                    "inhibitor": inh_name,
                    "substrate": sub_name,
                    "inhibitor_strength": strength,
                    "substrate_sensitivity": sensitivity,
                    "tier": tier,
                    "expected_auc_change": TIERS[tier],
                    "inhibitor_also_induces": (inh.get("induces") or {}).get(enzyme),
                })
            for transporter in inh.get("transporter_inhibits") or ():
                if transporter in (sub.get("transporter_substrate_of") or ()):
                    mechanisms.append({
                        "type": "transporter_inhibition",
                        "transporter": transporter,
                        "inhibitor": inh_name,
                        "substrate": sub_name,
                        "tier": "T",
                        "expected_auc_change": TIERS["T"],
                    })
            if not mechanisms:
                continue
            key = pair_key(inh_name, sub_name)
            rec = found.setdefault(key, {"pair": key, "mechanisms": []})
            rec["mechanisms"].extend(mechanisms)

    out = []
    for key, rec in found.items():
        components = frozenset(key.split("+"))
        rec["best_tier"] = min((m["tier"] for m in rec["mechanisms"]), key=_RANK.get)
        rec["expected_auc_change"] = TIERS[rec["best_tier"]]
        rec["n_mechanisms"] = len(rec["mechanisms"])
        rec["bidirectional"] = len({m["inhibitor"] for m in rec["mechanisms"]}) == 2
        rec["approved_combination"] = key in blocked
        rec["inside_approved_combination"] = sorted(
            "+".join(sorted(s)) for s in contained if components < s
        )
        rec["novel"] = not rec["approved_combination"] and not rec["inside_approved_combination"]
        out.append(rec)

    out.sort(key=lambda r: (_RANK[r["best_tier"]], -r["n_mechanisms"], r["pair"]))
    return out


def tier_counts(graded, novel_only=True):
    counts = {t: 0 for t in TIERS}
    for rec in graded:
        if novel_only and not rec["novel"]:
            continue
        counts[rec["best_tier"]] += 1
    return counts
