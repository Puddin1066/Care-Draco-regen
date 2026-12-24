#!/usr/bin/env python3
"""
Screen 5 - the Auvelity-benchmarked defensibility screen.

One entry point. Stages run in series, cheapest kill first. Each stage writes its
own intermediate file in output/ so a stage can be rerun without rerunning the rest.

The pattern this screen encodes was derived from Auvelity's own documents, not
assumed.  What actually defends Auvelity (NDA 215430):
  * no drug-substance patent at all - both actives are old generics
  * 154 listed patents, 129 of them carrying a method-of-use code: the moat is
    use claims, not molecules
  * the earliest and broadest listed claim, US 8,569,328 (exp 2032-07-18), is a
    COMPOSITION claim to dextromethorphan + any compound that inhibits CYP2D6.
    Priority 2011, eleven years before approval. The mechanism itself was claimed.
  * the one durable drug-product claim, US 12,156,914 (exp 2043-01-20), is a
    STABILISER claim: bupropion 100-120 mg + cysteine 50-100 mg at a molar ratio
    of 0.5:1 to 1.1:1. Extended release appears only in dependent claims.
  * the dosage form is a bilayer tablet: IMMEDIATE-release dextromethorphan over
    EXTENDED-release bupropion. Bupropion ER already existed as a generic.

So the testable Auvelity pattern is:
  (1) one component inhibits the clearance enzyme of the other, enough to change
      its exposure materially   -> biological
  (2) the pair is not an approved US product, so 505(b)(2) is open and the
      duplicate rule does not bar it                      -> regulatory
  (3) the mechanism composition claim is still unclaimed, and the pair admits a
      mixed-release construction out of release forms that already exist
                                                          -> IP / formulation
  (4) human evidence exists for the combination           -> clinical (scored)
  (5) the market is worth serving                         -> commercial (stub)

Usage:  python3 screen5.py [--stage N] [--validate] [--all-stages]
"""
import argparse, csv, json, os, re, sys
from collections import defaultdict
from datetime import date, datetime
from itertools import combinations

HERE = os.path.dirname(os.path.abspath(__file__))
# Outputs are named candidate lists and must never land inside a checkout of
# the public repository, whose regulatory/README.md bars screening outputs.
# CARE_DATA_ROOT points at private storage; the default is the working folder
# this was built in, and ROOT falls back to the directory above the source
# only when neither applies.
DATA_ROOT = os.environ.get("CARE_DATA_ROOT", "/mnt/project-files")
ROOT = (os.path.join(DATA_ROOT, "patent-screen")
        if os.path.isdir(os.path.join(DATA_ROOT, "patent-screen"))
        else os.path.dirname(HERE))
OUT = os.environ.get("CARE_SCREEN5_OUT", os.path.join(ROOT, "output"))
OB = os.path.join(DATA_ROOT, "care-pipeline/fto/data")
INTERACTION = os.path.join(DATA_ROOT, "interaction-screen")
SCREENS = os.path.join(DATA_ROOT, "care-pipeline/screens")
TODAY = date(2026, 12, 24)
OB_SNAPSHOT = "2026-12-11"

# Auvelity and the other generic+generic benchmarks. Used ONLY by --validate,
# never by the stages themselves, so the screen is never told to find them.
BENCHMARKS = {
    "BUPROPION+DEXTROMETHORPHAN": ("Auvelity", "215430"),
    "DEXTROMETHORPHAN+QUINIDINE": ("Nuedexta", "021879"),
    "BUPROPION+NALTREXONE":       ("Contrave", "200063"),
}

SALT_SUFFIXES = [
    " HYDROCHLORIDE"," HYDROBROMIDE"," SULFATE"," MALEATE"," TARTRATE"," CITRATE",
    " FUMARATE"," MESYLATE"," SUCCINATE"," ACETATE"," SODIUM"," POTASSIUM",
    " CALCIUM"," MAGNESIUM"," PHOSPHATE"," NITRATE"," BESYLATE"," TOSYLATE",
    " LACTATE"," GLUCONATE"," BITARTRATE"," DIHYDRATE"," MONOHYDRATE",
    " HYCLATE"," PAMOATE"," DECANOATE"," ENANTHATE"," PROPIONATE"," VALERATE",
    " DIPROPIONATE"," FUROATE"," XINAFOATE"," BROMIDE"," CHLORIDE"," IODIDE",
    " OXALATE"," STEARATE"," PALMITATE"," NAPSYLATE"," EDISYLATE"," ESYLATE",
    " TRIHYDRATE"," ANHYDROUS",
]
def base_name(x):
    n = (x or "").strip().upper()
    changed = True
    while changed:
        changed = False
        for s in SALT_SUFFIXES:
            if n.endswith(s) and len(n) > len(s) + 2:
                n = n[: -len(s)]; changed = True
    return n.strip()

def _date(s):
    s = (s or "").strip()
    if not s or s.upper().startswith("APPROVED PRIOR"):
        return None
    try:
        return datetime.strptime(s, "%b %d, %Y").date()
    except ValueError:
        return None

def _read(name):
    with open(os.path.join(OB, name), encoding="utf-8", errors="replace") as f:
        return list(csv.DictReader(f, delimiter="~"))

def _write(stage, obj):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, f"stage{stage}.json")
    with open(p, "w") as f:
        json.dump(obj, f, indent=1)
    return p

def _load(stage):
    with open(os.path.join(OUT, f"stage{stage}.json")) as f:
        return json.load(f)

