#!/usr/bin/env python3
"""Re-rank the top 50 by model composite, then strike pairs where both drugs are US-approved.

Primary order: combined model score (DRACO, TxGNN, Madrigal composite), highest first,
read from private/top50_flag_ranking.csv.

Strike rule: a triplet is removed when BOTH drugs carry a US FDA label whose
"Indications and Usage" text names the target disease. Foreign approvals (EMA, PMDA)
do not count. One-sided rows (exactly one drug US-approved for the target) and
cross-indication rows (neither drug approved for the target) survive.

DATA SOURCE: live calls to the public openFDA drug label API
(https://api.fda.gov/drug/label.json). This is NOT mocked data. Responses are cached
to private/openfda_label_cache.json so reruns are offline.

This replaces the earlier PrimeKG approval proxy, which is region-agnostic and out of
date (it treats vildagliptin as approved and misses empagliflozin and belzutifan).

Only single-ingredient labels count as evidence for a drug (judged on the label's
generic name, which also keeps kit labels such as temsirolimus with its diluent), so a combination label
(for example tobramycin/dexamethasone) cannot credit one drug with the other's
indication. A sentence counts only if it carries indication wording ("indicated", OTC "uses", or
"aid in") and does not describe the disease as the cause of the labelled condition ("neurogenic hypotension caused by
... Parkinson's disease" is not a Parkinson disease indication).

One hand-curated entry (CURATED_US_APPROVALS) covers a label openFDA does not hold.

Label-text matching is a heuristic and has one explicit judgement call: a label whose
only mention of the target is as the cause of edema (loop and thiazide diuretics:
"edema associated with congestive heart failure ... renal disease") is treated as NOT
approved for the disease itself, and reported as `edema_only`. Set COUNT_EDEMA_ONLY to
change that.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RANKING = ROOT / "private" / "top50_flag_ranking.csv"
CACHE = ROOT / "private" / "openfda_label_cache.json"
OUT = ROOT / "private" / "top50_us_strike_ranking.csv"

OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"
PAGE_LIMIT = 100
MAX_ATTEMPTS = 4
COUNT_EDEMA_ONLY = bool(0)

APPROVED = "approved"
EDEMA_ONLY = "edema_only"
NOT_APPROVED = "not_approved"
NO_US_LABEL = "no_us_label"

STRUCK = "STRUCK"
SURVIVES = "survives"

# Search names openFDA uses where they differ from the names in the pair strings.
DRUG_ALIASES: Dict[str, List[str]] = {"torasemide": ["torsemide"]}

# HAND-CURATED, not from any API: US approvals whose label is missing from openFDA.
# Welireg (belzutifan): FDA approved for VHL-associated renal cell carcinoma (Aug 2021)
# and advanced renal cell carcinoma after PD-1 and VEGF TKI therapy (Dec 2023).
CURATED_US_APPROVALS: Dict[tuple, str] = {("belzutifan", "renal cell carcinoma"): "Welireg FDA label (hand-curated)"}

# Words that identify the target disease in a US label's indications text.
TARGET_TERMS: Dict[str, List[str]] = {
    "parkinson disease": ["parkinson"],
    "diabetes mellitus": ["diabet"],
    "alzheimer's disease": ["alzheimer"],
    "kidney failure, chronic": ["chronic kidney disease", "chronic renal", "renal failure", "renal insufficiency", "nephropathy"],
    "chronic kidney insufficiency": ["chronic kidney disease", "chronic renal", "renal failure", "renal insufficiency", "nephropathy"],
    "renal cell carcinoma": ["renal cell carcinoma"],
    "glaucoma, open-angle": ["glaucoma"],
    "glaucoma": ["glaucoma"],
    "alcohol use disorder": ["alcohol"],
    "keratitis": ["keratitis"],
    "heart failure": ["heart failure"],
    "osteoarthritis, knee": ["osteoarthritis"],
    "acne vulgaris": ["acne"],
    "retinal diseases": ["retina", "macular"],
    "urticaria": ["urticaria"],
}

# Extended condition -> indication terms for broader MeSH sets (e.g. cloud top-50)
EXTRA_TARGET_TERMS: Dict[str, List[str]] = {
    "adenocarcinoma": ["adenocarcinoma"],
    "anemia": ["anemia"],
    "astrocytoma": ["astrocytoma", "glioma"],
    "autoimmune diseases": ["autoimmune", "rheumatoid arthritis", "lupus", "multiple sclerosis", "crohn", "psoriasis"],
    "blood coagulation disorders": ["coagulation", "thrombo", "hemophilia", "bleeding", "anticoagul"],
    "bone diseases": ["osteoporosis", "paget", "bone", "osteomalacia", "rickets"],
    "brain diseases": ["encephalopathy", "epilepsy", "seizure", "parkinson", "alzheimer", "brain", "migraine"],
    "cataract": ["cataract"],
    "chemically-induced disorders": [],
    "chronic lymphocytic leukemia": ["chronic lymphocytic leukemia", "cll"],
    "connective tissue diseases": ["connective tissue", "lupus", "scleroderma", "rheumatoid"],
    "cross infection": ["nosocomial", "hospital-acquired", "cross infection", "bacterial infection"],
    "demyelinating diseases": ["demyelinating", "multiple sclerosis"],
    "diseases, liver": ["liver", "hepatic", "cirrhosis", "hepatitis"],
    "esophageal squamous cell carcinoma": ["esophageal", "squamous cell carcinoma"],
    "facial nerve diseases": ["facial nerve", "bell's palsy", "trigeminal"],
    "fallopian tube neoplasms": ["fallopian tube"],
    "gestational trophoblastic neoplasms": ["trophoblastic", "choriocarcinoma", "hydatidiform"],
    "glioblastoma": ["glioblastoma"],
    "hepatitis, toxic": ["toxic hepatitis", "hepatitis"],
    "infertility": ["infertility", "ovulation", "fertility"],
    "ischemia": ["ischemi", "angina", "myocardial infarction", "stroke"],
    "kidney diseases": ["kidney", "renal", "nephro"],
    "lacrimal apparatus diseases": ["lacrimal", "dry eye", "keratoconjunctivitis sicca"],
    "leukemia, myeloid, accelerated phase": ["myeloid leukemia", "chronic myeloid leukemia", "acute myeloid leukemia"],
    "lung neoplasms": ["lung cancer", "non-small cell lung", "small cell lung", "lung carcinoma", "nsclc", "sclc"],
    "malignant neoplasms": ["carcinoma", "cancer", "neoplasm", "tumor", "malignanc", "sarcoma", "leukemia", "lymphoma", "melanoma"],
    "melanoma": ["melanoma"],
    "metabolic diseases": ["metabolic", "diabetes", "dyslipidemia", "hypercholesterolemia", "gout", "hyperuricemia"],
    "metabolic syndrome x": ["metabolic syndrome", "insulin resistance"],
    "nephritis": ["nephritis", "glomerulonephritis"],
    "neuroectodermal tumors": ["neuroectodermal", "neuroendocrine", "carcinoid", "medulloblastoma", "pnet"],
    "prostatic neoplasms": ["prostate", "prostatic"],
    "radius fractures": ["fracture", "radius fracture", "osteoporotic fracture"],
    "respiratory insufficiency": ["respiratory insufficiency", "respiratory failure", "hypoxemia", "copd", "asthma"],
    "respiratory tract infections": ["respiratory tract infection", "pneumonia", "bronchitis", "sinusitis", "pharyngitis", "mycobacterium avium"],
    "rhinitis": ["rhinitis", "allergic rhinitis"],
    "sarcoma, ewings": ["ewing", "sarcoma"],
    "severe acute respiratory syndrome": ["severe acute respiratory", "sars", "coronavirus", "covid-19"],
    "skin diseases, infectious": ["skin infection", "skin structure", "cellulitis", "impetigo", "tinea", "candidiasis"],
    "squamous cell neoplasms": ["squamous cell"],
    "syndrome": [],
    "urinary bladder diseases": ["bladder", "cystitis", "overactive bladder", "urothelial"],
    "vascular diseases": ["vascular", "hypertension", "atherosclerosis", "peripheral arterial", "thrombosis"],
}

_GENERIC_STOPWORDS = {"disease", "diseases", "syndrome", "disorder", "disorders", "chemically", "induced", "toxic"}


def terms_for_condition(condition: str) -> List[str]:
    key = (condition or "").strip().lower()
    if key in TARGET_TERMS:
        return TARGET_TERMS[key]
    if key in EXTRA_TARGET_TERMS:
        return EXTRA_TARGET_TERMS[key]
    tokens = [t for t in re.split(r"[^a-z0-9]+", key) if len(t) > 3 and t not in _GENERIC_STOPWORDS]
    return tokens


def query_openfda(field: str, term: str) -> List[dict]:
    """One openFDA label query with retries; an HTTP 404 means no label matched."""
    for attempt in range(MAX_ATTEMPTS):
        try:
            response = requests.get(
                OPENFDA_LABEL_URL,
                params={"search": f'{field}:"{term}"', "limit": PAGE_LIMIT},
                timeout=30,
            )
        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue
        if response.status_code == 404:
            return []
        if response.status_code == 200:
            return response.json().get("results", [])
        time.sleep(2 ** attempt)
    raise RuntimeError(f"openFDA query failed after {MAX_ATTEMPTS} attempts: {field}={term}")


def is_single_ingredient(record: dict, terms: List[str]) -> bool:
    names = record["generic_names"] or record["substances"]
    return bool(names) and all(any(t in n for t in terms) for n in names)


def fetch_labels(name: str) -> List[dict]:
    """Raw label records (names and indications text) from openFDA for this drug."""
    terms = [name.lower()] + DRUG_ALIASES.get(name.lower(), [])
    records: List[dict] = []
    for term in terms:
        for field in ("openfda.generic_name", "openfda.substance_name"):
            for label in query_openfda(field, term):
                openfda = label.get("openfda", {})
                records.append({
                    "generic_names": [n.lower() for n in openfda.get("generic_name", [])],
                    "substances": [n.lower() for n in openfda.get("substance_name", [])],
                    "text": " ".join(label.get("indications_and_usage", [])),
                })
            time.sleep(0.3)
    return records


def load_cache() -> Dict[str, List[dict]]:
    return json.loads(CACHE.read_text()) if CACHE.exists() else {}


def labels_for(name: str, cache: Dict[str, List[dict]]) -> List[dict]:
    key = name.lower()
    if key not in cache:
        cache[key] = fetch_labels(name)
        CACHE.write_text(json.dumps(cache))
    return cache[key]


def sentences(text: str) -> List[str]:
    return [s for s in re.split(r"(?<=[.;])\s+", text.lower()) if s]


def names_target_as_indication(sentence: str, terms: List[str]) -> bool:
    has_indication_wording = bool(re.search(r"\bindicated\b|\buses\b|\baid in\b", sentence))
    return has_indication_wording and "caused by" not in sentence and any(t in sentence for t in terms)


def drug_status(name: str, condition: str, cache: Dict[str, List[dict]]) -> str:
    if (name.lower(), condition.lower()) in CURATED_US_APPROVALS:
        return APPROVED
    records = [r for r in labels_for(name, cache) if is_single_ingredient(r, [name.lower()] + DRUG_ALIASES.get(name.lower(), []))]
    labels = [r["text"] for r in records]
    if not labels:
        return NO_US_LABEL
    terms = terms_for_condition(condition)
    if not terms:
        return NOT_APPROVED
    matched = [s for text in labels for s in sentences(text) if names_target_as_indication(s, terms)]
    if not matched:
        return NOT_APPROVED
    if all("edema" in s for s in matched):
        return APPROVED if COUNT_EDEMA_ONLY else EDEMA_ONLY
    return APPROVED


class FDALabelIndex:
    """Unified wrapper over openFDA single-ingredient label cache and FDA Orange Book."""

    def __init__(
        self,
        cache: Optional[Dict[str, List[dict]]] = None,
        ob_dir: Optional[Path] = None,
    ) -> None:
        self.cache = cache if cache is not None else load_cache()
        self._ob_index = None
        ob_path = Path(ob_dir) if ob_dir is not None else (ROOT / "private" / "orange_book")
        if (ob_path / "products.txt").exists():
            import sys
            if str(ROOT) not in sys.path:
                sys.path.insert(0, str(ROOT))
            from gates_enrichment import OrangeBookIndex
            self._ob_index = OrangeBookIndex(ob_path)

    def check_drug(self, drug_name: str, condition: str = "") -> Dict[str, object]:
        """Resolve openFDA label indication status and Orange Book metadata for one drug."""
        label_status = drug_status(drug_name, condition, self.cache) if condition else (
            NOT_APPROVED if labels_for(drug_name, self.cache) else NO_US_LABEL
        )
        ob_info = (
            self._ob_index.assess_drug(drug_name)
            if self._ob_index is not None
            else {
                "in_ob": False,
                "generic": "unknown",
                "patent_free": "unknown",
                "standard_form": "unknown",
                "detail": "orange_book_missing",
            }
        )
        return {
            "drug": drug_name,
            "condition": condition,
            "us_label_status": label_status,
            "us_approved_for_target": label_status == APPROVED,
            "has_us_label": label_status != NO_US_LABEL,
            "in_ob": ob_info["in_ob"],
            "generic": ob_info["generic"],
            "patent_free": ob_info["patent_free"],
            "standard_form": ob_info["standard_form"],
            "clear_anda_dfs": ob_info.get("clear_anda_dfs", []),
            "ob_detail": ob_info.get("detail", f"andas={ob_info.get('active_andas', 0)}, ndas={ob_info.get('active_ndas', 0)}"),
        }

    def check_pair(self, drug_a: str, drug_b: str, condition: str = "") -> Dict[str, object]:
        """Check both drugs in a pair against openFDA labels and Orange Book."""
        a = self.check_drug(drug_a, condition)
        b = self.check_drug(drug_b, condition)
        active_fdc = (
            self._ob_index.find_active_fdc(drug_a, drug_b)
            if self._ob_index is not None
            else None
        )
        return {
            "drug_a": a,
            "drug_b": b,
            "active_fdc_in_ob": active_fdc,
            "n_us_approved_for_target": int(bool(a["us_approved_for_target"])) + int(bool(b["us_approved_for_target"])),
        }


def check_drug(
    drug_name: str,
    condition: str = "",
    cache: Optional[Dict[str, List[dict]]] = None,
) -> Dict[str, object]:
    """Module-level convenience wrapper around FDALabelIndex.check_drug."""
    return FDALabelIndex(cache=cache).check_drug(drug_name, condition)


def judge(pair: str, condition: str, cache: Dict[str, List[dict]]) -> Dict[str, str]:
    drug_a, drug_b = [d.strip() for d in pair.split("+")]
    status_a = drug_status(drug_a, condition, cache)
    status_b = drug_status(drug_b, condition, cache)
    approved = [d for d, s in ((drug_a, status_a), (drug_b, status_b)) if s == APPROVED]
    if len(approved) == 2:
        approval_class, outcome = "both_us_approved", STRUCK
        reason = f"both US-approved for {condition}"
    elif len(approved) == 1:
        approval_class, outcome = "one_sided_us", SURVIVES
        reason = f"only {approved[0]} US-approved for {condition}"
    else:
        approval_class, outcome = "cross_or_none_us", SURVIVES
        reason = f"neither US-approved for {condition}"
    notes = [f"{d}: {s}" for d, s in ((drug_a, status_a), (drug_b, status_b)) if s not in (APPROVED, NOT_APPROVED)]
    if notes:
        reason += " (" + "; ".join(notes) + ")"
    return {
        "drug_a_us_status": status_a,
        "drug_b_us_status": status_b,
        "us_approval_class": approval_class,
        "strike_outcome": outcome,
        "strike_reason": reason,
    }


def main() -> None:
    ranked = pd.read_csv(RANKING, dtype=str, keep_default_na=bool(0))
    ranked["composite"] = ranked["composite"].astype(float)
    ranked = ranked.sort_values(["composite", "flag_score"], ascending=[bool(0), bool(0)], kind="stable").reset_index(drop=bool(1))
    ranked["model_rank"] = ranked.index + 1

    cache = load_cache()
    verdicts = pd.DataFrame([judge(r.pair, r.condition, cache) for r in ranked.itertuples()])
    result = pd.concat([ranked, verdicts], axis=1)

    survivors = result["strike_outcome"] == SURVIVES
    result["surviving_rank"] = pd.NA
    result.loc[survivors, "surviving_rank"] = range(1, int(survivors.sum()) + 1)
    result.to_csv(OUT, index=bool(0))
    print(f"wrote {OUT}: {int(survivors.sum())} survive, {int((~survivors).sum())} struck")


if __name__ == "__main__":
    main()
