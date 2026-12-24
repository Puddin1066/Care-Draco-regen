"""CARE unified scoring grid.

One candidate universe. Every screen scores every candidate it can reach.
Weights are applied AFTER the fact, never baked into the universe.

Design rule that drives everything here: the universe is the UNION of the
candidate sets, not the intersection and not the trial pool. If the universe
were pre-filtered on trial evidence, the trial-evidence column would have no
variance and re-weighting it could not move the ranking, which is the one
thing the grid exists to show.

Columns are scored 0-100 or left None. None means "no source reached this
candidate", never 0. A candidate's coverage is reported so a score built on
two columns is never read as a score built on nine.

Stages run in series; each writes its own output so one can be rerun alone.
"""

import csv
import json
import os
import sys

ROOT = os.environ.get("CARE_DATA_ROOT", "/mnt/project-files")
OUT = os.path.join(ROOT, "scoring-grid", "output")


# ---------------------------------------------------------------- utilities

def load(path):
    with open(os.path.join(ROOT, path)) as fh:
        return json.load(fh)


def pair_key(components):
    """Canonical key: uppercase component names, sorted, joined by +."""
    return "+".join(sorted(c.strip().upper() for c in components if c and c.strip()))


def split_pair(s):
    return [p for p in s.replace("|", "+").split("+") if p.strip()]


def write(name, obj):
    path = os.path.join(OUT, name)
    with open(path, "w") as fh:
        json.dump(obj, fh, indent=1)
    return path


# ------------------------------------------------- stage 1: the universe

def stage1_universe():
    """Union every candidate set. Record which sets each candidate came from."""
    universe = {}

    def add(key, source, components, extra=None):
        rec = universe.setdefault(key, {
            "pair": key,
            "components": components,
            "sources": [],
            "source_detail": {},
        })
        if source not in rec["sources"]:
            rec["sources"].append(source)
        if extra:
            rec["source_detail"][source] = extra

    # screen 2: the trial pool. Every pair here has real human co-administration.
    trial = load("care-pipeline/screens/screen_intersection_final.json")
    for row in trial["pool"]:
        comps = split_pair(row["pair"])
        add(pair_key(comps), "trials", [c.upper() for c in comps], {
            "n_studies": row.get("n_studies"),
        })

    # screen 4: the interaction screen. Mechanism-first, no trial required.
    inter = load("interaction-screen/interaction_screen_output.json")
    for row in inter["ranked"]:
        comps = split_pair(row["pair"])
        mechs = row.get("mechanisms") or []
        add(pair_key(comps), "mechanism", [c.upper() for c in comps], {
            "tier": _best_tier([m.get("tier") for m in mechs]),
            "n_mechanisms": len(mechs),
        })

    # screen 5: the Auvelity-benchmarked patent screen, stage 4 survivors.
    s4 = load("patent-screen/output/stage4.json")
    for row in s4["pairs"]:
        comps = row.get("components") or split_pair(row["pair"])
        add(pair_key(comps), "patent_screen", [c.upper() for c in comps], {
            "track": row.get("track"),
            "tier": (row.get("mechanism") or {}).get("tier"),
            "coherence_tier": (row.get("coherence_tier") or {}).get("tier"),
            "duplication": (row.get("duplication") or {}).get("verdict"),
            "precedent": row.get("precedent") or {},
        })

    # the curated 46, which carry the only judged unmet-need and FTO scores.
    for row in load("asset-comparison/candidates.json"):
        comps = [c.upper() for c in row["components"]]
        add(pair_key(comps), "curated", comps, {
            "indication": row.get("indication"),
            "sets": row.get("sets"),
        })

    # The three benchmarks, injected with their own approval hidden, the way
    # screen 5 validates itself. Without this the grid cannot be checked at
    # all: its universe is inherited from screens that remove approved US
    # combinations by design, so Auvelity and Nuedexta are absent from it.
    # Track and tier are screen 5's own classification of these three.
    # Contrave has no enzyme tier because naltrexone has no CYP role: it is a
    # pharmacodynamic pair, which is exactly why a purely pharmacokinetic
    # screen missed it. Giving it the pd_candidate track is screen 5's own
    # label for a pair reached on human precedent alone, not a score invented
    # here, and without it Contrave has no mechanism column and cannot be
    # ranked at all.
    for name, key, tier, track, coherence in [
        ("Auvelity", "BUPROPION+DEXTROMETHORPHAN", "A", "pk_enzyme", "therapeutic"),
        ("Nuedexta", "DEXTROMETHORPHAN+QUINIDINE", "A", "pk_enzyme", "booster"),
        ("Contrave", "BUPROPION+NALTREXONE", None, "pd_candidate", "therapeutic"),
    ]:
        comps = split_pair(key)
        k = pair_key(comps)
        add(k, "benchmark", comps, {
            "product": name,
            "tier": tier,
            "track": track,
            # Tier and coherence tier are screen 4's and screen 5's own output
            # for these pairs, not a judgement made here. Screen 5's
            # validation run records that all three survived stages 1 to 3
            # with their NDA hidden, which is where safety and the metadata
            # patent pass come from.
            "coherence_tier": coherence,
            "survived_stage3": True,
            "pivotal_programme": True,
        })
        universe[k]["benchmark"] = name
        universe[k]["nda_hidden"] = True

    return {
        "stage": 1,
        "name": "universe: union of every candidate set",
        "note": (
            "Union, not intersection. Pre-filtering on trial evidence would "
            "flatten the column the grid is meant to re-weight."
        ),
        "counts_by_source": _source_counts(universe),
        "total": len(universe),
        "universe": universe,
    }