def _ingredients(s):
    return [c.strip().upper() for c in (s or "").split(";") if c.strip()]

def _module(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def _duplication():
    return _module("duplication")


def _safety():
    return _module("safety")


def _coherence():
    return _module("coherence")


def _coadmin():
    path = os.path.join(SCREENS, "screen2_trials_coadmin.json")
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return json.load(f).get("pairs", [])

def _roles():
    """FDA's clinical CYP substrate/inhibitor table, 244 substances."""
    path = os.path.join(INTERACTION, "data", "interaction_roles.json")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return {k: v for k, v in json.load(f).get("drugs", {}).items() if v}


# ---------------------------------------------------------------- stage 0
def stage0(exclude_ndas=(), exclude_combo=None):
    """Build the Orange Book view every later stage reads.

    exclude_ndas lets --validate roll the book back so a benchmark's own NDA and
    patents are invisible, which is the only honest way to ask whether the screen
    would have found it before it existed.
    """
    products, patents, excl = _read("products.txt"), _read("patent.txt"), _read("exclusivity.txt")
    exclude = set(exclude_ndas)
    # hiding one NDA is not enough: a benchmark combination may also have ANDAs,
    # so --validate hides every application for the whole ingredient set
    if exclude_combo:
        target = frozenset(exclude_combo)
        for r in products:
            if frozenset(base_name(c) for c in _ingredients(r["Ingredient"])) == target:
                exclude.add(r["Appl_No"])

    blocked = set()                      # (type, appl, prod) under live IP
    pat_by_app = defaultdict(list)
    for p in patents:
        if p["Appl_No"] in exclude:
            continue
        key = (p["Appl_Type"], p["Appl_No"], p["Product_No"])
        d = _date(p["Patent_Expire_Date_Text"])
        live = bool(d and d > TODAY and (p.get("Delist_Flag") or "").strip() != "Y")
        pat_by_app[p["Appl_No"]].append({
            "patent": p["Patent_No"],
            "expires": p["Patent_Expire_Date_Text"],
            "substance": (p.get("Drug_Substance_Flag") or "").strip() == "Y",
            "product": (p.get("Drug_Product_Flag") or "").strip() == "Y",
            "use_code": (p.get("Patent_Use_Code") or "").strip(),
            "live": live,
        })
        if live:
            blocked.add(key)
    for e in excl:
        if e["Appl_No"] in exclude:
            continue
        d = _date(e["Exclusivity_Date"])
        if d and d > TODAY:
            blocked.add((e["Appl_Type"], e["Appl_No"], e["Product_No"]))

    ORAL_SOLID_PREFIX = ("TABLET", "CAPSULE", "GRANULE", "POWDER", "FILM")
    marketed, clean_anda, any_anda = defaultdict(set), defaultdict(set), defaultdict(set)
    oral_solid, otc = set(), set()
    release_forms = defaultdict(set)      # base ingredient -> {IR, ER, DR}
    combos_all, combos_marketed = defaultdict(set), defaultdict(set)
    combo_app = defaultdict(set)

    for r in products:
        if r["Appl_No"] in exclude:
            continue
        typ = (r["Type"] or "").strip().upper()
        mk = typ in ("RX", "OTC")
        key = (r["Appl_Type"], r["Appl_No"], r["Product_No"])
        dfr = (r["DF;Route"] or "")
        df = dfr.split(";")[0].strip().upper()
        rt = dfr.split(";")[-1].strip().upper()
        ings = [base_name(c) for c in _ingredients(r["Ingredient"])]

        if len(ings) >= 2:
            fs = frozenset(ings)
            combos_all[fs].add(r["Trade_Name"])
            combo_app[fs].add(r["Appl_No"])
            if mk:
                combos_marketed[fs].add(r["Trade_Name"])
        if not mk:
            continue
        for c in ings:
            marketed[c].add(key)
            if typ == "OTC":
                otc.add(c)
            if r["Appl_Type"] == "A":
                any_anda[c].add(key)
                if key not in blocked:
                    clean_anda[c].add(key)
            if "ORAL" in rt and df.startswith(ORAL_SOLID_PREFIX):
                oral_solid.add(c)
                if "EXTENDED RELEASE" in df:
                    release_forms[c].add("ER")
                elif "DELAYED RELEASE" in df:
                    release_forms[c].add("DR")
                else:
                    release_forms[c].add("IR")

    free = {c for c in clean_anda if clean_anda[c]}
    free_oral = sorted(free & oral_solid)

    view = {
        "snapshot": OB_SNAPSHOT,
        "as_of": TODAY.isoformat(),
        "excluded_ndas": sorted(exclude),
        "counts": {
            "marketed_molecules": len(marketed),
            "with_any_anda": len(any_anda),
            "generic_and_ip_free": len(free),
            "free_and_oral_solid": len(free_oral),
            "us_combination_ingredient_sets": len(combos_all),
            "us_two_drug_sets": sum(1 for k in combos_all if len(k) == 2),
        },
        "free_oral": free_oral,
        "otc": sorted(otc & free),
        "release_forms": {c: sorted(v) for c, v in release_forms.items() if c in free},
        "us_combos": {"+".join(sorted(k)): sorted(v) for k, v in combos_all.items()},
        "us_combo_apps": {"+".join(sorted(k)): sorted(v) for k, v in combo_app.items()},
        "patents_by_app": {k: v for k, v in pat_by_app.items()},
    }
    _write(0, view)
    return view


# ---------------------------------------------------------------- stage 1
ONCOLOGY_TERMS = (
    "cancer", "carcinoma", "tumor", "tumour", "neoplas", "leukemia",
    "leukaemia", "lymphoma", "myeloma", "sarcoma", "melanoma", "glioma",
    "glioblastoma", "metastat", "malignan", "oncolog", "mesothelioma",
    "myelodysplastic", "myelofibrosis", "blastoma", "adenocarcinoma",
    "chemotherapy", "hodgkin",
)

# Condition strings that say nothing about the disease, so they must not be
# counted as evidence of a non-oncology use. Screen 5's coherence gate hit the
# same trap: before these were excluded, every pair looked coherent.
_UNINFORMATIVE = (
    "healthy", "pharmacokinetic", "bioequivalence", "drug interaction",
    "quality of life", "safety", "toxicity", "adverse", "nausea", "vomiting",
    "pain", "anemia", "anaemia", "neutropenia", "mucositis", "fatigue",
    "thrombocytopenia", "infection", "fever", "neuropathy",
)


def _is_oncology(condition):
    c = (condition or "").lower()
    return any(t in c for t in ONCOLOGY_TERMS)


def _informative(condition):
    c = (condition or "").lower()
    return bool(c) and not any(t in c for t in _UNINFORMATIVE)


def _oncology_only_pairs():
    """Pairs every one of whose informative trial conditions is oncological.

    Supportive-care conditions (nausea, pain, neutropenia, mucositis) are not
    counted as a non-oncology use, because they are what an oncology trial
    measures; otherwise almost every oncology pair would look mixed.
    """
    out = set()
    for row in _coadmin():
        key = "+".join(sorted(base_name(c) for c in row["pair"].split("+")))
        conds = []
        for s in row.get("studies") or []:
            conds += s.get("conditions") or []
        informative = [c for c in conds if _informative(c)]
        if not informative:
            continue
        if all(_is_oncology(c) for c in informative):
            out.add(key)
    return out


def stage1(view=None):
    """Regulatory availability. The cheapest kill: pure table lookup, no network.

    Keeps a pair only if both components are generic and free of live IP, both
    exist as oral solids, and the PAIR is not already an approved US combination.
    That last test is not only commercial: FDA refuses to file a 505(b)(2) for a
    drug that duplicates a listed drug (ANDA-vs-505(b)(2) guidance, sec IV.A.1).
    """
    view = view or _load(0)
    free = set(view["free_oral"])
    existing = set(view["us_combos"])

    universe, provenance = set(), defaultdict(set)

    # source A, generated here and not inherited: every pair of free oral components
    # where one inhibits a CYP enzyme the other is a substrate of. Generating it in
    # this script rather than reading screen 4's output matters for validation,
    # because screen 4 strips pairs that are already US products - which is every
    # benchmark.
    roles = _roles()
    inhibitors = {d: v["inhibits"] for d, v in roles.items() if v.get("inhibits")}
    substrates = {d: v["substrate_of"] for d, v in roles.items() if v.get("substrate_of")}
    for inh, enzymes in inhibitors.items():
        for sub, subenz in substrates.items():
            if inh == sub:
                continue
            if not (set(enzymes) & set(subenz)):
                continue
            key = "+".join(sorted((base_name(inh), base_name(sub))))
            universe.add(key); provenance[key].add("mechanism")

    # source B: the FULL co-administration trial pool, 6,558 free pairs, not the
    # narrowed 805-pair intersection. A pharmacodynamic combination leaves no trace
    # in any interaction table - Contrave is the proof - so the only way to reach
    # that family is human precedent.
    for row in _coadmin():
        key = "+".join(sorted(base_name(c) for c in row["pair"].split("+")))
        universe.add(key); provenance[key].add("trials")

    # CARE's scope is non-oncology, and the trial pool applies that exclusion
    # where this screen did not, so oncology pairs were reaching the unified
    # grid through screen 5 alone. Matched to the trial pool's own approach:
    # the exclusion is by TRIAL CONDITION, not by a list of oncology drugs.
    # Recovering the pool's dropped pairs shows dexamethasone, prednisone,
    # acetaminophen, metformin and hydrochlorothiazide among them, which are
    # not oncology drugs - they were dropped for the condition they were
    # studied in. A drug list would wrongly exclude methotrexate in rheumatoid
    # arthritis. A pair is dropped only when EVERY one of its trial conditions
    # is oncological, so a drug used in both settings survives on its
    # non-oncology use.
    onc_only = _oncology_only_pairs()

    kept, drops = [], defaultdict(int)
    for key in sorted(universe):
        comps = key.split("+")
        if len(comps) != 2:
            drops["not_a_two_drug_pair"] += 1; continue
        if not all(c in free for c in comps):
            drops["component_not_generic_or_not_ip_free"] += 1; continue
        if key in existing:
            drops["already_an_approved_us_combination"] += 1; continue
        if key in onc_only:
            drops["studied_only_in_oncology_out_of_scope"] += 1; continue
        kept.append({"pair": key, "components": comps,
                     "sources": sorted(provenance[key])})

    res = {"stage": 1, "name": "regulatory availability",
           "cost": "local table lookup, no network, ~2s",
           "universe_in": len(universe), "kept": len(kept), "removed": dict(drops),
           "pairs": kept}
    _write(1, res)
    return res


# ---------------------------------------------------------------- stage 2
STOPWORDS = {"disease","diseases","disorder","disorders","syndrome","chronic","acute",
 "primary","secondary","type","stage","severe","moderate","mild","adult","adults",
 "children","patients","treatment","and","of","the","in","with","or","to","a","i","ii",
 "iii","iv","new","other","unspecified","related","associated","induced","refractory"}

def _tokens(cond):
    return {w for w in re.split(r"[^a-z0-9]+", (cond or "").lower())
            if len(w) > 3 and w not in STOPWORDS}

def _condition_vocabulary():
    """Per-drug disease vocabulary, built from every co-administration trial the
    drug appears in. ClinicalTrials.gov is the only therapeutic-area source wired
    into this project; the Orange Book carries no drug class."""
    vocab, pair_conditions = defaultdict(set), {}
    if True:
        for row in _coadmin():
            comps = [base_name(c) for c in row["pair"].split("+")]
            conds = {c for st in row.get("studies", []) for c in (st.get("conditions") or [])}
            toks = set()
            for c in conds:
                toks |= _tokens(c)
            for c in comps:
                vocab[c] |= toks
            pair_conditions["+".join(sorted(comps))] = sorted(conds)[:12]
    return vocab, pair_conditions


def _pd_bar(pre):
    """The bar a pharmacodynamic candidate has to clear.

    Without it the pd track readmits the whole co-administration pool, which is
    not a screen. Since there is no mechanism source for this family, the evidence
    has to carry the weight: a late-phase trial, or posted results, or a trial of
    at least 100 patients.
    """
    if not pre:
        return False
    return bool(pre["late_phase"] or pre["with_results"] or pre["n_over_100"])


def _coverage(roles):
    """How many substances each mechanism class can actually be read for.

    A mechanism with thin data looks empty rather than absent, so this is reported
    beside every run. The source is FDA's clinical CYP and transporter examples
    table, 244 substances, against 655 free oral components.
    """
    enz_i, enz_s = defaultdict(int), defaultdict(int)
    tr_i, tr_s = defaultdict(int), defaultdict(int)
    for v in roles.values():
        for e in (v.get("inhibits") or {}): enz_i[e] += 1
        for e in (v.get("substrate_of") or {}): enz_s[e] += 1
        for t in (v.get("transporter_inhibits") or []): tr_i[t] += 1
        for t in (v.get("transporter_substrate_of") or []): tr_s[t] += 1
    return {
        "source": "FDA clinical CYP and transporter examples table, 244 substances",
        "free_oral_components": 655,
        "cyp_enzymes": {e: {"inhibitors": enz_i[e], "substrates": enz_s[e]}
                        for e in sorted(set(enz_i) | set(enz_s))},
        "transporters": {t: {"inhibitors": tr_i[t], "substrates": tr_s[t]}
                         for t in sorted(set(tr_i) | set(tr_s))},
        "ugt_glucuronidation": "NO ROWS. FDA's clinical table carries no UGT "
                               "inhibitor or substrate assignments, so UGT-mediated "
                               "potentiation cannot be screened from this source at "
                               "all. It is unscreened, not absent.",
        "plasma_protein_binding_displacement": "NO SOURCE wired into this project. "
                                               "Unscreened.",
        "pharmacodynamic_potentiation": "NO MECHANISM SOURCE. Reached only through "
                                        "human precedent in the trial pool, so the "
                                        "mechanism of every pd_candidate is unread.",
    }


def stage2(prev=None):
    """Biological. Two tests, both local.

    2a MECHANISM. Auvelity's mechanism is that one component competitively
       inhibits the CYP enzyme clearing the other, raising its exposure: the label
       reports the dextromethorphan accumulation ratio going from 1.4 to 32 on AUC.
       So the gate wants a named enzyme, a named inhibitor and substrate, and a
       graded effect of at least tier B.

    2b THERAPEUTIC COHERENCE. This is what separates a product from a warning.
       Most strong metabolic interactions are ones clinicians are told to avoid:
       the raised exposure is a harm. In Auvelity it is the point, because both
       components act in the same disease. The test is that the two components
       share a disease vocabulary, or that the pair itself has been given together
       in a trial. The second clause matters: in Nuedexta the inhibitor is
       quinidine, a cardiac drug with no therapeutic business in pseudobulbar
       affect, carried purely as a booster - coherence alone would throw it out.
    """
    prev = prev or _load(1)
    roles = _roles()
    dup = _duplication()
    saf = _safety()
    coh = _coherence()
    coh_profiles = coh.profiles(_coadmin(), base_name)
    safety_exceptions = []
    coherence_tiers = defaultdict(int)
    vocab, pair_conditions = _condition_vocabulary()
    # strength of the human precedent behind each co-administered pair
    precedent = {}
    for row in _coadmin():
        key = "+".join(sorted(base_name(c) for c in row["pair"].split("+")))
        st = row.get("studies", [])
        precedent[key] = {
            "n_studies": len(st),
            "with_results": sum(1 for x in st if x.get("has_results")),
            "late_phase": sum(1 for x in st
                              if any(ph in ("PHASE3", "PHASE4") for ph in (x.get("phases") or []))),
            "n_over_100": sum(1 for x in st if (x.get("n") or 0) >= 100),
        }

    # FDA grades the expected AUC rise from inhibitor strength and substrate
    # sensitivity. Tier A is a 5-fold or greater rise, the band Auvelity sits in.
    STRENGTH = {"strong": 3, "moderate": 2, "weak": 1}
    SENS = {"sensitive": 2, "moderate": 1}
    def _mechanisms(a, b):
        out = []
        for inh, sub in ((a, b), (b, a)):
            ri, rs = roles.get(inh), roles.get(sub)
            if not ri or not rs:
                continue
            for enz, strength in (ri.get("inhibits") or {}).items():
                sens = (rs.get("substrate_of") or {}).get(enz)
                if not sens:
                    continue
                sc = STRENGTH.get(strength, 1) + SENS.get(sens, 1)
                tier = "A" if sc >= 5 else "B" if sc >= 4 else "C" if sc >= 3 else "D"
                out.append({"type": "cyp_inhibition", "enzyme": enz, "inhibitor": inh,
                            "substrate": sub, "inhibitor_strength": strength,
                            "substrate_sensitivity": sens, "tier": tier,
                            "expected_auc_change": {"A": ">=5x", "B": "2-5x",
                                                    "C": "1.25-2x", "D": "<1.25x"}[tier]})
        return out

    def _transport(a, b):
        out = []
        for inh, sub in ((a, b), (b, a)):
            ri, rs = roles.get(inh), roles.get(sub)
            if not ri or not rs:
                continue
            shared_t = set(ri.get("transporter_inhibits") or []) & \
                       set(rs.get("transporter_substrate_of") or [])
            for t in sorted(shared_t):
                out.append({"type": "transporter_inhibition", "transporter": t,
                            "inhibitor": inh, "substrate": sub, "tier": "T",
                            "expected_auc_change": "not graded by FDA"})
        return out

    TIER_RANK = {"A": 3, "B": 2, "C": 1, "D": 0, "T": 0}
    kept, drops = [], defaultdict(int)
    tracks = defaultdict(int)
    for p in prev["pairs"]:
        a, b = p["components"]
        verdict, why = dup.check(a, b)
        if verdict == "drop":
            drops["one_component_is_the_other_s_active_metabolite"] += 1; continue

        # 2c SAFETY. Additive toxicity is not potentiation. Dropped here rather than
        # later because it is a table lookup and costs nothing, and because the IP
        # stage should not be spent on a pair nobody could prescribe.
        sv, sclasses, swhy = saf.check(a, b)
        if sv == "drop":
            drops["2c_additive_toxicity_same_risk_class"] += 1
            pre = precedent.get(p["pair"])
            if pre and _pd_bar(pre):
                # established dual therapy exists, e.g. aspirin with clopidogrel, so
                # record it for review instead of losing it silently
                safety_exceptions.append({"pair": p["pair"], "risk_classes": sclasses,
                                          "reason": swhy, "precedent": pre})
            continue
        shared = vocab.get(a, set()) & vocab.get(b, set())
        co_trialled = p["pair"] in pair_conditions
        coherent = bool(shared) or co_trialled

        enz = _mechanisms(a, b)
        strong_enz = [m for m in enz if TIER_RANK.get(m["tier"], 0) >= 2]
        trans = _transport(a, b)

        # three tracks, admitted on different evidence and never conflated
        if strong_enz:
            track, best = "pk_enzyme", max(strong_enz, key=lambda m: TIER_RANK[m["tier"]])
        elif trans:
            track, best = "pk_transporter", trans[0]
        elif co_trialled and shared and _pd_bar(precedent.get(p["pair"])):
            track, best = "pd_candidate", {
                "type": "pharmacodynamic_candidate", "enzyme": None,
                "inhibitor": None, "substrate": None, "tier": "PD",
                "expected_auc_change": "none: no clearance change found"}
        else:
            if enz:
                drops["enzyme_interaction_too_weak_tier_c_or_d"] += 1
            elif co_trialled:
                drops["co_administered_but_precedent_too_thin_for_a_pd_candidate"] += 1
            else:
                drops["no_mechanism_and_never_co_administered"] += 1
            continue

        if track != "pd_candidate" and not coherent:
            drops["shares_no_disease_and_never_co_administered"] += 1; continue

        tracks[track] += 1
        q = dict(p)
        q["track"] = track
        q["mechanism"] = {k: best.get(k) for k in
                          ("type", "enzyme", "transporter", "inhibitor", "substrate",
                           "tier", "expected_auc_change") if k in best}
        q["all_mechanisms"] = {"enzyme": enz, "transporter": trans}
        # 2d THERAPEUTIC COHERENCE. Scored, not filtered: a hard gate here removes
        # Nuedexta, an approved marketed product, because it is a booster combination.
        ctier, cscore, cdetail = coh.check(
            coh_profiles, a, b,
            inhibitor=best.get("inhibitor"), substrate=best.get("substrate"))
        coherence_tiers[ctier] += 1
        q["precedent"] = precedent.get(p["pair"], {})
        q["duplication"] = {"verdict": verdict, "reason": why}
        q["coherence_tier"] = {"tier": ctier, "score": cscore, **cdetail}
        q["coherence"] = {"shared_disease_terms": sorted(shared)[:10],
                          "n_shared_terms": len(shared),
                          "co_administered_in_a_trial": co_trialled,
                          "trial_conditions": pair_conditions.get(p["pair"], [])}
        kept.append(q)

    res = {"stage": 2, "name": "biological: potentiation by any mechanism",
           "cost": "local, reads the FDA DDI table and the full trial pool, ~15s",
           "tracks": dict(tracks),
           "mechanism_coverage": _coverage(roles),
           "duplication_check": dup.coverage(),
           "safety_gate": saf.coverage(),
           "coherence_gate": coh.coverage(coh_profiles),
           "coherence_tiers": dict(coherence_tiers),
           "safety_exceptions_for_review": sorted(
               safety_exceptions, key=lambda x: -x["precedent"]["n_studies"])[:40],
           "safety_exceptions_total": len(safety_exceptions),
           "note": "Three tracks on different evidence. pk_enzyme is graded by FDA, so "
                   "it can be ranked on magnitude. pk_transporter is not graded by FDA "
                   "at all, so it is admitted but carries no effect size. pd_candidate "
                   "has no mechanism source anywhere in this project: it is admitted on "
                   "human precedent and the mechanism is unread, which is honest rather "
                   "than empty. Absence from the FDA table is thin evidence, not a "
                   "negative, and UGT has no rows in it at all.",
           "pairs_in": len(prev["pairs"]), "kept": len(kept), "removed": dict(drops),
           "pairs": kept}
    _write(2, res)
    return res


# ---------------------------------------------------------------- stage 3
def stage3(prev=None, view=None):
    """IP and formulation defensibility. The stage this screen exists for.

    Three computable tests, all from the Orange Book:

    a) MECHANISM CLAIM OPEN.  Auvelity's broadest listed claim covers
       dextromethorphan + any CYP2D6 inhibitor, so for any new pair the first
       question is whether somebody already holds the equivalent claim. Fully
       answering that needs claim text. The computable proxy is whether either
       component already sits in an approved US combination carrying live patents
       - that is where such a claim would be listed.

    b) MIXED-RELEASE HEADROOM.  Auvelity is IR dextromethorphan over ER bupropion,
       and bupropion ER already existed as a generic. So the test is whether the
       components between them already come in both an immediate-release and a
       modified-release oral solid. If they do, the bilayer construction needs no
       new release technology, only the combination of two that exist.

    c) FILING ROUTE.  A different release profile from an approved product bars an
       ANDA but not a 505(b)(2): FDA's guidance says an extended-release product
       "may intentionally differ in its pharmacokinetic profile" (fn 52) and that
       formulation changes point to 505(b)(2) (sec IV.B.3.a). Recorded, not gated.
    """
    prev = prev or _load(2)
    view = view or _load(0)
    rel = view["release_forms"]
    pats = view["patents_by_app"]
    combo_app = view["us_combo_apps"]

    # which components already appear in a live-patented US combination
    encumbered_in_combo = defaultdict(list)
    for key, apps in combo_app.items():
        for app in apps:
            live = [x for x in pats.get(app, []) if x["live"]]
            if live:
                for c in key.split("+"):
                    encumbered_in_combo[c].append(
                        {"combo": key, "nda": app, "live_patents": len(live),
                         "latest": max(x["expires"] for x in live)})

    kept, drops = [], defaultdict(int)
    for p in prev["pairs"]:
        a, b = p["components"]
        forms = {c: rel.get(c, []) for c in (a, b)}
        allf = set(forms[a]) | set(forms[b])
        mixed = ("IR" in allf) and bool(allf & {"ER", "DR"})
        if not mixed:
            drops["no_mixed_release_headroom_in_existing_forms"] += 1; continue

        enc = {c: encumbered_in_combo.get(c, []) for c in (a, b)}
        blockers = [e for c in (a, b) for e in enc[c]]
        q = dict(p)
        q["formulation"] = {
            "release_forms": forms,
            "mixed_release_available": mixed,
            "ir_component": [c for c in (a, b) if "IR" in forms[c]],
            "modified_release_component": [c for c in (a, b)
                                           if set(forms[c]) & {"ER", "DR"}],
        }
        q["ip"] = {
            "component_in_live_patented_us_combination": bool(blockers),
            "related_combination_patents": sorted(
                blockers, key=lambda x: -x["live_patents"])[:5],
            "mechanism_claim_status": ("needs claim reading"
                                       if blockers else "no listed blocker found"),
            "filing_route": "505(b)(2) available: pair is not a listed duplicate",
        }
        kept.append(q)

    res = {"stage": 3, "name": "IP and formulation defensibility",
           "cost": "local Orange Book joins, ~3s; claim reading is NOT done here",
           "coverage_warning":
               "This stage reads patent METADATA for all 591 US combination "
               "ingredient sets, and patent CLAIMS for none of them. Claim text is "
               "available only one patent at a time through a browser or Patsnap, "
               "so claim-level freedom to operate stays a manual step on the "
               "shortlist. Treat 'no listed blocker found' as a lead, not a verdict.",
           "pairs_in": len(prev["pairs"]), "kept": len(kept), "removed": dict(drops),
           "pairs": kept}
    _write(3, res)
    return res


# ---------------------------------------------------------------- stage 4
def stage4(prev=None):
    """Clinical evidence. SCORED, NOT GATED, and run late on purpose.

    Two reasons it is not a filter. It is the expensive read, so it should not be
    spent on candidates the patent stage would have discarded. And this project's
    own finding is that unmet need runs opposite to the evidence: the conditions
    with nothing approved are the ones with no combination trial. A hard clinical
    filter here would delete the high-unmet-need pairs by construction.
    """
    prev = prev or _load(3)
    spath = os.path.join(SCREENS, "screen_intersection_final.json")
    trials = {}
    if os.path.exists(spath):
        with open(spath) as f:
            for row in json.load(f).get("pool", []):
                key = "+".join(sorted(base_name(c) for c in row["pair"].split("+")))
                trials[key] = row

    out = []
    for p in prev["pairs"]:
        t = trials.get(p["pair"])
        q = dict(p)
        if not t:
            q["clinical"] = {"score": 0, "evidence": "no co-administration trial found",
                             "n_studies": 0}
        else:
            studies = t.get("studies", [])
            with_results = [s for s in studies if s.get("has_results")]
            late = [s for s in studies
                    if any(ph in ("PHASE3", "PHASE4") for ph in (s.get("phases") or []))]
            big = [s for s in studies if (s.get("n") or 0) >= 100]
            score = min(5, len(with_results)) + 2 * min(2, len(late)) + min(3, len(big))
            q["clinical"] = {
                "score": score, "n_studies": len(studies),
                "with_results": len(with_results), "phase_3_or_4": len(late),
                "n_over_100": len(big),
                "conditions": sorted({c for s in studies for c in (s.get("conditions") or [])})[:8],
            }
        out.append(q)

    # Trial volume cuts both ways. A pair given together in many late-phase trials
    # may ALREADY be standard practice, which is the opposite of what CARE wants:
    # two loose prescriptions are then the standard of care and there is nothing to
    # own. But volume cannot tell that apart from a pair somebody already developed
    # INTO a product - in the Contrave validation run, the product's own pivotal
    # trials read as established practice and buried it. So the flag is raised for a
    # human to judge and is NOT scored, because scoring it was guessing.
    TIER = {"A": 3, "B": 2, "T": 1, "PD": 1}
    for q in out:
        pre = q.get("precedent") or {}
        established = bool(pre.get("n_studies", 0) >= 10 and pre.get("late_phase", 0) >= 3)
        q["established_practice"] = {
            "likely": established,
            "why": ("given together in %d trials, %d of them late phase, so the loose "
                    "components are probably already the standard of care"
                    % (pre.get("n_studies", 0), pre.get("late_phase", 0)))
            if established else "no sign the pair is already routine",
        }
        q["composite"] = (
            q["clinical"]["score"] * 2
            + TIER.get(q["mechanism"]["tier"], 0) * 2
            + min(4, q["coherence"]["n_shared_terms"] // 5)
            + (3 if q["coherence"]["co_administered_in_a_trial"] else 0)
            + (0 if q["ip"]["component_in_live_patented_us_combination"] else 3)
            + q.get("coherence_tier", {}).get("score", 0)
        )
    # ranked within each track, because the tracks rest on different evidence and
    # a pd_candidate's only signal is trial volume: it cannot be compared on
    # magnitude with a tier A enzyme interaction
    order = {"pk_enzyme": 0, "pk_transporter": 1, "pd_candidate": 2}
    out.sort(key=lambda x: (order.get(x.get("track"), 9), -x["composite"],
                            -x["clinical"]["score"], x["pair"]))
    by_track = defaultdict(int); est = defaultdict(int)
    for q in out:
        by_track[q.get("track")] += 1
        if q["established_practice"]["likely"]:
            est[q.get("track")] += 1
    res = {"stage": 4, "name": "clinical evidence (scored, not gated)",
           "by_track": dict(by_track),
           "likely_established_practice_by_track": dict(est),
           "cost": "local read of the trial pool, ~1s; reading the trials "
                   "themselves is the expensive manual step and is not done here",
           "pairs_in": len(prev["pairs"]), "kept": len(out), "removed": {},
           "pairs": out}
    _write(4, res)
    return res


# ---------------------------------------------------------------- stage 5
CMS_SOURCES = {
    "part_d_spending_by_drug": {
        "host": "data.cms.gov",
        "dataset": "Medicare Part D Spending by Drug",
        "covers": "per-drug total spending, claim count, beneficiary count and "
                  "average spending per dosage unit, for drugs dispensed under "
                  "Part D, by brand and generic name, one row per year",
        "misses": "anything not dispensed under Part D: Part B buy-and-bill, "
                  "commercial plans, Medicaid, cash. No prevalence, no formulary tier.",
    },
    "part_b_spending_by_drug": {
        "host": "data.cms.gov",
        "dataset": "Medicare Part B Spending by Drug",
        "covers": "the same measures for drugs administered by a clinician, which "
                  "is where a non-retail channel would show up",
        "misses": "retail dispensing, and all non-Medicare payers",
    },
    "catalog": {"host": "catalog.data.gov",
                "dataset": "the open-data catalogue that resolves those dataset ids"},
}

def stage5(prev=None):
    """Commercial, by analogy to what Medicare already pays for a comparator.

    The route came from the programme's owner and it is a real one: you cannot
    get a market size out of any FDA file, but you CAN read what the payer
    actually reimburses for an analog. The design is to price each candidate
    against the nearest already-reimbursed product in the same indication, the
    brand and the generic alike, and to record which analog was used and why.

    It does not run here. Both hosts that carry the files are blocked from this
    environment: data.cms.gov and catalog.data.gov. Rather than fill the gate with
    figures from memory or from a secondary site, the stage reports the block and
    passes every candidate through. Allowing those two hosts in Network access
    turns it on with no other change.
    """
    prev = prev or _load(4)
    reachable = False                      # set by _cms_probe() once a host is allowed
    pairs = prev["pairs"]
    for q in pairs:
        q["commercial"] = {"status": "not evaluated", "reason": "CMS host blocked"}
    res = {"stage": 5, "name": "commercial: reimbursement of the nearest analog",
           "status": "STUB - passes all through",
           "cost": "none while blocked; a few seconds per analog once reachable",
           "intended_source": CMS_SOURCES,
           "blocked_hosts": ["data.cms.gov", "catalog.data.gov"],
           "what_it_would_do": [
               "map each candidate to the nearest reimbursed analog by indication",
               "read that analog's average spending per dosage unit and beneficiary "
               "count from Part D, or Part B where the channel is clinician-administered",
               "record the analog, the year, and why the analog fits",
           ],
           "not_done": "no market size, prevalence or reimbursement figure is "
                       "supplied from memory or from a secondary site",
           "pairs_in": len(pairs), "kept": len(pairs), "removed": {}, "pairs": pairs}
    _write(5, res)
    return res


# ---------------------------------------------------------------- validation
def validate():
    """Would the screen have found the benchmarks before they existed?

    Asking that against today's Orange Book is meaningless: stage 1 kills every
    benchmark as an approved US combination. So the book is rolled back by hiding
    each benchmark's own NDA and patents, and the screen is then run blind.
    """
    report = {}
    for pair, (brand, nda) in BENCHMARKS.items():
        v = stage0(exclude_ndas=(nda,), exclude_combo=pair.split("+"))
        s1 = stage1(v)
        at1 = any(p["pair"] == pair for p in s1["pairs"])
        s2 = stage2(s1); at2 = any(p["pair"] == pair for p in s2["pairs"])
        s3 = stage3(s2, v); at3 = any(p["pair"] == pair for p in s3["pairs"])
        s4 = stage4(s3)
        rank = next((i + 1 for i, p in enumerate(s4["pairs"]) if p["pair"] == pair), None)
        report[brand] = {
            "pair": pair, "nda_hidden": nda,
            "survived_stage1_regulatory": at1,
            "survived_stage2_biological": at2,
            "survived_stage3_ip_formulation": at3,
            "rank_after_clinical_scoring": rank,
            "out_of": len(s4["pairs"]),
            "rediscovered": bool(at3),
        }
    # Restore the stage files to production state. This used to call stage0()
    # alone, which rewrote stage0.json and LEFT STAGES 1 TO 4 holding the last
    # benchmark's hidden-NDA universe. Anything reading stage4.json after a
    # validation run therefore inherited a universe with that product's own
    # approval hidden: the unified grid did exactly that, and so reported
    # Contrave as reached on inherited data when it was only present because
    # its own NDA had been hidden. Every stage must be rerun, not just stage 0.
    view = stage0()
    s1 = stage1(view)
    s2 = stage2(s1)
    s3 = stage3(s2, view)
    s4 = stage4(s3)
    stage5(s4)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "validation.json"), "w") as f:
        json.dump(report, f, indent=1)
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", type=int, help="rerun one stage from the previous stage's file")
    ap.add_argument("--validate", action="store_true", help="benchmark rediscovery test")
    args = ap.parse_args()

    if args.validate:
        print(json.dumps(validate(), indent=1)); return
    if args.stage is not None:
        fn = {0: stage0, 1: stage1, 2: stage2, 3: stage3, 4: stage4, 5: stage5}[args.stage]
        r = fn()
        print(json.dumps({k: v for k, v in r.items() if k != "pairs"}, indent=1)); return

    view = stage0()
    print(json.dumps(view["counts"], indent=1))
    prev = stage1(view)
    for name, fn in (("1", None), ("2", stage2), ("3", None), ("4", stage4), ("5", stage5)):
        pass
    s1 = prev
    s2 = stage2(s1)
    s3 = stage3(s2, view)
    s4 = stage4(s3)
    s5 = stage5(s4)
    funnel = []
    for s in (s1, s2, s3, s4, s5):
        funnel.append({"stage": s["stage"], "name": s["name"],
                       "in": s.get("universe_in", s.get("pairs_in")),
                       "kept": s["kept"], "removed": s.get("removed", {}),
                       "cost": s.get("cost")})
    with open(os.path.join(OUT, "funnel.json"), "w") as f:
        json.dump(funnel, f, indent=1)
    print(json.dumps(funnel, indent=1))
    for track in ("pk_enzyme", "pk_transporter", "pd_candidate"):
        rows = [p for p in s5["pairs"] if p.get("track") == track]
        flagged = sum(1 for p in rows if p["established_practice"]["likely"])
        print(f"\nTOP 8 — {track} ({len(rows)} survivors, {flagged} flagged as "
              f"possibly already routine)")
        for p in rows[:8]:
            m = p["mechanism"]
            via = m.get("enzyme") or m.get("transporter") or "PD"
            print(f"  {p['pair']:<38} score {p['composite']:>3} tier {m['tier']:<2} "
                  f"{via:<8} clin {p['clinical']['score']:>2} "
                  f"blocker={'Y' if p['ip']['component_in_live_patented_us_combination'] else 'n'}"
                  f"{'  [may be routine]' if p['established_practice']['likely'] else ''}"
                  f" {p.get('coherence_tier',{}).get('tier','?')[:4]}"
                  f"{'  [' + p['duplication']['verdict'] + ']' if p['duplication']['verdict'] != 'ok' else ''}")
    for p in []:
        m = p["mechanism"]
        via = m.get("enzyme") or m.get("transporter") or "PD"
        print(f"  {p['pair']:<38} {p['track']:<15} score {p['composite']:>3} "
              f"tier {m['tier']:<2} {via:<8} clin {p['clinical']['score']:>2} "
              f"shared {p['coherence']['n_shared_terms']:>3} "
              f"blocker={'Y' if p['ip']['component_in_live_patented_us_combination'] else 'n'}")

if __name__ == "__main__":
    main()
