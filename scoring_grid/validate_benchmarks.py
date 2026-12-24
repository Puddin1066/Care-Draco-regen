"""Objective benchmark validation: put each benchmark in the universe for real.

The grid's earlier benchmark figures rested on an assertion. None of the three
reference products is in the universe, because every upstream screen drops
already-approved combinations, so each had to be injected with a trial score
supplied by hand, and its rank followed from that number rather than from the
data.

This runs the honest version. For each benchmark it rolls the Orange Book back
so that product's own applications and patents are invisible, reruns screen 5's
stages on that rolled-back book, rebuilds the grid on the resulting universe,
and reads off where the benchmark lands. Its columns then come from the same
sources as every other candidate's: trial precedent from the registry,
mechanism from the interaction table, patent position from the Orange Book,
unmet need from phase 4 use, substitution from marketed forms.

The one column that is set rather than derived is `regulatory`, and it is set
by construction: with the approval hidden, no US combination of that pair
exists, which is exactly the state the screen is being asked about.

Always restores the production stage files, whatever happens. Leaving them in
rolled-back state is the bug that produced the wrong figure in the first place.
"""

import importlib.util
import json
import os
import sys

ROOT = os.environ.get("CARE_DATA_ROOT", "/mnt/project-files")
OUT = os.path.join(ROOT, "scoring-grid", "output")
HERE = os.path.dirname(os.path.abspath(__file__))

BENCHMARKS = [
    ("Auvelity", "215430", "BUPROPION+DEXTROMETHORPHAN"),
    ("Nuedexta", "021879", "DEXTROMETHORPHAN+QUINIDINE"),
    ("Contrave", "200063", "BUPROPION+NALTREXONE"),
]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def main():
    s5 = _load("screen5", os.path.join(ROOT, "patent-screen/src/screen5.py"))
    grid = _load("grid", os.path.join(HERE, "grid.py"))
    unmet = _load("unmet_need", os.path.join(HERE, "unmet_need.py"))

    results = {}
    try:
        for name, nda, pair in BENCHMARKS:
            print(f"\n=== {name} ({pair}), NDA {nda} hidden ===")
            view = s5.stage0(exclude_ndas=(nda,), exclude_combo=pair.split("+"))
            s1 = s5.stage1(view)
            s2 = s5.stage2(s1)
            s3 = s5.stage3(s2, view)
            s4 = s5.stage4(s3)
            in_screen5 = any(p["pair"] == pair for p in s4["pairs"])
            print(f"  screen 5 stage 4: {len(s4['pairs'])} pairs, "
                  f"benchmark present: {in_screen5}")

            # The unmet-need column reads stage 4, so it has to be rebuilt on
            # this universe for the benchmark to carry a real score.
            unmet.main()

            g1 = grid.stage1_universe()
            universe = g1.pop("universe")
            g2 = grid.stage2_columns(universe)
            graded = g2.pop("candidates")
            g3 = grid.stage3_rankings(graded)

            # Dump every candidate's columns in this universe, so weights can
            # be fitted to the benchmarks offline without rerunning screen 5.
            with open(os.path.join(OUT, f"universe_{name.lower()}.json"), "w") as fh:
                json.dump({
                    "benchmark": name, "pair": pair, "nda_hidden": nda,
                    "candidates": {k: {"columns": v["columns"],
                                       "comparable": grid.is_comparable(v["columns"])}
                                   for k, v in graded.items()},
                }, fh)

            rec = graded.get(pair, {})
            row = next((r for r in g3["rows"] if r["pair"] == pair), {})
            cols = rec.get("columns", {})
            results[name] = {
                "pair": pair,
                "nda_hidden": nda,
                "in_screen5_stage4": in_screen5,
                "in_grid_universe": pair in universe,
                "sources": rec.get("sources"),
                "comparable": row.get("comparable"),
                "rank_trial_heavy": row.get("rank_trial_heavy"),
                "rank_unmet_need_heavy": row.get("rank_unmet_need_heavy"),
                "out_of": g3["ranked_count"],
                "percentile_trial_heavy": (
                    round(100.0 * row["rank_trial_heavy"] / g3["ranked_count"], 1)
                    if row.get("rank_trial_heavy") else None),
                "columns": cols,
                "column_provenance": {
                    k: v for k, v in (rec.get("provenance") or {}).items()
                    if cols.get(k) is not None},
                "convergent_set_size": g3["robust_to_the_weighting"]["count"],
                "benchmark_in_convergent_set": any(
                    p["pair"] == pair
                    for p in g3["robust_to_the_weighting"]["pairs"]),
            }
            r = results[name]
            print(f"  grid: rank {r['rank_trial_heavy']} of {r['out_of']}"
                  f" (top {r['percentile_trial_heavy']}%)"
                  f", unmet-heavy {r['rank_unmet_need_heavy']}")
            print(f"  columns: " + ", ".join(
                f"{k}={v}" for k, v in cols.items() if v is not None))
    finally:
        # Restore production state no matter what. This is the failure that
        # produced the wrong figure before.
        print("\nrestoring production stage files")
        view = s5.stage0()
        p1 = s5.stage1(view)
        p2 = s5.stage2(p1)
        p3 = s5.stage3(p2, view)
        p4 = s5.stage4(p3)
        s5.stage5(p4)
        unmet.main()

    report = {
        "name": "objective benchmark validation",
        "method": (
            "For each benchmark the Orange Book is rolled back so that "
            "product's own applications and patents are invisible, screen 5's "
            "stages are rerun on that book, and the grid is rebuilt on the "
            "resulting universe. The benchmark's columns then come from the "
            "same sources as every other candidate's."
        ),
        "the_one_column_that_is_set": (
            "regulatory, set to 100 by construction: with the approval hidden "
            "no US combination of the pair exists, which is the state being "
            "asked about."
        ),
        "benchmarks": results,
    }
    with open(os.path.join(OUT, "benchmark_validation.json"), "w") as fh:
        json.dump(report, fh, indent=1)

    print("\n=== SUMMARY ===")
    for name, r in results.items():
        if r["rank_trial_heavy"]:
            print(f"  {name:10s} rank {r['rank_trial_heavy']:5d} of {r['out_of']}"
                  f"  (top {r['percentile_trial_heavy']}%)"
                  f"  convergent set: {r['benchmark_in_convergent_set']}")
        else:
            print(f"  {name:10s} NOT RANKED, in universe: {r['in_grid_universe']}"
                  f", in screen 5 stage 4: {r['in_screen5_stage4']}")
    return report


if __name__ == "__main__":
    main()
