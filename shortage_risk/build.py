#!/usr/bin/env python3
"""Generic drug shortage-risk screen: supply-fragility score, current list and back-test.

Scores each single-ingredient drug unit (ingredient base x route family) on supply signals only.
No pricing, revenue, patient-population or substitutability input is used anywhere.
Run:  python3 -I build.py   (reads ./data, writes ./output)
"""
import csv, json, re, sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve().parent
D, O = HERE / "data", HERE / "output"
O.mkdir(exist_ok=True)
TODAY = date(2026, 12, 23)

# ---------------- weights: fixed before the back-test was run ----------------
W = {
    "makers": {1: 4.0, 2: 3.0, 3: 2.0, 4: 1.0, 5: 1.0},   # 6+ -> 0
    "api_holders": {0: 1.5, 1: 2.0, 2: 1.5, 3: 1.0, 4: 1.0},  # 5+ -> 0
    "sterile_injectable": 2.0,
    "api_concentrated_india_china": 0.5,   # >=80% of API holders India/China-named
    "warning_letter_1": 1.0, "warning_letter_2plus": 1.5,  # CGMP letter, 5 yrs before T
    "attrition": 0.5,                      # current score only (see README)
}
FLAG = 5.0
OLD_BY = date(2011, 12, 31)

# ---------------- name normalisation (same 43 suffixes as care-pipeline/screens) -------
SALTS = [" HYDROCHLORIDE", " HYDROBROMIDE", " SODIUM", " POTASSIUM", " CALCIUM", " MALEATE", " TARTRATE",
 " SUCCINATE", " FUMARATE", " MESYLATE", " BESYLATE", " TOSYLATE", " CITRATE", " ACETATE", " SULFATE",
 " PHOSPHATE", " NITRATE", " BITARTRATE", " DIHYDRATE", " MONOHYDRATE", " TROMETHAMINE", " MALATE",
 " OXALATE", " PAMOATE", " STEARATE", " GLUCONATE", " LACTATE", " CARBONATE", " CHLORIDE", " BROMIDE",
 " DISOPROXIL", " ALAFENAMIDE", " KAMEDOXOMIL", " MEDOXOMIL", " AXETIL", " PROPIONATE", " FUROATE",
 " VALERATE", " DIPROPIONATE", " ETHYLSUCCINATE", " ESTOLATE", " HEMIHYDRATE", " ANHYDROUS"]
# salts that are the drug itself, never stripped
KEEP_WHOLE = {"SODIUM CHLORIDE", "POTASSIUM CHLORIDE", "SODIUM BICARBONATE", "CALCIUM CHLORIDE",
              "CALCIUM GLUCONATE", "MAGNESIUM SULFATE", "SODIUM ACETATE", "POTASSIUM PHOSPHATE",
              "SODIUM PHOSPHATE", "POTASSIUM ACETATE", "ZINC SULFATE", "CALCIUM ACETATE",
              "LITHIUM CARBONATE", "POTASSIUM CITRATE", "SODIUM CITRATE"}

def norm(x):
    x = re.sub(r"\s+", " ", (x or "").strip().upper())
    if x in KEEP_WHOLE:
        return x
    changed = True
    while changed:
        changed = False
        for s in SALTS:
            if x.endswith(s) and len(x) > len(s) + 3:
                x = x[:-len(s)]; changed = True
    return x.strip()

INJ_ROUTES = {"INJECTION", "INTRAVENOUS", "INTRAMUSCULAR", "SUBCUTANEOUS", "INTRATHECAL", "INTRAVITREAL",
              "EPIDURAL", "INTRADERMAL", "INTRA-ARTICULAR", "INTRAVASCULAR", "INTRA-ARTERIAL",
              "INTRACAVERNOSAL", "INTRALESIONAL", "INTRAOCULAR", "PERINEURAL", "INTRAPLEURAL",
              "INTRAPERITONEAL", "INTRACAMERAL", "INFILTRATION", "INTRACARDIAC", "INTRAVESICAL"}

def route_family(df_route):
    parts = [p.strip().upper() for p in (df_route or "").split(";")]
    df, rt = parts[0], parts[-1]
    rts = {r.strip() for r in re.split(r",\s*", rt)}
    if rts & INJ_ROUTES or "INJECTABLE" in df:
        return "INJECTABLE"
    return rt.split(",")[0].strip() or "UNKNOWN"