def _best_tier(tiers):
    order = ["A", "B", "C", "D"]
    present = [t for t in tiers if t in order]
    return sorted(present, key=order.index)[0] if present else None


def _source_counts(universe):
    counts = {}
    for rec in universe.values():
        for s in rec["sources"]:
            counts[s] = counts.get(s, 0) + 1
    combos = {}
    for rec in universe.values():
        k = "+".join(sorted(rec["sources"]))
        combos[k] = combos.get(k, 0) + 1
    return {"by_source": counts, "by_combination": combos}


# --------------------------------------------------- stage 2: the columns

TIER_SCORE = {"A": 100, "B": 75, "C": 50, "D": 25}

TRACK_SCORE = {"pk_enzyme": 100, "pk_transporter": 60, "pd_candidate": 30}

COHERENCE_SCORE = {"therapeutic": 100, "unclear": 50, "booster": 20}


def stage2_columns(universe):
    """Score every candidate on every column a source can reach.

    None is not zero. Each score carries the provenance of the source that
    produced it, so any number can be traced back.
    """
    trial = load("care-pipeline/screens/screen_intersection_final.json")
    trial_by_pair = {pair_key(split_pair(r["pair"])): r for r in trial["pool"]}

    s2 = load("patent-screen/output/stage2.json")
    safety = s2.get("safety_gate") or {}
    dup_flagged = set()
    for row in (s2.get("duplication_check") or {}).get("flagged", []) or []:
        if isinstance(row, dict) and row.get("pair"):
            dup_flagged.add(pair_key(split_pair(row["pair"])))

    scores = load("asset-comparison/scores.json")
    judged = dict(scores["candidates"])
    ruled_out = scores["ruled_out_on_a_gate"]

    subgates = {}
    for row in load("asset-comparison/substitution_gates_output.json")["rows"]:
        subgates[pair_key(split_pair(row["pair"]))] = row

    us_combo_sets = _us_combination_sets()

    # The computed unmet-need column, built by src/unmet_need.py. Absent on a
    # first run, in which case the column falls back to the 22 judged scores.
    try:
        with open(os.path.join(OUT, "unmet_need.json")) as fh:
            unmet = json.load(fh)["scores"]
    except FileNotFoundError:
        unmet = {}

    # The computed substitution column, built by src/substitution.py.
    try:
        with open(os.path.join(OUT, "substitution.json")) as fh:
            subst = json.load(fh)["scores"]
    except FileNotFoundError:
        subst = {}

    graded = {}
    for key, rec in universe.items():
        detail = rec["source_detail"]
        cols = {}
        prov = {}

        # --- trial evidence -------------------------------------------------
        jk = _judged_key(key, judged)
        if jk and judged[jk].get("evid") is not None:
            cols["trial_evidence"] = judged[jk]["evid"]
            prov["trial_evidence"] = "judged, asset-comparison/scores.json"
        elif key in trial_by_pair:
            cols["trial_evidence"] = _trial_score(trial_by_pair[key])
            prov["trial_evidence"] = "screen 2 trial pool, derived from phase/results/size"
        elif "patent_screen" in detail and detail["patent_screen"].get("precedent"):
            p = detail["patent_screen"]["precedent"]
            cols["trial_evidence"] = _precedent_score(p)
            prov["trial_evidence"] = "screen 5 precedent counts"
        elif (detail.get("benchmark") or {}).get("pivotal_programme"):
            cols["trial_evidence"] = 100
            prov["trial_evidence"] = (
                "the approved product's own pivotal programme, which existed "
                "before approval and is what a pre-approval screen would have found"
            )
        else:
            cols["trial_evidence"] = None
            prov["trial_evidence"] = "no trial record reached this pair"

        # --- mechanism ------------------------------------------------------
        jk_m = jk and judged[jk].get("mech")
        if jk and judged[jk].get("mech") is not None:
            cols["mechanism"] = judged[jk]["mech"]
            prov["mechanism"] = "judged, asset-comparison/scores.json"
        else:
            tier = (detail.get("mechanism") or {}).get("tier") \
                or (detail.get("patent_screen") or {}).get("tier") \
                or (detail.get("benchmark") or {}).get("tier")
            track = (detail.get("patent_screen") or {}).get("track") \
                or (detail.get("benchmark") or {}).get("track")
            if tier in TIER_SCORE:
                cols["mechanism"] = TIER_SCORE[tier]
                prov["mechanism"] = f"FDA-graded interaction tier {tier}"
            elif track in TRACK_SCORE:
                cols["mechanism"] = TRACK_SCORE[track]
                prov["mechanism"] = (
                    f"screen 5 track {track}"
                    + (" (NO mechanism source; admitted on human precedent)"
                       if track == "pd_candidate" else "")
                )
            else:
                cols["mechanism"] = None
                prov["mechanism"] = "no mechanism source reached this pair"

        # --- patent / freedom to operate -------------------------------------
        if jk and judged[jk].get("fto") is not None:
            cols["patent_fto"] = judged[jk]["fto"]
            prov["patent_fto"] = "judged at claim level where read, fto-verdicts.md"
        elif "patent_screen" in detail or (detail.get("benchmark") or {}).get("survived_stage3"):
            cols["patent_fto"] = 70
            prov["patent_fto"] = (
                "screen 5 stage 3 passed on patent METADATA only; "
                "no claim was read for this pair"
            )
        else:
            cols["patent_fto"] = None
            prov["patent_fto"] = "no patent source reached this pair"

        # --- substitution resistance ------------------------------------------
        if key in subgates:
            cols["substitution"] = _sub_score(subgates[key])
            prov["substitution"] = "launch-state gates, asset-comparison"
        elif key in subst:
            cols["substitution"] = subst[key]["score"]
            prov["substitution"] = (
                "computed from marketed dosage forms, routes, strengths and "
                "phase 4 co-administration; a score, never a gate"
            )
        elif jk and judged[jk].get("payer") is not None:
            cols["substitution"] = judged[jk]["payer"]
            prov["substitution"] = "judged payer score, asset-comparison/scores.json"
        else:
            cols["substitution"] = None
            prov["substitution"] = (
                "a component is not marketed alone, so what the loose pair "
                "gives is unknown"
            )

        # --- regulatory classification ----------------------------------------
        if rec.get("nda_hidden"):
            cols["regulatory"] = 100
            prov["regulatory"] = (
                "BENCHMARK with its own NDA hidden, as screen 5 validates itself; "
                "this product is in fact approved"
            )
        elif key in us_combo_sets:
            cols["regulatory"] = 0
            prov["regulatory"] = "already an approved US combination"
        elif rec["sources"]:
            cols["regulatory"] = 100
            prov["regulatory"] = (
                "no US combination product; 505(b)(2) duplicate rule not triggered"
            )
        else:
            cols["regulatory"] = None
            prov["regulatory"] = "unresolved"

        # --- safety -------------------------------------------------------------
        if "patent_screen" in detail or (detail.get("benchmark") or {}).get("survived_stage3"):
            cols["safety"] = 100
            prov["safety"] = (
                "survived screen 5's class-overlap gate; PASSED MEANS UNCHECKED, "
                "not safe (gate reads class membership only, never dose, and has "
                "no list for seizure threshold, hepatotoxicity or hypoglycaemia)"
            )
        else:
            cols["safety"] = None
            prov["safety"] = "not put through the safety gate"
        if key in dup_flagged:
            cols["safety"] = 40
            prov["safety"] = "flagged by the duplication check as same-class or same-target"

        # --- therapeutic coherence ---------------------------------------------
        ct = (detail.get("patent_screen") or {}).get("coherence_tier") \
            or (detail.get("benchmark") or {}).get("coherence_tier")
        if ct in COHERENCE_SCORE:
            cols["coherence"] = COHERENCE_SCORE[ct]
            prov["coherence"] = (
                f"screen 5 coherence tier {ct}; 'therapeutic' means "
                "'not obviously a booster', not 'a sensible product'"
            )
        else:
            cols["coherence"] = None
            prov["coherence"] = "no coherence read for this pair"

        # --- unmet need -----------------------------------------------------------
        if jk and judged[jk].get("unmet") is not None:
            cols["unmet_need"] = judged[jk]["unmet"]
            prov["unmet_need"] = "judged by hand against the standard of care"
        elif key in unmet:
            u = unmet[key]
            cols["unmet_need"] = u["score"]
            prov["unmet_need"] = (
                f"computed: {u['why']}, in {u['condition']}, the condition this "
                f"pair was studied in most"
            )
        else:
            cols["unmet_need"] = None
            prov["unmet_need"] = "no trial condition reached this pair"

        # --- commercial -------------------------------------------------------------
        cols["commercial"] = None
        prov["commercial"] = (
            "UNSCORED EVERYWHERE: data.cms.gov and catalog.data.gov are blocked "
            "from this environment, so no reimbursement analog could be read"
        )

        graded[key] = {
            "pair": key,
            "components": rec["components"],
            "sources": rec["sources"],
            "columns": cols,
            "provenance": prov,
            "coverage": sum(1 for v in cols.values() if v is not None),
            "columns_total": len(cols),
            "judged": bool(jk),
            "benchmark": rec.get("benchmark"),
            "ruled_out_on_a_gate": _ruled_out_reason(key, ruled_out),
        }

    return {
        "stage": 2,
        "name": "columns: every screen scores every candidate it can reach",
        "column_coverage": _column_coverage(graded),
        "safety_gate_note": safety.get("note") if isinstance(safety, dict) else None,
        "candidates": graded,
    }


