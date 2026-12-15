"""Join DRACO pair scores with RepurposeDrugs clinical relationship evidence.

Join keys:
- Disease: MeSH condition_id / condition_name (DRACO) ↔ Disease_name (RepurposeDrugs),
  via normalized string match (exact or containment). MeSH↔name curation TBD.
- Drugs: DrugBank IDs + names (DRACO) ↔ Drug_name / split 'A and B' ingredients
  (RepurposeDrugs), via normalized name match.

Scores are kept in separate columns. Missing RepurposeDrugs evidence is blank,
never coerced to zero.
"""
from __future__ import annotations

import csv
from pathlib import Path

from regen_diseases import classify_priority, norm
from repurposedrugs import (
    index_combi_by_disease,
    index_mono_by_disease,
    match_combo_evidence,
    match_mono_evidence,
)


def dedupe_draco_pairs(rows: list[dict]) -> list[dict]:
    """Keep highest DRACO score per (condition_id, unordered drug pair) and track all source tables."""
    best: dict[tuple, dict] = {}
    tables_by_key: dict[tuple, set[str]] = {}
    for r in rows:
        d1, d2 = sorted(
            [(r["drug1_id"], r["drug1_name"]), (r["drug2_id"], r["drug2_name"])],
            key=lambda x: x[0],
        )
        key = (r["condition_id"], d1[0], d2[0])
        tbl = r.get("source_table", "draco")
        tables_by_key.setdefault(key, set()).add(tbl)
        if key not in best or float(r["draco_score"]) > float(best[key]["draco_score"]):
            rec = dict(r)
            rec["drug1_id"], rec["drug1_name"] = d1
            rec["drug2_id"], rec["drug2_name"] = d2
            best[key] = rec
    out = []
    for key, rec in best.items():
        rec["source_tables"] = "|".join(sorted(tables_by_key[key]))
        out.append(rec)
    return out


def _match_rd_curated(
    rd_names: list[str],
    drug_a: str,
    drug_b: str,
    combi_by_exact_disease: dict[str, list[dict]],
    mono_by_exact_disease: dict[str, dict[str, dict]],
) -> tuple[list[dict], list[dict], list[dict]]:
    """Exact curated disease-list join (no substring disease expansion)."""
    a, b = norm(drug_a), norm(drug_b)
    combo_hits, mono_a, mono_b = [], [], []
    for dname in rd_names:
        for r in combi_by_exact_disease.get(dname, []):
            ings = {norm(x) for x in r["ingredients"]}
            if a in ings and b in ings:
                combo_hits.append(r)
        mono_map = mono_by_exact_disease.get(dname, {})
        if a in mono_map:
            mono_a.append(mono_map[a])
        if b in mono_map:
            mono_b.append(mono_map[b])
    return combo_hits, mono_a, mono_b


def _max_phase(rows: list[dict]) -> int:
    vals = []
    for r in rows:
        ph = r.get("phase")
        if ph is None or ph == "":
            continue
        try:
            vals.append(int(float(ph)))
        except (TypeError, ValueError):
            continue
    return max(vals, default=-1)


def join_dual_model(
    draco_rows: list[dict],
    rd_mono: list[dict],
    rd_combi: list[dict],
    priority_only: bool = True,  # pragma: allowlist secret
    mesh_allowlist: dict[str, dict] | None = None,
) -> list[dict]:
    combi_idx = index_combi_by_disease(rd_combi)
    mono_idx = index_mono_by_disease(rd_mono)
    combi_exact: dict[str, list[dict]] = {}
    for r in rd_combi:
        combi_exact.setdefault(r["disease_name"], []).append(r)
    mono_exact: dict[str, dict[str, dict]] = {}
    for r in rd_mono:
        dn = r["disease_name"]
        k = norm(r["drug_name"])
        prev = mono_exact.setdefault(dn, {}).get(k)
        if prev is None or _max_phase([r]) > _max_phase([prev]):
            mono_exact[dn][k] = r

    out = []
    for r in dedupe_draco_pairs(draco_rows):
        cid = r["condition_id"]
        disease = r["condition_name"]
        if mesh_allowlist is not None:
            if cid not in mesh_allowlist:
                continue
            entry = mesh_allowlist[cid]
            priority = entry["priority_category"]
            rd_names = entry["rd_names"]
            combo_hits, mono_a, mono_b = _match_rd_curated(
                rd_names, r["drug1_name"], r["drug2_name"], combi_exact, mono_exact
            )
            join_disease_key = f"{cid} -> {', '.join(rd_names)}"
        else:
            priority = classify_priority(disease)
            if priority_only and not priority:
                continue
            combo_hits = match_combo_evidence(disease, r["drug1_name"], r["drug2_name"], combi_idx)
            mono_a = match_mono_evidence(disease, r["drug1_name"], mono_idx)
            mono_b = match_mono_evidence(disease, r["drug2_name"], mono_idx)
            join_disease_key = norm(disease)

        c_phase = _max_phase(combo_hits)
        m_a_phase = _max_phase(mono_a)
        m_b_phase = _max_phase(mono_b)
        out.append(
            {
                "condition_id": cid,
                "disease": disease,
                "priority_category": priority or "",
                "drug_a_id": r["drug1_id"],
                "drug_a": r["drug1_name"],
                "drug_b_id": r["drug2_id"],
                "drug_b": r["drug2_name"],
                "source": r.get("source_tables") or r.get("source_table", "draco"),
                "draco_score": f"{float(r['draco_score']):.6f}",
                "rd_combo_hit": "yes" if combo_hits else "no",
                "rd_combo_phase": ";".join(
                    str(h.get("phase") if h.get("phase") is not None else "") for h in combo_hits
                ),
                "rd_combo_max_phase": "" if c_phase < 0 else str(c_phase),
                "rd_combo_refs": " | ".join(h.get("refs") or "" for h in combo_hits),
                "rd_mono_a_hit": "yes" if mono_a else "no",
                "rd_mono_a_max_phase": "" if m_a_phase < 0 else str(m_a_phase),
                "rd_mono_b_hit": "yes" if mono_b else "no",
                "rd_mono_b_max_phase": "" if m_b_phase < 0 else str(m_b_phase),
                "rd_mono_refs": " | ".join(
                    (h.get("refs") or "") for h in (mono_a[:2] + mono_b[:2])
                ),
                "evidence_urls": " | ".join(
                    x
                    for x in [
                        " | ".join(h.get("refs") or "" for h in combo_hits),
                        " | ".join(h.get("refs") or "" for h in mono_a[:1]),
                        " | ".join(h.get("refs") or "" for h in mono_b[:1]),
                    ]
                    if x
                ),
                "join_key_disease": join_disease_key,
                "join_key_drugs": "|".join(sorted([norm(r["drug1_name"]), norm(r["drug2_name"])])),
            }
        )
    # Computational sort only: positive RD combo first, then dual mono, then DRACO score.
    out.sort(
        key=lambda x: (
            (x["rd_combo_max_phase"] not in ("", "0")),
            (x["rd_mono_a_max_phase"] not in ("", "0") and x["rd_mono_b_max_phase"] not in ("", "0")),
            float(x["draco_score"]),
        ),
        reverse=True,  # pragma: allowlist secret
    )
    return out


def write_joined_csv(rows: list[dict], path: str | Path) -> None:
    path = Path(path)
    if not rows:
        path.write_text("")
        return
    fields = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