def pdate(s):
    s = (s or "").strip()
    if s.upper().startswith("APPROVED PRIOR"):
        return date(1981, 12, 31)
    try:
        return datetime.strptime(s, "%b %d, %Y").date()
    except ValueError:
        return None

LEGAL = r"\b(INC|LLC|LTD|LIMITED|CO|CORP|CORPORATION|COMPANY|PVT|PRIVATE|PLC|SA|SPA|S P A|GMBH|AG|BV|NV|SRL|SL|AB|AS|KG|LP|USA|US|AMERICA|AMERICAS|NORTH|HOLDINGS|GROUP|THE|OF|AND)\b"
def firm_key(n):
    n = re.sub(r"[^A-Z0-9 ]", " ", (n or "").upper())
    n = re.sub(LEGAL, " ", n)
    toks = [t for t in n.split() if len(t) > 1]
    return " ".join(toks[:2])

INDIA = ["INDIA", "PVT", "PRIVATE LIMITED", "AUROBINDO", "DR REDDY", "CIPLA", "LUPIN", "ZYDUS", "CADILA",
         "GLENMARK", "DIVI", "MSN ", "HETERO", "ALEMBIC", "IPCA", "GRANULES", "TORRENT", "NATCO", "LAURUS",
         "SUN PHARMA", "MACLEODS", "MYLAN LABORATORIES", "JUBILANT", "WOCKHARDT", "SHILPA", "GLAND",
         "NEULAND", "SOLARA", "AARTI", "SMS PHARMA", "UNICHEM", "AJANTA", "BIOCON", "EMCURE", "INTAS",
         "AMNEAL PHARMACEUTICALS PVT", "PIRAMAL", "HIKAL", "MANKIND", "SUVEN", "VIRCHOW", "APTUIT LAURUS",
         "SYNGENE", "SAKAR", "STRIDES", "MICRO LABS", "INDOCO", "CADILA", "BAL PHARMA", "ORCHID", "SHASUN",
         "HONOUR LAB", "ZENARA", "SYMED", "SARACA", "VASUDHA", "OPTIMUS", "MYLAN LABS"]
CHINA = ["CHINA", "ZHEJIANG", "JIANGSU", "SHANGHAI", "BEIJING", "SHANDONG", "HUBEI", "HEBEI", "HENAN",
         "SICHUAN", "GUANGDONG", "SHENZHEN", "TIANJIN", "CHONGQING", "HUNAN", "ANHUI", "FUJIAN", "JIANGXI",
         "LIAONING", "SHANXI", "SHAANXI", "YUNNAN", "GUANGXI", "JILIN", "HAINAN", "HANGZHOU", "WUHAN",
         "NANJING", "SUZHOU", "QILU", "HUAHAI", "HISUN", "XIANJU", "NHU", "CSPC", "SINOPHARM", "TAIZHOU",
         "CHANGZHOU", "WUXI", "NANTONG", "XINCHANG", "JIUZHOU", "YANGTZE", "HAIZHENG", "LIVZON", "QINGDAO",
         "DALIAN", "SHIJIAZHUANG", "HARBIN", "XI AN", "ZHUHAI", "JINAN", "CHENGDU", "KUNMING"]
def country(holder):
    h = " " + re.sub(r"[^A-Z ]", " ", (holder or "").upper()) + " "
    if any(k in h for k in CHINA): return "CN"
    if any((" " + k) in h for k in INDIA): return "IN"
    return "OTHER"

# ---------------- load Orange Book ----------------
def til(n):
    with open(D / n, encoding="utf-8", errors="replace") as f:
        return list(csv.DictReader(f, delimiter="~"))
prods = til("ob_products.txt")
live_ip = set()
for p in til("ob_patent.txt"):
    d = pdate(p["Patent_Expire_Date_Text"])
    if d and d > TODAY and (p.get("Delist_Flag") or "").strip() != "Y":
        live_ip.add((p["Appl_Type"], p["Appl_No"]))
for e in til("ob_exclusivity.txt"):
    d = pdate(e["Exclusivity_Date"])
    if d and d > TODAY:
        live_ip.add((e["Appl_Type"], e["Appl_No"]))