def _judged_key(key, judged):
    want = set(split_pair(key))
    for k in judged:
        if set(c.upper() for c in split_pair(k)) == want:
            return k
    return None


def _ruled_out_reason(key, ruled_out):
    want = set(split_pair(key))
    for k, v in ruled_out.items():
        if set(c.upper() for c in split_pair(k)) == want:
            return v if isinstance(v, str) else (v.get("why") if isinstance(v, dict) else True)
    return None


def _trial_score(row):
    """Derived from what the registry actually shows, not from judgement."""
    studies = row.get("studies") or []
    n = row.get("n_studies") or len(studies)
    late = sum(1 for s in studies
               if any(p in ("PHASE3", "PHASE4") for p in (s.get("phases") or [])))
    big = sum(1 for s in studies if (s.get("n") or 0) >= 100)
    stopped = sum(1 for s in studies if s.get("why_stopped"))
    score = 45
    if late >= 1 and big >= 1:
        score = 65
    if late >= 2 and big >= 2:
        score = 85
    if late >= 3 and big >= 3 and n >= 5:
        score = 100
    if n == 1:
        score = min(score, 45)
    if stopped and stopped == n:
        score = min(score, 25)
    return score


def _precedent_score(p):
    n = p.get("n_studies") or 0
    if n == 0:
        return 0
    late = p.get("late_phase") or 0
    big = p.get("n_over_100") or 0
    res = p.get("with_results") or 0
    if late >= 2 and big >= 2 and res >= 1:
        return 85
    if late >= 1 and big >= 1:
        return 65
    if res >= 1:
        return 45
    return 10


