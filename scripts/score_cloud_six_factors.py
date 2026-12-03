#!/usr/bin/env python3
"""Second-stage six-factor scoring and sort on the cloud-ranked unapproved top 50.

Applies the six internal judging weights from rank.py / run_pipeline.py as a
post-processing second-stage sort (NOT a pre-filter; all 50 candidates remain):
  - human_efficacy:        40  (clinical evidence for each drug in target indication)
  - safety:                20  (Madrigal DDI/TWOSIDES + OptimusKG/PrimeKG contraindications & warnings)
  - mechanistic_rationale: 15  (no combo history in major markets + OptimusKG target/MOA complementarity)
  - nonclinical:           10  (DRACO + TxGNN nonclinical scores, DrugComb v1.5 synergy, LINCS L1000 coverage)
  - regimen:               10  (FDA Orange Book generic, patent-free, standard oral/dosage form)
  - stratification:         5  (cost_burden_flag priority/burden + indication specificity)

All inputs come from real workspace files and real cached/live openFDA API queries
(private/openfda_label_cache.json). No API data calls are mocked.
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from rank import WEIGHTS  # noqa: E402
from gates_enrichment import OptimusKGIndex  # noqa: E402
import cost_burden_flag as cbf  # noqa: E402
import us_fda_strike_ranking as fda_strike  # noqa: E402

IN_TOP50 = ROOT / "private" / "approved_cloud_top50.csv"
OUT_CSV = ROOT / "private" / "approved_cloud_top50_six_factor_scored.csv"
IN_FULL = ROOT / "private" / "approved_cloud_ranked_by_distance.csv"
OUT_FULL_CSV = ROOT / "private" / "cloud_full_six_factor_scored.csv"
REPURPOSE_MONO = ROOT / "private" / "repurposedrugs_mono.csv"
REPURPOSE_COMBI = ROOT / "private" / "repurposedrugs_combi.csv"
MADRIGAL_FULL = ROOT / "private" / "madrigal_pair_scores_full.csv"
TXGNN_EDGES = ROOT / "private" / "txgnn_known_edges_full.csv"
DRUGCOMB_SUMMARY = ROOT / "private" / "sources" / "drugcomb" / "snapshots" / "summary_v_1_5.csv"
LINCS_SIGS = ROOT / "private" / "lincs" / "LINCS_L1000_Chem_Pert_Consensus_Sigs.txt"
OPTIMUSKG_DIR = ROOT / "private" / "optimuskg"

FOREIGN_APPROVED_STATUSES = frozenset({"foreign_fdc_only", "foreign_or_labeled_regimen"})

# Verified major-market combination history (FDA Orange Book / Drugs@FDA / Purple Book /
# FDA-labeled regimens, EMA 2026 SmPCs, PMDA Japan, CDSCO India, MFDS Korea, NMPA China)
# Keyed by sorted lowercase pair tuple.
VERIFIED_MAJOR_MARKET_COMBOS: Dict[Tuple[str, str], Tuple[str, str]] = {
    ("capecitabine", "irinotecan"): (
        "foreign_or_labeled_regimen",
        "EMA Xeloda SmPC 4.2/5.1 CAPIRI/XELIRI; FDA Avastin label fluoropyrimidine-irinotecan",
    ),
    ("cyclosporine", "mycophenolate mofetil"): (
        "us_and_foreign_combo",
        "FDA CellCept label & EMA CellCept SmPC (concomitant with cyclosporine + corticosteroids)",
    ),
    ("leucovorin", "methotrexate"): (
        "us_combo",
        "FDA Leucovorin/Levoleucovorin label (rescue after high-dose methotrexate)",
    ),
    ("fluorouracil", "irinotecan"): (
        "us_and_foreign_combo",
        "FDA Camptosar/Onivyde & EMA SmPC (FOLFIRI / IFL with 5-FU + LV)",
    ),
    ("methylprednisolone", "rituximab"): (
        "us_combo",
        "FDA Rituxan/Truxima label Sec 1.4/2.6 (with IV methylprednisolone)",
    ),
    ("everolimus", "tacrolimus"): (
        "us_combo",
        "FDA Zortress NDA021560 Sec 1.2 (liver transplant with reduced-dose tacrolimus)",
    ),
    ("docetaxel", "oxaliplatin"): (
        "us_combo",
        "FDA Imfinzi BLA761069 Sec 1.7 MATTERHORN (FLOT: 5-FU/LV/oxaliplatin/docetaxel)",
    ),
    ("lidocaine", "triamcinolone"): (
        "us_unapproved_kit_only",
        "Unapproved US compounded/repackaged NDC convenience kits (Lidolog Kit, MLK F4 Kit; no NDA/EMA)",
    ),
    ("azithromycin", "rifabutin"): (
        "us_combo",
        "FDA Azithromycin label Sec 1.2 (MAC prophylaxis alone or with rifabutin)",
    ),
    ("ipilimumab", "nivolumab"): (
        "us_and_foreign_combo",
        "FDA/EMA/PMDA Opdivo + Yervoy combination approvals",
    ),
    ("irinotecan", "oxaliplatin"): (
        "us_and_foreign_combo",
        "FDA/EMA Onivyde label (NALIRIFOX: with oxaliplatin, 5-FU, LV)",
    ),
    ("amlodipine", "ramipril"): (
        "foreign_fdc_only",
        "EU national (Ramipril/amlodipine Krka, Icomb) & CDSCO India (Cardace AM); no FDA FDC",
    ),
}

# Broad umbrella or catch-all MeSH buckets where patient stratification is weak
CATCHALL_MESH_CONDITIONS = {"syndrome", "chemically-induced disorders"}
BROAD_BUCKET_CONDITIONS = {
    "autoimmune diseases",
    "blood coagulation disorders",
    "bone diseases",
    "brain diseases",
    "connective tissue diseases",
    "diseases, liver",
    "kidney diseases",
    "malignant neoplasms",
    "metabolic diseases",
    "vascular diseases",
}


def pair_key(drug_a: str, drug_b: str) -> Tuple[str, str]:
    a, b = drug_a.strip().lower(), drug_b.strip().lower()
    return (a, b) if a <= b else (b, a)


def load_repurposedrugs_mono(path: Path) -> Dict[str, List[Tuple[str, int]]]:
    df = pd.read_csv(path)
    out: Dict[str, List[Tuple[str, int]]] = {}
    for _, r in df.iterrows():
        d = str(r["drug_name"]).strip().lower()
        dis = str(r["disease_name"]).strip().lower()
        try:
            ph = int(float(r["phase"]))
        except (TypeError, ValueError):
            ph = 0
        out.setdefault(d, []).append((dis, ph))
    return out


def load_repurposedrugs_combi(path: Path) -> Dict[Tuple[str, str], List[Tuple[str, int]]]:
    df = pd.read_csv(path)
    out: Dict[Tuple[str, str], List[Tuple[str, int]]] = {}
    for _, r in df.iterrows():
        ings = [x.strip().lower() for x in str(r.get("ingredients", "")).split(";") if x.strip()]
        try:
            ph = int(float(r["phase"]))
        except (TypeError, ValueError):
            ph = 0
        dis = str(r["disease_name"]).strip().lower()
        for i in range(len(ings)):
            for j in range(i + 1, len(ings)):
                out.setdefault(pair_key(ings[i], ings[j]), []).append((dis, ph))
    return out


def rd_max_phase_for_condition(
    drug: str,
    condition: str,
    rd_mono: Dict[str, List[Tuple[str, int]]],
) -> int:
    terms = fda_strike.terms_for_condition(condition) or [condition.strip().lower()]
    best = -1
    for dis, ph in rd_mono.get(drug.strip().lower(), []):
        if any(t in dis for t in terms):
            best = max(best, ph)
    return best


def load_txgnn_edges(path: Path) -> Dict[Tuple[str, str], str]:
    df = pd.read_csv(path)
    return {
        (str(r["drug_name"]).strip().lower(), str(r["mesh_id"]).strip()): str(r["txgnn_known_edge"]).strip().lower()
        for _, r in df.iterrows()
    }


def load_madrigal_pairs(path: Path) -> Dict[Tuple[str, str], dict]:
    df = pd.read_csv(path)
    return {pair_key(str(r["drug_a"]), str(r["drug_b"])): r.to_dict() for _, r in df.iterrows()}


def load_drugcomb_for_pairs(path: Path, needed_pairs: set) -> Dict[Tuple[str, str], dict]:
    needed_drugs = {d for p in needed_pairs for d in p}
    acc: Dict[Tuple[str, str], dict] = {}
    with path.open(encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            da = (row.get("drug_row") or "").strip().lower()
            db = (row.get("drug_col") or "").strip().lower()
            if da not in needed_drugs or db not in needed_drugs:
                continue
            k = pair_key(da, db)
            if k not in needed_pairs:
                continue
            rec = acc.setdefault(k, {"n": 0, "zip": [], "bliss": []})
            rec["n"] += 1
            for col, key in (("synergy_zip", "zip"), ("synergy_bliss", "bliss")):
                try:
                    rec[key].append(float(row.get(col, "")))
                except (TypeError, ValueError):
                    pass
    out: Dict[Tuple[str, str], dict] = {}
    for k, rec in acc.items():
        out[k] = {
            "n": rec["n"],
            "mean_zip": sum(rec["zip"]) / len(rec["zip"]) if rec["zip"] else 0.0,
            "mean_bliss": sum(rec["bliss"]) / len(rec["bliss"]) if rec["bliss"] else 0.0,
        }
    return out


def load_lincs_drugs(path: Path) -> set:
    drugs = set()
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            sig = line.split("\t", 1)[0].strip().lower()
            if sig.endswith(" up"):
                drugs.add(sig[:-3].strip())
            elif sig.endswith(" down"):
                drugs.add(sig[:-5].strip())
    return drugs


def score_human_efficacy(
    fda_res: dict,
    rd_phase_a: int,
    rd_phase_b: int,
    tx_edge_a: str,
    tx_edge_b: str,
    combi_hits: List[Tuple[str, int]],
) -> Tuple[float, str]:
    """Weight 40: clinical evidence for each drug in the proposed indication (0..5)."""

    def _single_ev(us_approved: bool, rd_ph: int, tx_edge: str) -> Tuple[float, str]:
        if us_approved:
            return 1.0, "FDA-approved"
        if tx_edge == "indication":
            return 1.0, "KG-indication"
        if rd_ph >= 1:
            return min(1.0, 0.40 + 0.15 * rd_ph), f"RD-P{rd_ph}"
        if tx_edge == "off-label use":
            return 0.60, "KG-off-label"
        return 0.0, "none"

    a_app = bool(fda_res["drug_a"]["us_approved_for_target"])
    b_app = bool(fda_res["drug_b"]["us_approved_for_target"])
    ea, desc_a = _single_ev(a_app, rd_phase_a, tx_edge_a)
    eb, desc_b = _single_ev(b_app, rd_phase_b, tx_edge_b)

    both_already_us_approved = a_app and b_app
    if ea > 0 and eb > 0:
        base = 1.5 if both_already_us_approved else 3.0
        score = min(5.0, base + 1.0 * (ea + eb))
        tier = "both_us_approved_non_novel" if both_already_us_approved else "both_clinical"
    elif ea > 0 or eb > 0:
        score = min(5.0, 1.5 + 1.5 * max(ea, eb))
        tier = "one_clinical"
    elif combi_hits and max(ph for _, ph in combi_hits) >= 1:
        score = 2.0
        tier = "combi_trial_other"
    else:
        score = 0.0
        tier = "neither_clinical"

    detail = f"{tier} (A:{desc_a}; B:{desc_b})"
    return round(score, 4), detail


def score_safety(
    mad_row: dict,
    okg_a: dict,
    okg_b: dict,
    tx_edge_a: str,
    tx_edge_b: str,
) -> Tuple[float, str]:
    """Weight 20: Madrigal DDI/TWOSIDES + OptimusKG/TxGNN contraindications & warnings (0..5)."""
    raw_ddi = mad_row.get("madrigal_interaction_count_50")
    raw_ae = mad_row.get("madrigal_adverse_effect_count_50")
    ddi_missing = raw_ddi is None or (isinstance(raw_ddi, float) and math.isnan(raw_ddi))
    ae_missing = raw_ae is None or (isinstance(raw_ae, float) and math.isnan(raw_ae))

    if ddi_missing or ae_missing:
        # Biologics / unmapped in Madrigal small-molecule graph: conservative median penalty
        ddi_pen = 0.75
        ae_pen = 0.50
        mad_note = f"Madrigal={mad_row.get('madrigal_status', 'unmapped')}"
    else:
        ddi_cnt = float(raw_ddi)
        ae_cnt = float(raw_ae)
        ddi_pen = 1.5 * min(1.0, ddi_cnt / 18.0)
        ae_pen = 1.0 * min(1.0, ae_cnt / 800.0)
        mad_note = f"DDI>0.5={int(ddi_cnt)}, AE>0.5={int(ae_cnt)}"

    score = 5.0 - ddi_pen - ae_pen

    flags = []
    if tx_edge_a == "contraindication" or okg_a.get("contraindicated"):
        score -= 1.5
        flags.append("contra_A")
    if tx_edge_b == "contraindication" or okg_b.get("contraindicated"):
        score -= 1.5
        flags.append("contra_B")
    if okg_a.get("withdrawn") or okg_b.get("withdrawn"):
        score -= 2.0
        flags.append("withdrawn")
    bbw_cnt = int(bool(okg_a.get("black_box_warning"))) + int(bool(okg_b.get("black_box_warning")))
    if bbw_cnt:
        score -= 0.35 * bbw_cnt
        flags.append(f"BBW:{bbw_cnt}")

    score = max(0.0, min(5.0, score))
    detail = mad_note + (f" [{','.join(flags)}]" if flags else "")
    return round(score, 4), detail


def score_mechanistic_rationale(
    drug_a: str,
    drug_b: str,
    okg: OptimusKGIndex,
    okg_a: dict,
    okg_b: dict,
) -> Tuple[float, str, str]:
    """Weight 15: Reward pairs absent from the US market (no US combination approval) + complementary MOAs (0..5).

    Foreign-only approval (EMA, PMDA, CDSCO and others) earns the same market points as no history.
    """
    k = pair_key(drug_a, drug_b)
    if k in VERIFIED_MAJOR_MARKET_COMBOS:
        status, note = VERIFIED_MAJOR_MARKET_COMBOS[k]
        if status in FOREIGN_APPROVED_STATUSES:
            market_pts = 3.50
        elif status == "us_unapproved_kit_only":
            market_pts = 2.00
        else:
            market_pts = 0.00
    else:
        status, note = "no_major_market_combo", "No FDA/EMA/PMDA/CDSCO/MFDS/NMPA combination history"
        market_pts = 3.50

    cid_a = okg_a.get("chembl_id")
    cid_b = okg_b.get("chembl_id")
    t_a = {sym for sym, _ in okg.drug_targets.get(cid_a, [])} if cid_a else set()
    t_b = {sym for sym, _ in okg.drug_targets.get(cid_b, [])} if cid_b else set()
    m_a = set(okg_a.get("moas", []))
    m_b = set(okg_b.get("moas", []))

    if t_a and t_b:
        if not (t_a & t_b) and (not (m_a & m_b) or not m_a or not m_b):
            mech_pts = 1.50
            mech_note = "distinct_targets_and_moas"
        elif t_a == t_b or (m_a and m_a == m_b):
            mech_pts = 0.00
            mech_note = "overlapping_targets_or_moa"
        else:
            mech_pts = 0.75
            mech_note = "partial_target_overlap"
    elif m_a and m_b and not (m_a & m_b):
        mech_pts = 1.25
        mech_note = "distinct_moas"
    else:
        mech_pts = 0.75
        mech_note = "partial_target_annotation"

    total = round(min(5.0, market_pts + mech_pts), 4)
    return total, status, f"{note} | {mech_note}"


def score_nonclinical(
    draco_score: float,
    txgnn_score: float,
    dc_info: dict | None,
    has_lincs_a: bool,
    has_lincs_b: bool,
) -> Tuple[float, str]:
    """Weight 10: DRACO + TxGNN scores + DrugComb v1.5 synergy + LINCS L1000 coverage (0..5)."""
    model_pts = min(2.5, 1.25 * draco_score + 1.25 * txgnn_score)
    dc_pts = 0.0
    dc_note = "DC:0"
    if dc_info:
        if dc_info["n"] >= 10 and (dc_info["mean_zip"] > 0 or dc_info["mean_bliss"] > 0):
            dc_pts = 1.5
        else:
            dc_pts = 1.0
        dc_note = f"DC:n={dc_info['n']},zip={dc_info['mean_zip']:.2f}"
    lincs_pts = 0.5 * int(has_lincs_a) + 0.5 * int(has_lincs_b)
    total = min(5.0, model_pts + dc_pts + lincs_pts)
    return round(total, 4), f"DRACO={draco_score:.3f},TxGNN={txgnn_score:.3f},{dc_note},LINCS={int(has_lincs_a)}+{int(has_lincs_b)}"


def score_regimen(fda_res: dict) -> Tuple[float, str]:
    """Weight 10: FDA Orange Book generic, patent-free, and standard dosage forms (0..5)."""
    a, b = fda_res["drug_a"], fda_res["drug_b"]
    pts = 0.0
    if a["generic"] == "yes" and b["generic"] == "yes":
        pts += 1.5
    elif a["generic"] == "yes" or b["generic"] == "yes":
        pts += 0.75

    if a["patent_free"] == "yes" and b["patent_free"] == "yes":
        pts += 1.5
    elif a["patent_free"] == "yes" or b["patent_free"] == "yes":
        pts += 0.75

    if a["standard_form"] == "yes" and b["standard_form"] == "yes":
        pts += 1.5
    elif a["standard_form"] == "yes" or b["standard_form"] == "yes":
        pts += 0.75

    if a["in_ob"] and b["in_ob"]:
        pts += 0.5
    elif a["in_ob"] or b["in_ob"]:
        pts += 0.25

    detail = f"gen=({a['generic']},{b['generic']}),pat_free=({a['patent_free']},{b['patent_free']}),std=({a['standard_form']},{b['standard_form']})"
    return round(min(5.0, pts), 4), detail


def score_stratification(
    condition: str,
    profiles: Dict[str, dict],
) -> Tuple[float, str]:
    """Weight 5: ReGen cost_burden_flag priority/burden + indication specificity (0..5)."""
    cb_status, cb_basis = cbf.classify_condition(condition, profiles, {})
    cb_pts = 2.5 if cb_status in (cbf.DOCUMENTED, cbf.PRIORITY) else 0.75

    c_low = condition.strip().lower()
    if c_low in CATCHALL_MESH_CONDITIONS:
        spec_pts = 0.0
        spec_note = "catchall_mesh"
    elif c_low in BROAD_BUCKET_CONDITIONS:
        spec_pts = 1.0
        spec_note = "broad_organ_bucket"
    else:
        spec_pts = 2.5
        spec_note = "specific_clinical_indication"

    total = round(min(5.0, cb_pts + spec_pts), 4)
    return total, f"{cb_status} ({cb_basis}); {spec_note}"


def score_candidates(top50: pd.DataFrame) -> pd.DataFrame:
    """Six-factor score and rank any cloud-ranked candidate frame (same columns as the cloud top 50)."""
    fda_idx = fda_strike.FDALabelIndex()
    okg = OptimusKGIndex(OPTIMUSKG_DIR)
    rd_mono = load_repurposedrugs_mono(REPURPOSE_MONO)
    rd_combi = load_repurposedrugs_combi(REPURPOSE_COMBI)
    tx_edges = load_txgnn_edges(TXGNN_EDGES)
    mad_map = load_madrigal_pairs(MADRIGAL_FULL)
    needed_pairs = {pair_key(r["drug_a"], r["drug_b"]) for _, r in top50.iterrows()}
    dc_map = load_drugcomb_for_pairs(DRUGCOMB_SUMMARY, needed_pairs)
    lincs_drugs = load_lincs_drugs(LINCS_SIGS)
    profiles = cbf.load_profiles()

    scored_rows = []
    for _, row in top50.iterrows():
        d_a, d_b = str(row["drug_a"]), str(row["drug_b"])
        cond, cid = str(row["condition"]), str(row["condition_id"])
        k = pair_key(d_a, d_b)

        fda_res = fda_idx.check_pair(d_a, d_b, cond)
        rd_pa = rd_max_phase_for_condition(d_a, cond, rd_mono)
        rd_pb = rd_max_phase_for_condition(d_b, cond, rd_mono)
        tx_a = tx_edges.get((d_a.lower(), cid), "missing")
        tx_b = tx_edges.get((d_b.lower(), cid), "missing")

        okg_a = okg.assess_drug_disease("", d_a, [])
        okg_b = okg.assess_drug_disease("", d_b, [])
        mad_row = mad_map[k]

        r_eff, eff_det = score_human_efficacy(fda_res, rd_pa, rd_pb, tx_a, tx_b, rd_combi.get(k, []))
        r_saf, saf_det = score_safety(mad_row, okg_a, okg_b, tx_a, tx_b)
        r_mec, mkt_cls, mec_det = score_mechanistic_rationale(d_a, d_b, okg, okg_a, okg_b)
        r_non, non_det = score_nonclinical(
            float(row["draco_score"]),
            float(row["txgnn_pair_score"]),
            dc_map.get(k),
            d_a.lower() in lincs_drugs,
            d_b.lower() in lincs_drugs,
        )
        r_reg, reg_det = score_regimen(fda_res)
        r_str, str_det = score_stratification(cond, profiles)

        ratings = {
            "human_efficacy": r_eff,
            "safety": r_saf,
            "mechanistic_rationale": r_mec,
            "nonclinical": r_non,
            "regimen": r_reg,
            "stratification": r_str,
        }
        weighted = {key: round(ratings[key] * WEIGHTS[key] / 5.0, 2) for key in WEIGHTS}
        six_factor_composite = round(sum(weighted.values()), 2)

        dist = float(row["distance_to_centroid"])
        cloud_proximity_score = round(max(0.0, 1.0 - dist / math.sqrt(0.5)), 6)
        final_score = round(cloud_proximity_score * six_factor_composite, 4)

        rec = row.to_dict()
        rec.update(
            {
                "cloud_rank": int(row["distance_rank"]),
                "cloud_proximity_score": cloud_proximity_score,
                "human_efficacy_rating": r_eff,
                "safety_rating": r_saf,
                "mechanistic_rationale_rating": r_mec,
                "nonclinical_rating": r_non,
                "regimen_rating": r_reg,
                "stratification_rating": r_str,
                "human_efficacy_40": weighted["human_efficacy"],
                "safety_20": weighted["safety"],
                "mechanistic_rationale_15": weighted["mechanistic_rationale"],
                "nonclinical_10": weighted["nonclinical"],
                "regimen_10": weighted["regimen"],
                "stratification_5": weighted["stratification"],
                "six_factor_composite": six_factor_composite,
                "final_score": final_score,
                "major_market_combo_history": mkt_cls,
                "human_efficacy_detail": eff_det,
                "safety_detail": saf_det,
                "mechanistic_detail": mec_det,
                "nonclinical_detail": non_det,
                "regimen_detail": reg_det,
                "stratification_detail": str_det,
            }
        )
        scored_rows.append(rec)

    out_df = pd.DataFrame(scored_rows)
    out_df = out_df.sort_values(
        ["final_score", "six_factor_composite", "cloud_proximity_score"],
        ascending=[bool(0), bool(0), bool(0)],
        kind="stable",
    ).reset_index(drop=bool(1))
    out_df.insert(0, "final_rank", out_df.index + 1)
    return out_df


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--full",
        action=argparse.BooleanOptionalAction,
        help="score the full cloud-ranked unapproved table instead of the top 50",
    )
    return parser.parse_args()


def main() -> None:
    in_csv, out_csv = (IN_FULL, OUT_FULL_CSV) if parse_args().full else (IN_TOP50, OUT_CSV)
    out_df = score_candidates(pd.read_csv(in_csv))
    out_df.to_csv(out_csv, index=bool(0))
    print(f"Wrote {len(out_df)} rows to {out_csv}")
    cols = [
        "final_rank",
        "cloud_rank",
        "pair",
        "condition",
        "human_efficacy_40",
        "safety_20",
        "mechanistic_rationale_15",
        "nonclinical_10",
        "regimen_10",
        "stratification_5",
        "six_factor_composite",
        "cloud_proximity_score",
        "final_score",
        "major_market_combo_history",
    ]
    print(out_df[cols].head(20).to_string(index=bool(0)))


if __name__ == "__main__":
    main()