units = defaultdict(list)   # (base, route_family) -> product rows (single-ingredient only)
for r in prods:
    cs = [c.strip() for c in r["Ingredient"].split(";") if c.strip()]
    if len(cs) != 1:
        continue
    r["_appr"] = pdate(r["Approval_Date"])
    r["_mkt"] = (r["Type"] or "").strip().upper() in ("RX", "OTC")
    units[(norm(cs[0]), route_family(r["DF;Route"]))].append(r)

# ---------------- load DMF list (Type II = drug substance) ----------------
dmf = pd.read_excel(D / "dmf_list_3Q2026.xlsx", header=1)
dmf.columns = [c.strip().upper() for c in dmf.columns]
dmf = dmf[dmf["TYPE"].astype(str).str.strip() == "II"].copy()
dmf["SUBMIT"] = pd.to_datetime(dmf["SUBMIT DATE"], errors="coerce").dt.date
dmf["SUBJ"] = (dmf["SUBJECT"].astype(str).str.upper()
               .str.replace(r"[^A-Z0-9 ]", " ", regex=True).str.replace(r"\s+", " ", regex=True).str.strip())
dmf = dmf[~dmf["SUBJ"].str.contains(r"\b(?:INTERMEDIATE|FACILITY|FACILITIES|PROCESS VALIDATION|STARTING MATERIAL)\b")]
dmf["STATUS"] = dmf["STATUS"].astype(str).str.strip()
dmf_by_first = defaultdict(list)
for row in dmf.itertuples():
    w = row.SUBJ.split(" ")[0] if row.SUBJ else ""
    dmf_by_first[w].append(row)

def api_dmfs(base):
    first = base.split(" ")[0]
    pat = re.compile(r"\b" + re.escape(base) + r"\b")
    hits = []
    for row in dmf_by_first.get(first, []):
        # API subject must start with the base name, so 'X intermediate for Y' does not count
        if pat.match(row.SUBJ) and "STERILE" not in base:
            hits.append(row)
    return hits

# ---------------- warning letters (partial: see README) ----------------
wl = pd.read_csv(D / "fda_warning_letters_2021_2026.csv")
wl = wl[wl["Subject"].fillna("").str.contains(r"CGMP/(?:Finished Pharmaceutical|Active Pharmaceutical|Drug Products)", case=False)]
wl["date"] = pd.to_datetime(wl["Letter Issue Date"], errors="coerce").dt.date
wl_keys = defaultdict(list)
for name, dt in zip(wl["Company Name"], wl["date"]):
    k = firm_key(name)
    if k: wl_keys[k].append(dt)
WL_MIN, WL_MAX = min(wl["date"]), max(wl["date"])

# ---------------- scoring ----------------
def pts(table, n, cap):
    return table.get(n, 0.0) if n < cap else 0.0