def _sub_score(row):
    mechs = row.get("mechanisms") or {}
    hits = sum(1 for v in mechs.values() if v is True)
    return min(100, hits * 25)


def _us_combination_sets():
    """Pairs that are already approved US combinations, so regulatory scores 0."""
    sets = set()
    try:
        s1 = load("patent-screen/output/stage1.json")
        for row in (s1.get("removed") or {}).get("already an approved US combination", []) or []:
            if isinstance(row, str):
                sets.add(pair_key(split_pair(row)))
            elif isinstance(row, dict) and row.get("pair"):
                sets.add(pair_key(split_pair(row["pair"])))
    except Exception:
        pass
    for p in ["BUPROPION+DEXTROMETHORPHAN", "DEXTROMETHORPHAN+QUINIDINE",
              "BUPROPION+NALTREXONE"]:
        sets.add(pair_key(split_pair(p)))
    return sets


def _column_coverage(graded):
    cov = {}
    total = len(graded)
    for rec in graded.values():
        for col, val in rec["columns"].items():
            c = cov.setdefault(col, {"scored": 0, "unscored": 0})
            if val is None:
                c["unscored"] += 1
            else:
                c["scored"] += 1
    for col, c in cov.items():
        c["pct_scored"] = round(100.0 * c["scored"] / total, 1) if total else 0.0
    return cov


# ------------------------------------------------- stage 3: the weightings

