"""ReGen priority disease library and mapping helpers.

Official priority list is sourced from regendrugschallenge.org/challenge-priorities/.
Mappings to model-specific IDs/names are provisional string matches until curated.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import json
import re
from pathlib import Path

# Snapshot of official high-priority categories (verify before submission).
OFFICIAL_PRIORITY_CATEGORIES = (
    "Alzheimer’s disease and related dementias",
    "Cancer and cancer related conditions",
    "Chronic kidney disease",
    "Common cardiovascular diseases",
    "Common mental health conditions",
    "Common neurologic conditions",
    "Diabetes",
    "Osteoarthritis",
    "Substance use disorders, including alcohol",
    "Any condition costing the US healthcare system over $1B annually",
)

# Keyword → priority category for provisional disease tagging of model outputs.
# These are screening heuristics, not eligibility determinations.
PRIORITY_KEYWORDS = {
    "alzheimer": "Alzheimer’s disease and related dementias",
    "dementia": "Alzheimer’s disease and related dementias",
    "renal cell": "Cancer and cancer related conditions",
    "carcinoma": "Cancer and cancer related conditions",
    "cancer": "Cancer and cancer related conditions",
    "leukemia": "Cancer and cancer related conditions",
    "lymphoma": "Cancer and cancer related conditions",
    "myeloma": "Cancer and cancer related conditions",
    "neoplasm": "Cancer and cancer related conditions",
    "tumor": "Cancer and cancer related conditions",
    "glioblastoma": "Cancer and cancer related conditions",
    "melanoma": "Cancer and cancer related conditions",
    "kidney failure": "Chronic kidney disease",
    "chronic kidney": "Chronic kidney disease",
    "renal failure": "Chronic kidney disease",
    "nephropathy": "Chronic kidney disease",
    "heart failure": "Common cardiovascular diseases",
    "myocardial": "Common cardiovascular diseases",
    "coronary": "Common cardiovascular diseases",
    "hypertension": "Common cardiovascular diseases",
    "atherosclerosis": "Common cardiovascular diseases",
    "stroke": "Common cardiovascular diseases",
    "depression": "Common mental health conditions",
    "schizophrenia": "Common mental health conditions",
    "bipolar": "Common mental health conditions",
    "anxiety": "Common mental health conditions",
    "parkinson": "Common neurologic conditions",
    "epilepsy": "Common neurologic conditions",
    "multiple sclerosis": "Common neurologic conditions",
    "migraine": "Common neurologic conditions",
    "neuropathy": "Common neurologic conditions",
    "diabetes": "Diabetes",
    "osteoarthritis": "Osteoarthritis",
    "alcohol": "Substance use disorders, including alcohol",
    "opioid": "Substance use disorders, including alcohol",
    "substance": "Substance use disorders, including alcohol",
    "nicotine": "Substance use disorders, including alcohol",
}


@dataclass
class DiseaseRecord:
    query_name: str
    priority_category: str | None
    burden_source: str
    eligibility_rationale: str
    draco_condition_ids: list[str]
    draco_condition_names: list[str]
    repurposedrugs_disease_names: list[str]
    mapping_status: str  # mapped | partial | unknown


def norm(s: str) -> str:
    s = (s or "").casefold().strip()
    s = s.replace("’", "'")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def classify_priority(disease_name: str) -> str | None:
    n = norm(disease_name)
    for kw, cat in PRIORITY_KEYWORDS.items():
        if kw in n:
            return cat
    return None


# Hand-checked MeSH allowlist for the 9 seed diseases DRACO covers
# (Major Depressive Disorder excluded: not present as named MDD in DRACO top-3).
CURATED_SEED_MESH_ALLOWLIST: dict[str, dict] = {
    "D000544": {
        "seed_name": "Alzheimer disease",
        "draco_name": "alzheimer's disease",
        "priority_category": "Alzheimer’s disease and related dementias",
        "rd_names": [
            "Alzheimer Disease",
            "Alzheimer disease",
            "Alzheimer Disease, Early Onset",
        ],
        "optimuskg_ids": ["MONDO_0004975"],
        "notes": "Direct MeSH match in DRACO top_3, pass_threshold, and clinical_trials.",
    },
    "D020370": {
        "seed_name": "osteoarthritis",
        "draco_name": "osteoarthritis, knee",
        "priority_category": "Osteoarthritis",
        "rd_names": [
            "Osteoarthritis, Knee",
            "Knee osteoarthritis",
        ],
        "optimuskg_ids": ["MONDO_0005178"],
        "notes": "Primary OA entry in DRACO top_3 (D015207 osteoarthritis of hip is only in clinical_trials).",
    },
    "D003920": {
        "seed_name": "Diabetes",
        "draco_name": "diabetes mellitus",
        "priority_category": "Diabetes",
        "rd_names": [
            "Diabetes",
        ],
        "optimuskg_ids": ["EFO_0000400", "MONDO_0005015"],
        "notes": "Parent diabetes mellitus MeSH node in DRACO top_3.",
    },
    "D003924": {
        "seed_name": "Type 2 Diabetes Mellitus",
        "draco_name": "diabetes mellitus, non-insulin-dependent",
        "priority_category": "Diabetes",
        "rd_names": [
            "Diabetes Mellitus, Non-Insulin-Dependent",
            "Non-insulin-dependent diabetes",
        ],
        "optimuskg_ids": ["MONDO_0005148", "EFO_0000400", "MONDO_0005015"],
        "notes": "Type 2 diabetes MeSH node in DRACO top_3; curated RD alias catches word-order variant.",
    },
    "D010300": {
        "seed_name": "Parkinson Disease",
        "draco_name": "parkinson disease",
        "priority_category": "Common neurologic conditions",
        "rd_names": [
            "Parkinson Disease",
            "Parkinson disease",
        ],
        "optimuskg_ids": ["MONDO_0005180"],
        "notes": "Direct MeSH match in DRACO top_3.",
    },
    "D006333": {
        "seed_name": "Heart Failure",
        "draco_name": "heart failure",
        "priority_category": "Common cardiovascular diseases",
        "rd_names": [
            "Heart Failure",
            "Heart failure",
            "Chronic Heart Failure",
            "Chronic heart failure",
            "Congestive Heart Failure",
            "Congestive heart failure",
        ],
        "optimuskg_ids": ["EFO_0003144", "MONDO_0005252", "EFO_0000373"],
        "notes": "Direct MeSH match in DRACO top_3.",
    },
    "D007676": {
        "seed_name": "Chronic Kidney Diseases",
        "draco_name": "kidney failure, chronic",
        "priority_category": "Chronic kidney disease",
        "rd_names": [
            "Kidney Failure, Chronic",
            "Chronic Kidney Disease Stage 5",
        ],
        "optimuskg_ids": ["EFO_0003884", "MONDO_0005300", "MONDO_0024327"],
        "notes": "End-stage/chronic kidney failure MeSH node in DRACO top_3 (paired with D051436 for CKD).",
    },
    "D051436": {
        "seed_name": "Chronic Kidney Diseases",
        "draco_name": "chronic kidney insufficiency",
        "priority_category": "Chronic kidney disease",
        "rd_names": [
            "Renal Insufficiency",
            "Kidney Failure, Chronic",
            "Chronic Kidney Disease Stage 5",
        ],
        "optimuskg_ids": ["MONDO_0024327", "EFO_0003884", "MONDO_0005300"],
        "notes": "MeSH Renal Insufficiency, Chronic (CKD) node in DRACO top_3.",
    },
    "D000437": {
        "seed_name": "Alcohol Use Disorder",
        "draco_name": "alcohol use disorder",
        "priority_category": "Substance use disorders, including alcohol",
        "rd_names": [
            "Alcohol Use Disorder",
        ],
        "optimuskg_ids": ["MONDO_0002046", "MONDO_0007079"],
        "notes": "Direct MeSH match in DRACO top_3.",
    },
    "D002292": {
        "seed_name": "renal cell carcinoma",
        "draco_name": "renal cell carcinoma",
        "priority_category": "Cancer and cancer related conditions",
        "rd_names": [
            "Renal Cell Carcinoma",
            "Renal cell carcinoma",
            "Clear-Cell Metastatic Renal Cell Carcinoma",
        ],
        "optimuskg_ids": ["EFO_0000681", "MONDO_0005086", "EFO_0000349"],
        "notes": "Direct MeSH match in DRACO top_3.",
    },
}


def get_mesh_allowlist() -> dict[str, dict]:
    """Return a shallow copy of the hand-checked 9-seed / 10-MeSH allowlist."""
    return {k: dict(v) for k, v in CURATED_SEED_MESH_ALLOWLIST.items()}


def build_seed_library() -> list[DiseaseRecord]:
    """Minimal seed list for dual-model screening (expand with curated IDs)."""
    seeds = [
        ("Alzheimer disease", "Alzheimer’s disease and related dementias"),
        ("osteoarthritis", "Osteoarthritis"),
        ("Diabetes", "Diabetes"),
        ("Type 2 Diabetes Mellitus", "Diabetes"),
        ("Major Depressive Disorder", "Common mental health conditions"),
        ("Parkinson Disease", "Common neurologic conditions"),
        ("Heart Failure", "Common cardiovascular diseases"),
        ("Chronic Kidney Diseases", "Chronic kidney disease"),
        ("Alcohol Use Disorder", "Substance use disorders, including alcohol"),
        ("renal cell carcinoma", "Cancer and cancer related conditions"),
    ]
    out = []
    for name, cat in seeds:
        out.append(
            DiseaseRecord(
                query_name=name,
                priority_category=cat,
                burden_source="official ReGen priority category (verify citations if needed)",
                eligibility_rationale="Priority category match; ingredient eligibility not verified",
                draco_condition_ids=[],
                draco_condition_names=[],
                repurposedrugs_disease_names=[],
                mapping_status="unknown",
            )
        )
    return out


def attach_model_names(
    records: list[DiseaseRecord],
    draco_names: dict[str, str],
    rd_names: list[str],
) -> list[DiseaseRecord]:
    """Fill model-side names by normalized substring / equality matches."""
    rd_by_norm = {norm(x): x for x in rd_names}
    updated = []
    for rec in records:
        q = norm(rec.query_name)
        d_ids, d_names = [], []
        for cid, cname in draco_names.items():
            cn = norm(cname)
            if q == cn or q in cn or cn in q:
                d_ids.append(cid)
                d_names.append(cname)
        r_names = []
        for rn, original in rd_by_norm.items():
            if q == rn or q in rn or rn in q:
                r_names.append(original)
        status = "mapped" if (d_names and r_names) else ("partial" if (d_names or r_names) else "unknown")
        updated.append(
            DiseaseRecord(
                **{
                    **asdict(rec),
                    "draco_condition_ids": sorted(set(d_ids)),
                    "draco_condition_names": sorted(set(d_names)),
                    "repurposedrugs_disease_names": sorted(set(r_names)),
                    "mapping_status": status,
                }
            )
        )
    return updated


def write_library(path: str | Path, records: list[DiseaseRecord]) -> None:
    path = Path(path)
    path.write_text(
        json.dumps(
            {
                "source": "https://regendrugschallenge.org/challenge-priorities/",
                "official_priority_categories": list(OFFICIAL_PRIORITY_CATEGORIES),
                "note": "Model ID mappings are provisional; unknown mappings remain visible.",
                "diseases": [asdict(r) for r in records],
            },
            indent=2,
        )
    )