def score_unit(key, rows, T, current, bound="hi"):
    base, rf = key
    asof = [r for r in rows if r["_appr"] and r["_appr"] <= T]
    if not asof:
        return None
    if current:
        makers = {r["Applicant_Full_Name"] for r in asof if r["_mkt"]}
        makers_lo = makers_hi = makers
    else:
        makers_lo = {r["Applicant_Full_Name"] for r in asof if r["_mkt"]}
        makers_hi = {r["Applicant_Full_Name"] for r in asof}  # includes makers that have since left
        # pre-specified: score on the generous count, so undercounting cannot manufacture a hit.
        # "lo" is a sensitivity run added after the first back-test (see README).
        makers = makers_hi if bound == "hi" else makers_lo
    if not makers:
        return None
    ever = {r["Applicant_Full_Name"] for r in rows}
    gone = ever - {r["Applicant_Full_Name"] for r in rows if r["_mkt"]}
    d = api_dmfs(base)
    if current:
        holders = {x.HOLDER for x in d if x.STATUS == "A"}
    else:
        holders = {x.HOLDER for x in d if x.SUBMIT and x.SUBMIT <= T}
    cty = [country(h) for h in holders]
    conc = holders and sum(c in ("IN", "CN") for c in cty) / len(cty) >= 0.8
    firms = {firm_key(m) for m in makers} | {firm_key(h) for h in holders}
    wl_avail = T >= date(WL_MIN.year + 1, 1, 1)
    wl_firms = set()
    if wl_avail:
        for f in firms:
            for dt in wl_keys.get(f, []):
                if dt and T.replace(year=T.year - 5) <= dt <= T:
                    wl_firms.add(f)
    inj = rf == "INJECTABLE"
    comp = {
        "makers": pts(W["makers"], len(makers), 6),
        "api_holders": pts(W["api_holders"], len(holders), 5),
        "sterile_injectable": W["sterile_injectable"] if inj else 0.0,
        "api_concentrated": W["api_concentrated_india_china"] if conc else 0.0,
        "warning_letters": (W["warning_letter_2plus"] if len(wl_firms) >= 2 else W["warning_letter_1"] if wl_firms else 0.0),
        "attrition": (W["attrition"] if current and len(gone) >= 3 and len(gone) / len(ever) >= 0.5 else 0.0),
    }
    s = round(sum(comp.values()), 2)
    return {
        "ingredient": base, "route": rf, "as_of": T.isoformat(), "score": s, "flag": s >= FLAG,
        "makers": len(makers), "makers_lower_bound": len(makers_lo), "maker_names": sorted(makers),
        "api_dmf_holders": len(holders), "api_holder_india": cty.count("IN"), "api_holder_china": cty.count("CN"),
        "warning_letter_firms": sorted(wl_firms), "warning_letters_checked": wl_avail,
        "applicants_ever": len(ever), "applicants_left": len(gone), "components": comp,
        "oldest_approval": min(r["_appr"] for r in asof).isoformat(),
    }

def off_ip_now(rows):
    return not any((r["Appl_Type"], r["Appl_No"]) in live_ip for r in rows if r["_mkt"])

# ---- current list: off-patent, off-exclusivity, still marketed ----
cur = []
for k, rows in units.items():
    if not off_ip_now(rows):
        continue
    if min((r["_appr"] for r in rows if r["_appr"]), default=TODAY) > OLD_BY:
        continue  # not an old generic molecule: first approved within the last 15 years
    s = score_unit(k, rows, TODAY, True)
    if s: cur.append(s)
cur.sort(key=lambda x: (-x["score"], x["makers"], x["ingredient"]))
for i, r in enumerate(cur, 1): r["rank"] = i

# ---- back-test ----
POS = [  # documented US shortages; (ingredient base, route, year shortage began)
    ("VINCRISTINE", "INJECTABLE", 2019), ("CISPLATIN", "INJECTABLE", 2023), ("CARBOPLATIN", "INJECTABLE", 2023),
    ("METHOTREXATE", "INJECTABLE", 2011), ("CYTARABINE", "INJECTABLE", 2011), ("LEUCOVORIN", "INJECTABLE", 2011),
    ("SODIUM BICARBONATE", "INJECTABLE", 2017), ("LIDOCAINE", "INJECTABLE", 2017), ("BUPIVACAINE", "INJECTABLE", 2017),
    ("MORPHINE", "INJECTABLE", 2018), ("DEXTROSE", "INJECTABLE", 2017), ("SODIUM CHLORIDE", "INJECTABLE", 2017),
    ("PENICILLIN G BENZATHINE", "INJECTABLE", 2016), ("ATROPINE", "INJECTABLE", 2017),
    ("AMOXICILLIN", "ORAL", 2022), ("ALBUTEROL", "INHALATION", 2023), ("FLUOROURACIL", "INJECTABLE", 2011),
    ("POTASSIUM CHLORIDE", "INJECTABLE", 2017), ("EPINEPHRINE", "INJECTABLE", 2018),
    ("AMPHETAMINE ASPARTATE", "ORAL", 2022),
]
NEG = [(b, "ORAL", 2015) for b in ["ATORVASTATIN", "AMLODIPINE", "LISINOPRIL", "METFORMIN", "SERTRALINE",
       "GABAPENTIN", "OMEPRAZOLE", "SIMVASTATIN", "LOSARTAN", "PRAVASTATIN", "ESCITALOPRAM", "MONTELUKAST",
       "TRAZODONE", "MELOXICAM", "CITALOPRAM"]]