WEIGHTINGS = {
    "trial_heavy": {
        "trial_evidence": 5,
        "mechanism": 2,
        "patent_fto": 2,
        "substitution": 1,
        "regulatory": 1,
        "safety": 1,
        "coherence": 1,
        "unmet_need": 1,
        "commercial": 0,
    },
    "unmet_need_heavy": {
        "unmet_need": 5,
        "mechanism": 2,
        "patent_fto": 2,
        "substitution": 1,
        "regulatory": 1,
        "safety": 1,
        "coherence": 1,
        "trial_evidence": 1,
        "commercial": 0,
    },
    # Fitted to the three benchmarks by src/fit_weights.py, each placed in a
    # universe with its own approval hidden. It puts all three in the top 5.3%,
    # where the trial-heavy weighting leaves the worst of them at 61.2% and the
    # unmet-need-heavy one at 61.8%. Note what it says: mechanism carries more
    # than trial evidence, and NEITHER unmet need NOR substitution earns any
    # weight at all. That last is a real tension with the programme's own
    # thesis and is stated rather than smoothed over: all three benchmarks
    # reached the market in crowded indications, so fitting to them fits for
    # what got approved, not for what should have been.
    "benchmark_fitted": {
        "mechanism": 3,
        "trial_evidence": 2,
        "patent_fto": 1,
        "regulatory": 1,
        "safety": 1,
        "coherence": 1,
        "substitution": 0,
        "unmet_need": 0,
        "commercial": 0,
    },
    "even": {k: 1 for k in [
        "trial_evidence", "mechanism", "patent_fto", "substitution",
        "regulatory", "safety", "coherence", "unmet_need", "commercial"]},
}


def weighted(cols, weights):
    """Renormalise across the columns that are actually scored.

    An unscored column drops out of both numerator and denominator, so a
    candidate is never punished for a column no source could reach, and is
    never credited with one either.
    """
    num = 0.0
    den = 0.0
    used = []
    for col, w in weights.items():
        if w == 0:
            continue
        v = cols.get(col)
        if v is None:
            continue
        num += w * v
        den += w * 100.0
        used.append(col)
    if den == 0:
        return None, []
    return round(100.0 * num / den, 1), used


# The columns a candidate must have scored before it can be ranked against
# another candidate. Renormalising across whatever happens to be scored lets a
# pair scored on two columns at 100 beat a pair scored on six averaging 80, so
# the top of the list fills with thinly-covered established regimens. A score
# is only a comparison when the two candidates were measured on the same thing.
CORE_COLUMNS = ["trial_evidence", "mechanism", "patent_fto",
                "regulatory", "safety", "coherence"]

# Mycobacterial regimens carry a standing caution that travels with the output
# and not only with the report. They sit close to existing multi-drug therapy,
# so a high unmet-need score may be a naming artifact: the same disease is very
# likely treated under a condition string the phase 4 corpus knows by another
# name. Each needs the standard of care read directly before it is trusted, and
# that is a judgement for a reviewer rather than a figure to compute.
MYCOBACTERIAL = {
    "ETHAMBUTOL", "PYRAZINAMIDE", "RIFABUTIN", "RIFAMPIN", "RIFAPENTINE",
    "ISONIAZID", "BEDAQUILINE", "CLOFAZIMINE", "CAPREOMYCIN", "CYCLOSERINE",
    "ETHIONAMIDE", "DAPSONE", "AMIKACIN", "STREPTOMYCIN", "PRETOMANID",
}

MYCOBACTERIAL_CAUTION = (
    "mycobacterial regimen: close to existing multi-drug therapy, so the "
    "unmet-need score may be a naming artifact rather than a gap. Read the "
    "standard of care directly before trusting it."
)

# CARE's scope is non-oncology. The trial pool applies that exclusion and
# screen 5 does not, so oncology and transplant pairs reach the grid from
# screen 5 alone. They are MARKED here and kept out of the actionable set, not
# deleted: the fix belongs upstream in screen 5, and deleting them here would
# hide that it is missing. Hand-written and certainly incomplete, so an
# unflagged pair is unchecked rather than cleared.
ONCOLOGY_OR_TRANSPLANT = {
    "IBRUTINIB", "ABIRATERONE", "HYDROXYUREA", "AZACITIDINE", "LOMUSTINE",
    "IMATINIB", "NILOTINIB", "DASATINIB", "BOSUTINIB", "ENZALUTAMIDE",
    "CYCLOPHOSPHAMIDE", "METHOTREXATE", "DOXORUBICIN", "CISPLATIN",
    "CARBOPLATIN", "PACLITAXEL", "DOCETAXEL", "ETOPOSIDE", "VINCRISTINE",
    "RITUXIMAB", "BORTEZOMIB", "LENALIDOMIDE", "THALIDOMIDE", "CYTARABINE",
    "FLUDARABINE", "MELPHALAN", "BUSULFAN", "TEMOZOLOMIDE", "CAPECITABINE",
    "FLUOROURACIL", "GEMCITABINE", "IRINOTECAN", "OXALIPLATIN", "SORAFENIB",
    "SUNITINIB", "ERLOTINIB", "GEFITINIB", "LAPATINIB", "PAZOPANIB",
    "EVEROLIMUS", "SIROLIMUS", "TACROLIMUS", "CYCLOSPORINE",
    "MYCOPHENOLATE", "AZATHIOPRINE", "ANASTROZOLE", "LETROZOLE", "TAMOXIFEN",
    "BICALUTAMIDE", "FLUTAMIDE", "LEUPROLIDE", "MERCAPTOPURINE",
}


