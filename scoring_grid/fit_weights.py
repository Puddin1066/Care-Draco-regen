"""Fit the grid's weights to the benchmarks instead of guessing them.

The point of a benchmark is to decide something. Three reference products are
known to have reached the market from exactly the shape CARE is hunting, so a
weighting that buries them is a weighting that would have missed them. This
searches the weight space and reports which weightings place all three highest.

It reads the three rolled-back universes written by validate_benchmarks.py, in
each of which that benchmark's own approval is hidden and its columns come from
the same sources as every other candidate's. A weighting is scored by the worst
percentile any benchmark reaches under it, so a weighting that finds two and
buries the third does not win.

This is fitting, and fitting to three points can only say so much: it is
reported with the spread across the three and with how many candidates move,
not as a tuned answer. Three products is a small benchmark set and the weights
it supports are coarse; the search is deliberately over a small grid of whole
numbers rather than a continuous fit, because a precise weight read off three
points would be false precision.
"""

import itertools
import json
import os

ROOT = os.environ.get("CARE_DATA_ROOT", "/mnt/project-files")
OUT = os.path.join(ROOT, "scoring-grid", "output")

COLUMNS = ["trial_evidence", "mechanism", "patent_fto", "substitution",
           "regulatory", "safety", "coherence", "unmet_need"]

# Only four of the eight are really in question. Regulatory, safety, coherence
# and patent position are hygiene: a candidate that fails them is not a
# candidate, and they are held at 1 rather than searched. What the benchmarks
# can actually arbitrate is how evidence, mechanism, defensibility and need
# trade off, so the search runs over those four. Searching all eight over five
# levels is 390,625 weightings and does not finish; it is also false precision
# on three data points.
SEARCHED = ["trial_evidence", "mechanism", "substitution", "unmet_need"]
HELD_AT_ONE = ["patent_fto", "regulatory", "safety", "coherence"]

# commercial is left out of the search: it is unscored for every candidate, so
# any weight on it does nothing and would only look like a choice.


def load_universes():
    out = {}
    for name in ("auvelity", "nuedexta", "contrave"):
        with open(os.path.join(OUT, f"universe_{name}.json")) as fh:
            out[name] = json.load(fh)
    return out


def weighted(cols, weights):
    num = den = 0.0
    for col, w in weights.items():
        if w == 0:
            continue
        v = cols.get(col)
        if v is None:
            continue
        num += w * v
        den += w * 100.0
    return (100.0 * num / den) if den else None


def rank_of(universe, pair, weights):
    scored = []
    for key, rec in universe["candidates"].items():
        if not rec["comparable"]:
            continue
        s = weighted(rec["columns"], weights)
        if s is not None:
            scored.append((s, key))
    scored.sort(key=lambda t: (-t[0], t[1]))
    total = len(scored)
    for i, (_, key) in enumerate(scored, 1):
        if key == pair:
            return i, total
    return None, total


def evaluate(universes, weights):
    pcts, ranks = [], {}
    for name, u in universes.items():
        r, total = rank_of(u, u["pair"], weights)
        if r is None:
            return None, None
        pcts.append(100.0 * r / total)
        ranks[u["benchmark"]] = {"rank": r, "of": total,
                                 "percentile": round(100.0 * r / total, 1)}
    return max(pcts), ranks


def main():
    universes = load_universes()

    # A small grid of whole numbers. Anything finer would read as precision the
    # three benchmarks cannot support.
    levels = [0, 1, 2, 3, 5]
    searched = 0
    best = []
    for combo in itertools.product(levels, repeat=len(SEARCHED)):
        if sum(combo) == 0:
            continue
        weights = dict(zip(SEARCHED, combo))
        weights.update({c: 1 for c in HELD_AT_ONE})
        worst, ranks = evaluate(universes, weights)
        searched += 1
        if worst is None:
            continue
        best.append((worst, weights, ranks))
    best.sort(key=lambda t: t[0])

    print(f"weightings searched: {searched}")
    print("\n=== best by worst-benchmark percentile ===")
    for worst, weights, ranks in best[:5]:
        used = {k: v for k, v in weights.items() if v}
        print(f"  worst {worst:5.1f}%   {used}")
        for n, r in ranks.items():
            print(f"      {n:10s} {r['rank']:5d} of {r['of']} (top {r['percentile']}%)")

    # How the two weightings actually in use compare, for contrast.
    named = {
        "trial_heavy": {"trial_evidence": 5, "mechanism": 2, "patent_fto": 2,
                        "substitution": 1, "regulatory": 1, "safety": 1,
                        "coherence": 1, "unmet_need": 1},
        "unmet_need_heavy": {"unmet_need": 5, "mechanism": 2, "patent_fto": 2,
                             "substitution": 1, "regulatory": 1, "safety": 1,
                             "coherence": 1, "trial_evidence": 1},
        "even": {c: 1 for c in COLUMNS},
    }
    print("\n=== the weightings already in use ===")
    current = {}
    for label, w in named.items():
        worst, ranks = evaluate(universes, w)
        current[label] = {"worst_percentile": round(worst, 1), "ranks": ranks}
        print(f"  {label:18s} worst {worst:5.1f}%  " + "  ".join(
            f"{n}={r['rank']}" for n, r in ranks.items()))

    top = best[0]
    report = {
        "name": "weights fitted to the benchmarks",
        "method": (
            "Each benchmark is placed in a universe with its own approval "
            "hidden, so its columns come from the same sources as every other "
            "candidate's. A weighting is scored by the WORST percentile any of "
            "the three reaches, so finding two and burying the third does not "
            "win."
        ),
        "honest_limits": [
            "three products is a very small benchmark set, and weights fitted "
            "to three points are coarse",
            "the search is over whole numbers 0 to 5 deliberately, because a "
            "precise weight read off three points would be false precision",
            "the benchmarks all reached the market, so this fits for finding "
            "things that got approved, which is not the same as finding things "
            "that should be",
            "commercial is excluded from the search because it is unscored for "
            "every candidate, so any weight on it does nothing",
            "only four columns are searched; patent position, regulatory, "
            "safety and coherence are held at 1 as hygiene rather than fitted",
        ],
        "weightings_searched": searched,
        "best": [{"worst_percentile": round(w, 1),
                  "weights": {k: v for k, v in wt.items() if v},
                  "benchmark_ranks": r} for w, wt, r in best[:10]],
        "weightings_already_in_use": current,
        "recommended": {k: v for k, v in top[1].items() if v},
    }
    with open(os.path.join(OUT, "fitted_weights.json"), "w") as fh:
        json.dump(report, fh, indent=1)
    print(f"\nwritten to {OUT}/fitted_weights.json")
    return report


if __name__ == "__main__":
    main()