def lookup(base, rf, year, bound="hi"):
    rows = units.get((base, rf))
    if not rows:
        return {"ingredient": base, "route": rf, "as_of": f"{year}-01-01", "score": None, "flag": None, "note": "unit not found in Orange Book"}
    return score_unit((base, rf), rows, date(year, 1, 1), False, bound) or {"ingredient": base, "route": rf, "score": None, "note": "no approved product by that date"}

dara = lookup("PYRIMETHAMINE", "ORAL", 2015)
dara_jul = score_unit(("PYRIMETHAMINE", "ORAL"), units[("PYRIMETHAMINE", "ORAL")], date(2015, 7, 1), False)
pos = [dict(lookup(*p), year=p[2]) for p in POS]
neg = [dict(lookup(*n), year=n[2]) for n in NEG]
pos_lo = [dict(lookup(*p, bound="lo"), year=p[2]) for p in POS]
neg_lo = [dict(lookup(*n, bound="lo"), year=n[2]) for n in NEG]
dara_lo = lookup("PYRIMETHAMINE", "ORAL", 2015, "lo")
pos_now = []
for b, rf, y in POS:
    rows = units.get((b, rf))
    if rows:
        x = score_unit((b, rf), rows, TODAY, True)
        if x: pos_now.append(x)

# 2015 universe, for Daraprim's rank and the base rate of flags
u15 = []
for k, rows in units.items():
    asof = [r for r in rows if r["_appr"] and r["_appr"] <= date(2015, 1, 1)]
    if not asof or min(r["_appr"] for r in asof) > date(1995, 1, 1):
        continue  # proxy for "off patent in 2015": oldest approval 20+ years earlier
    s = score_unit(k, rows, date(2015, 1, 1), False)
    if s: u15.append(s)
u15.sort(key=lambda x: -x["score"])
dara_rank = 1 + sum(1 for x in u15 if x["score"] > dara["score"])
dara_ties = sum(1 for x in u15 if x["score"] == dara["score"])

def rate(lst):
    sc = [x for x in lst if x.get("score") is not None]
    return {"scored": len(sc), "flagged": sum(x["flag"] for x in sc), "not_found": len(lst) - len(sc)}

top = cur[:50]
inj_top = {n: sum(r["route"] == "INJECTABLE" for r in cur[:n]) for n in (25, 50, 100)}
summary = {
    "run_date": TODAY.isoformat(), "flag_threshold": FLAG, "weights": W,
    "units_scored_now": len(cur), "units_flagged_now": sum(r["flag"] for r in cur),
    "injectables_in_top": inj_top,
    "injectable_share_of_all_scored": round(sum(r["route"] == "INJECTABLE" for r in cur) / len(cur), 3),
    "daraprim_2015": dara, "daraprim_2015_07": dara_jul,
    "daraprim_rank_2015": {"rank": dara_rank, "tied_at_score": dara_ties, "universe": len(u15),
                            "flagged_in_universe": sum(x["flag"] for x in u15)},
    "positive_controls": rate(pos), "negative_controls": rate(neg),
    "sensitivity_lower_bound_makers": {"daraprim_2015": dara_lo["score"], "positive": rate(pos_lo), "negative": rate(neg_lo)},
    "positive_controls_scored_today": rate(pos_now),
    "warning_letter_coverage": [WL_MIN.isoformat(), WL_MAX.isoformat(), int(len(wl))],
}
json.dump({"summary": summary, "positive": pos, "negative": neg, "positive_lower_bound": pos_lo,
           "negative_lower_bound": neg_lo, "positive_today": pos_now, "current_top": top},
          open(O / "backtest_and_top.json", "w"), indent=1, default=str)
with open(O / "shortage_risk_current.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["rank", "ingredient", "route", "score", "flag", "makers", "api_dmf_holders", "api_india", "api_china",
                "warning_letter_firms", "applicants_ever", "applicants_left", "maker_names"])
    for r in cur:
        w.writerow([r["rank"], r["ingredient"], r["route"], r["score"], r["flag"], r["makers"], r["api_dmf_holders"],
                    r["api_holder_india"], r["api_holder_china"], "; ".join(r["warning_letter_firms"]),
                    r["applicants_ever"], r["applicants_left"], "; ".join(r["maker_names"])])
print(json.dumps(summary, indent=1, default=str))