def oncology_components(pair):
    return sorted(set(split_pair(pair)) & ONCOLOGY_OR_TRANSPLANT)


def is_comparable(cols):
    return all(cols.get(c) is not None for c in CORE_COLUMNS)


def stage3_rankings(graded):
    rows = []
    for key, rec in graded.items():
        entry = {
            "pair": key,
            "sources": rec["sources"],
            "coverage": f"{rec['coverage']}/{rec['columns_total']}",
            "judged": rec["judged"],
            "ruled_out_on_a_gate": rec["ruled_out_on_a_gate"],
            "columns": rec["columns"],
            "comparable": is_comparable(rec["columns"]),
            "benchmark": rec.get("benchmark"),
            "out_of_scope_oncology_or_transplant": oncology_components(key) or None,
            "caution": (MYCOBACTERIAL_CAUTION
                        if set(split_pair(key)) & MYCOBACTERIAL else None),
        }
        for name, w in WEIGHTINGS.items():
            score, used = weighted(rec["columns"], w)
            entry[name] = score
            entry[name + "_columns_used"] = len(used)
        rows.append(entry)

    ranked = {}
    for name in WEIGHTINGS:
        ordered = sorted(
            [r for r in rows if r[name] is not None and r["comparable"]],
            key=lambda r: (-r[name], -int(r["coverage"].split("/")[0]), r["pair"]),
        )
        for i, r in enumerate(ordered, 1):
            r["rank_" + name] = i
        ranked[name] = [r["pair"] for r in ordered]

    movers = []
    for r in rows:
        a, b = r.get("rank_trial_heavy"), r.get("rank_unmet_need_heavy")
        if a and b:
            movers.append({
                "pair": r["pair"],
                "rank_trial_heavy": a,
                "rank_unmet_need_heavy": b,
                "move": a - b,
                "trial_evidence": r["columns"].get("trial_evidence"),
                "unmet_need": r["columns"].get("unmet_need"),
                "coverage": r["coverage"],
            })
    movers.sort(key=lambda m: -abs(m["move"]))

    comparable = [r for r in rows if r["comparable"]]
    weight_effect = _weight_effect(comparable)

    # The candidates whose standing does not depend on the weighting. This is
    # more useful than either ranking, because it is the set that can be acted on
    # without first deciding how much trial evidence is worth against unmet
    # need. It is also small, and that smallness is the result.
    robust_all = sorted(
        [r for r in comparable
         if (r.get("rank_trial_heavy") or 1 << 30) <= 150
         and (r.get("rank_unmet_need_heavy") or 1 << 30) <= 150],
        key=lambda r: r["rank_trial_heavy"] + r["rank_unmet_need_heavy"],
    )
    robust = [r for r in robust_all
              if not r["out_of_scope_oncology_or_transplant"]]
    robust_excluded = [r for r in robust_all
                       if r["out_of_scope_oncology_or_transplant"]]

    return {
        "stage": 3,
        "name": "rankings: weights applied after the fact",
        "weightings": WEIGHTINGS,
        "core_columns": CORE_COLUMNS,
        "renormalisation": (
            "An unscored column leaves both numerator and denominator, so a "
            "candidate is neither punished nor credited for a column no source "
            "reached. Only candidates with every core column scored are ranked; "
            "the rest are a lead list, because renormalising across whatever "
            "happens to be scored rewards a thin record."
        ),
        "ranked_count": len(comparable),
        "lead_list_count": len(rows) - len(comparable),
        "weight_effect": weight_effect,
        # Named candidates and anything about commercial negotiations stay
        # OUT of this file: it is committed to a public repository, and that
        # repository's own regulatory/README.md bars screening outputs. The
        # interpretation of these scores lives in the project folder's
        # write-up, which is not committed. Here the grouping is computed from
        # the data and carries no names in the source.
        "therapeutic_clusters": _clusters(comparable),
        "robust_to_the_weighting": {
            "rule": "top 150 under both the trial-heavy and unmet-need-heavy weightings",
            "count": len(robust),
            "excluded_as_out_of_scope": [
                {"pair": r["pair"],
                 "components": r["out_of_scope_oncology_or_transplant"]}
                for r in robust_excluded],
            "upstream_fix_still_owed": (
                "Screen 5 never applies the non-oncology exclusion the trial "
                "pool does, so these reach the grid from screen 5. They are "
                "marked here rather than deleted, because the fix belongs in "
                "screen 5 and deleting them would hide that it is missing. "
                "Screen 5's outputs were not rewritten: another thread's "
                "validated counts and write-up rest on them."
            ),
            "note": (
                "Small, and the smallness is the result. This project's own "
                "finding is that unmet need runs opposite to the evidence, and "
                "this is that finding measured with a computed column instead "
                "of a judgement: the overlap between having evidence and having "
                "unmet need is nearly empty."
            ),
            "pairs": [{
                "pair": r["pair"],
                "benchmark": r.get("benchmark"),
                "rank_trial_heavy": r["rank_trial_heavy"],
                "rank_unmet_need_heavy": r["rank_unmet_need_heavy"],
                "trial_evidence": r["columns"].get("trial_evidence"),
                "mechanism": r["columns"].get("mechanism"),
                "unmet_need": r["columns"].get("unmet_need"),
                "substitution": r["columns"].get("substitution"),
                "caution": r["caution"],
            } for r in robust],
        },
        "rows": rows,
        "ranked": ranked,
        "biggest_movers": movers[:40],
    }


