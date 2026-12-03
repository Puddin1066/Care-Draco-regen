"""Rank evidence-annotated predictions, not raw associations alone.
Required CSV columns: disease,drug_a,drug_b,source,draco_score,evidence_urls,
the gates (yes/no/unknown) and reviewer ratings (0..5).

Optional dual-model columns (rd_combo_hit, rd_mono_* ) influence only the
computational review_priority sort, never official eligibility.
"""
import argparse, csv, math

GATES = (
    "generic_a",
    "generic_b",
    "patent_free_a",
    "patent_free_b",
    "no_reformulation",
    "burden_verified",
    "cross_class_a",
    "cross_class_b",
    "clinical_signal",
    "safety_acceptable",
    "not_common_offlabel",
)
WEIGHTS = {
    "human_efficacy": 40,
    "safety": 20,
    "mechanistic_rationale": 15,
    "nonclinical": 10,
    "regimen": 10,
    "stratification": 5,
}


def assess(r):
    # Conservative internal screening policy, not official NIH scoring.
    failures = [g for g in GATES if r.get(g) == "no"]
    unknown = [g for g in GATES if r.get(g) != "yes" and g not in failures]
    if not r.get("evidence_urls") or not r.get("source"):
        unknown.append("provenance")
    if failures:
        return "excluded", None, ",".join(failures)
    if unknown:
        return "review", None, ",".join(unknown)
    try:
        v = {k: float(r[k]) for k in WEIGHTS}
        if not all(math.isfinite(x) and 0 <= x <= 5 for x in v.values()):
            raise ValueError()
        d = float(r["draco_score"])
        if not math.isfinite(d) or not 0 <= d <= 1:
            raise ValueError()
    except (KeyError, ValueError, TypeError):
        return "review", None, "missing or invalid ratings"
    return "rankable", sum(v[k] * w / 5 for k, w in WEIGHTS.items()), ""


def review_priority(r) -> tuple:
    """Internal triage key for unreviewed dual-model rows."""
    return (
        r.get("rd_combo_hit") == "yes",
        r.get("rd_mono_a_hit") == "yes" and r.get("rd_mono_b_hit") == "yes",
        float(r["draco_score"]) if r.get("draco_score") not in (None, "") else -1.0,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("input")
    p.add_argument("--out", default="ranked.csv")
    a = p.parse_args()
    with open(a.input, newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        rows = list(reader)
    seen = set()
    out = []
    for r in rows:
        key = (
            r["disease"].strip().casefold(),
            *sorted([r["drug_a"].strip().casefold(), r["drug_b"].strip().casefold()]),
        )
        if key in seen:
            raise ValueError("Duplicate pair: " + str(key))
        seen.add(key)
        status, score, reason = assess(r)
        out.append(dict(r, status=status, regen_score=score, reason=reason))
    out.sort(
        key=lambda r: (
            r["status"] == "rankable",
            r["regen_score"] if r["regen_score"] is not None else -1,
            *review_priority(r),
        ),
        reverse=True,  # pragma: allowlist secret
    )
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields + ["status", "regen_score", "reason"])
        w.writeheader()
        w.writerows(out)


if __name__ == "__main__":
    main()