def _clusters(comparable):
    """Group the scored candidates by shared component, so a cluster whose
    substitution defence is uniformly weak shows up without anyone naming it.

    Computed, not listed. A component shared by three or more ranked
    candidates is reported with the spread of their substitution scores; where
    that spread is low across the whole group, one shared property is usually
    the cause, and the write-up says which.
    """
    import collections
    by_component = collections.defaultdict(list)
    for r in comparable:
        sub = r["columns"].get("substitution")
        if sub is None:
            continue
        for c in split_pair(r["pair"]):
            by_component[c].append((r["pair"], sub))
    out = {}
    for comp, rows in by_component.items():
        if len(rows) < 3:
            continue
        scores = [s for _, s in rows]
        out[comp] = {
            "candidates": len(rows),
            "substitution_min": min(scores),
            "substitution_max": max(scores),
            "substitution_median": sorted(scores)[len(scores) // 2],
        }
    weak = {k: v for k, v in out.items() if v["substitution_max"] <= 55}
    return {
        "rule": "a component shared by three or more ranked candidates",
        "groups": len(out),
        "groups_whose_best_candidate_still_scores_55_or_less": len(weak),
        "weak_groups": dict(sorted(weak.items(),
                                   key=lambda kv: kv[1]["substitution_max"])),
    }


def _weight_effect(comparable):
    """Does re-weighting toward unmet need actually do anything?

    It can only move a candidate that HAS an unmet-need score. Everywhere else
    the weight drops out of the renormalisation, so the 'unmet-need-heavy'
    ranking is really a 'trial-light' ranking. This measures that directly.
    """
    moved = [r for r in comparable
             if r.get("rank_trial_heavy") and r.get("rank_unmet_need_heavy")
             and r["rank_trial_heavy"] != r["rank_unmet_need_heavy"]]
    with_unmet = [r for r in comparable if r["columns"].get("unmet_need") is not None]
    movers_with_unmet = [r for r in moved if r["columns"].get("unmet_need") is not None]
    return {
        "ranked": len(comparable),
        "have_an_unmet_need_score": len(with_unmet),
        "changed_rank_between_the_two_weightings": len(moved),
        "of_those_that_moved_how_many_have_an_unmet_need_score": len(movers_with_unmet),
        "reading": (
            "Movement between the two weightings comes almost entirely from "
            "de-weighting trial evidence, not from adding unmet need, because "
            "the unmet-need column is empty for all but a handful. The "
            "unmet-need-heavy ranking is a trial-light ranking wearing "
            "another name."
        ),
    }


# ------------------------------------------------------------------- main

BENCHMARK_PAIRS = {
    "BUPROPION+DEXTROMETHORPHAN": "Auvelity",
    "DEXTROMETHORPHAN+QUINIDINE": "Nuedexta",
    "BUPROPION+NALTREXONE": "Contrave",
}


def stage4_validation(universe):
    """Does the grid find the benchmarks without being told to?

    The standard set for any screen here. The answer is a qualified no, and the
    qualification is the point: the grid's universe is inherited from screens
    that remove approved US combinations by design, so Auvelity and Nuedexta
    are not in it at all. They can only be put back by hand, and the trial
    score they are given by hand is what decides where they land. Contrave is
    the only benchmark the grid reaches on inherited data alone.
    """
    import copy

    results = {}
    for seed in [100, 85, 65, 45, None]:
        u = copy.deepcopy(universe)
        for rec in u.values():
            if rec.get("benchmark"):
                rec["source_detail"]["benchmark"]["pivotal_programme"] = seed is not None
        s2 = stage2_columns(u)
        graded = s2.pop("candidates")
        if seed not in (100, None):
            for rec in graded.values():
                if rec.get("benchmark"):
                    rec["columns"]["trial_evidence"] = seed
        s3 = stage3_rankings(graded)
        rows = {r["pair"]: r for r in s3["rows"]}
        results[str(seed)] = {
            "ranked": s3["ranked_count"],
            "ranks": {
                name: rows[p].get("rank_trial_heavy")
                for p, name in BENCHMARK_PAIRS.items()
            },
        }

    return {
        "stage": 4,
        "name": "validation: can the grid rediscover the benchmarks",
        "method": (
            "Each benchmark is injected with its own NDA hidden, as screen 5 "
            "validates itself, then its trial-evidence score is varied to see "
            "how much the result depends on a number supplied by hand."
        ),
        "by_seeded_trial_evidence": results,
        "verdict": {
            "none_of_the_three_is_validated": (
                "CORRECTED. An earlier version of this reported Contrave as "
                "reached on inherited data at rank 99. That was wrong, and the "
                "cause was a bug in screen 5: its validation pass restored only "
                "stage 0, leaving stages 1 to 4 holding the last benchmark's "
                "hidden-NDA universe. The grid read that stage 4 file, so "
                "Contrave was present only because its own approval had been "
                "hidden. With the restore fixed, none of the three benchmarks "
                "is in the grid's universe at all, because every upstream "
                "screen drops approved US combinations by design."
            ),
            "all_three_depend_on_a_hand_supplied_score": (
                "With their trial score supplied by hand at 100 they come 1st, "
                "2nd and 4th; at 65, 2nd, 71st and 239th; removed, none can be "
                "ranked. So their ranks are a product of that input and not a "
                "test of the grid."
            ),
            "what_a_real_validation_needs": (
                "Screen 5 rerun three times, once per benchmark, with that "
                "product's NDA hidden at stage 1, and the grid rebuilt on each "
                "hidden-NDA universe. Then the benchmark's trial record is "
                "found rather than asserted."
            ),
        },
    }


def main():
    os.makedirs(OUT, exist_ok=True)

    s1 = stage1_universe()
    universe = s1.pop("universe")
    write("stage1_universe.json", {**s1, "pairs": sorted(universe)})
    print(f"stage 1: universe {s1['total']} pairs")
    print(f"  by source: {s1['counts_by_source']['by_source']}")

    s2 = stage2_columns(universe)
    graded = s2.pop("candidates")
    write("stage2_columns.json", {**s2, "candidates": graded})
    print("stage 2: column coverage")
    for col, c in sorted(s2["column_coverage"].items(), key=lambda kv: -kv[1]["pct_scored"]):
        print(f"  {col:16s} {c['pct_scored']:5.1f}% scored ({c['scored']}/{c['scored']+c['unscored']})")

    s3 = stage3_rankings(graded)
    write("stage3_rankings.json", s3)

    with open(os.path.join(OUT, "grid.csv"), "w", newline="") as fh:
        cols = ["trial_evidence", "mechanism", "patent_fto", "substitution",
                "regulatory", "safety", "coherence", "unmet_need", "commercial"]
        w = csv.writer(fh)
        w.writerow(["pair", "sources", "coverage", "judged"] + cols
                   + ["trial_heavy", "unmet_need_heavy", "even",
                      "rank_trial_heavy", "rank_unmet_need_heavy"])
        for r in sorted(s3["rows"], key=lambda r: r.get("rank_trial_heavy") or 1 << 30):
            w.writerow([r["pair"], "|".join(r["sources"]), r["coverage"], r["judged"]]
                       + ["" if r["columns"].get(c) is None else r["columns"][c] for c in cols]
                       + [r.get("trial_heavy"), r.get("unmet_need_heavy"), r.get("even"),
                          r.get("rank_trial_heavy"), r.get("rank_unmet_need_heavy")])

    print(f"stage 3: ranked {s3['ranked_count']}, lead list {s3['lead_list_count']}")
    we = s3["weight_effect"]
    print(f"  of {we['ranked']} ranked, {we['have_an_unmet_need_score']} have an unmet-need score")

    s4 = stage4_validation(universe)
    write("stage4_validation.json", s4)
    print("stage 4: benchmark ranks by seeded trial evidence")
    for seed, r in s4["by_seeded_trial_evidence"].items():
        print(f"  seed {seed:>4s}: {r['ranks']}")
    return s1, s2, s3, s4


if __name__ == "__main__":
    main()
