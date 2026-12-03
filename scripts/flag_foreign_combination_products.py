#!/usr/bin/env python3
"""Flag candidate pairs approved as a combination product abroad but not by the FDA.

foreign_combination_product_not_fda is set when both drugs are active
ingredients of one product that a foreign regulator has authorised, and no FDA
product (Orange Book, or Phesgo) contains both. Everything else is unset.

Foreign evidence comes from two places:
  1. The EMA centrally authorised medicines list (human, authorised or withdrawn)
     for products with two or more active substances.
  2. CURATED_FOREIGN below: national or Asian approvals (CDSCO India, PMDA Japan,
     NMPA China, MFDS Korea, Vietnam, EU national procedures) verified by source.

Unset means no foreign fixed-dose product was found in these sources, not a
proof that none exists: national registers were not searched exhaustively.
Combination regimens approved as two separate products (axitinib + avelumab) are
not fixed-dose products, and that pair is also FDA-approved, so it stays unset.

Does not change ranking. Adds:
  foreign_combination_product_not_fda
  foreign_combination_product_detail
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import List, Tuple

import pandas as pd

import flag_combination_products as fda

FLAG = "foreign_combination_product_not_fda"
DETAIL = "foreign_combination_product_detail"
COLUMN_SPECS = [
    (FLAG, "Foreign combination product, not FDA", "cat"),
    (DETAIL, "Foreign combination product detail", "text"),
]

YES = "true"  # pragma: allowlist secret
NO = "false"  # pragma: allowlist secret

EMA_STATUSES = {"authorised", "withdrawn"}

# ingredients, agency, product, evidence. Each entry was checked against the
# regulator's own list or label, and against the FDA match in this script.
CURATED_FOREIGN = [
    (("glimepiride", "metformin"), "CDSCO (India)", "Amaryl M (approved 13 Nov 2002)", "CDSCO new drugs list item 356; Sanofi India PI Dec 2025"),
    (("gliclazide", "metformin"), "CDSCO (India); MFDS (Korea)", "Diamicron XR MEX, Glizid-M (CDSCO 3 Mar 2020)", "CDSCO FDC list 2020 item 5; Korea registration 5072"),
    (("vildagliptin", "dapagliflozin"), "CDSCO (India)", "vildagliptin + dapagliflozin FDC (8 Apr 2022)", "CDSCO FDC list 2022 item 18"),
    (("pioglitazone", "vildagliptin"), "CDSCO (India)", "vildagliptin + pioglitazone FDC (16 Sep 2022)", "CDSCO FDC list 2022 item 33"),
    (("perindopril", "indapamide"), "EU national procedures; NMPA (China)", "Preterax, Coversyl Plus, Noliprel; NMPA H20254655 (24 Jun 2025)", "EMA PSUSA nationally authorised list 00010230; NMPA record"),
    (("latanoprost", "timolol"), "PMDA (Japan); EU national procedures", "Xalacom (PMDA 20 Jan 2010; EU from 2000)", "Viatris Japan interview form; EMA PSUSA list 00001833"),
    (("rosuvastatin", "telmisartan"), "MFDS (Korea)", "Romitel, Duotelmi (29 Jul 2020)", "MFDS nedrug item 202005526"),
    (("rosuvastatin", "valsartan"), "MFDS (Korea)", "valsartan/rosuvastatin tablets", "health.kr drug 2020121800002 (MFDS source)"),
    (("ramipril", "amlodipine"), "EU national procedures; CDSCO (India)", "Ramipril/amlodipine Krka (2017), Icomb (Italy, 2014); CDSCO 2003-2004", "HPRA SmPC PA1347/072; AIFA SmPC; CDSCO FDC list 1961-2019"),
    (("amlodipine", "lisinopril"), "EU national procedures", "Saval (PT), Lisam (AT), Lizam (HU), Lisonorm (ES)", "EMA PSUSA nationally authorised list 00010192"),
    (("pregabalin", "duloxetine"), "CDSCO (India)", "pregabalin + duloxetine capsules (16 Dec 2022)", "CDSCO FDC list 2022 item 58"),
    (("amlodipine", "nebivolol"), "CDSCO (India)", "nebivolol + amlodipine tablets (6 Sep 2006)", "CDSCO FDC list 1961-2019 item 594"),
    (("atorvastatin", "fenofibrate"), "CDSCO (India)", "Atorlip-F (atorvastatin 10 mg + fenofibrate 145 mg)", "Cipla prescribing information, licences MNB/05/109 and M/447/2007"),
    (("moxifloxacin", "dexamethasone"), "Vietnam Drug Administration", "Vigadexa eye drops (VN1-233-10, 6 Jan 2010)", "Vietnam marketing authorisation record"),
]


def ema_products(path: Path) -> List[dict]:
    table = pd.read_csv(path, dtype=str)
    table = table[(table["category"] == "human") & table["authorisation_status"].isin(EMA_STATUSES)]
    products = []
    for _, record in table.iterrows():
        substances = [part.strip() for part in str(record["active_substance"]).replace(" / ", ",").split(",") if part.strip()]
        keys = frozenset(fda.strip_salts(part) for part in substances)
        if len(keys) < 2:
            continue
        products.append(
            {
                "ingredients": keys,
                "trade": record["medicine_name"],
                "status": record["authorisation_status"],
                "date": str(record["marketing_authorisation_date"])[:10],
            }
        )
    return products


def curated_products() -> List[dict]:
    return [
        {"ingredients": frozenset(ingredients), "trade": product, "agency": agency, "evidence": evidence}
        for ingredients, agency, product, evidence in CURATED_FOREIGN
    ]


def foreign_detail(ema_hits: List[dict], curated_hits: List[dict]) -> str:
    parts = []
    if ema_hits:
        marketed = [item for item in ema_hits if item["status"] == "authorised"] or ema_hits
        item = sorted(marketed, key=lambda hit: hit["date"])[0]
        note = "" if item["status"] == "authorised" else ", withdrawn"
        parts.append(f"{item['trade']} (EMA{note})")
    for item in curated_hits:
        parts.append(f"{item['trade']} ({item['agency']})")
    return "; ".join(parts)


def flag_rows(rows: List[dict], fda_products: List[dict], ema: List[dict], curated: List[dict]) -> Tuple[int, int]:
    flagged = 0
    fda_blocked = 0
    for row in rows:
        drug_a, drug_b = row["drug_a"], row["drug_b"]
        ema_hits = fda.match_pair(drug_a, drug_b, ema)
        curated_hits = fda.match_pair(drug_a, drug_b, curated)
        if (ema_hits or curated_hits) and fda.match_pair(drug_a, drug_b, fda_products):
            fda_blocked += 1
            ema_hits, curated_hits = [], []
        if ema_hits or curated_hits:
            row[FLAG], row[DETAIL] = YES, foreign_detail(ema_hits, curated_hits)
            flagged += 1
        else:
            row[FLAG], row[DETAIL] = NO, ""
    return flagged, fda_blocked


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--master-csv", type=Path, default=Path("/workspace/private/novel_candidates_master.csv"))
    parser.add_argument("--master-html", type=Path, default=Path("/workspace/private/master_table_view.html"))
    parser.add_argument("--orange-book", type=Path, default=Path("/tmp/combo_sources/products.txt"))
    parser.add_argument("--ema-csv", type=Path, default=Path("/tmp/combo_sources/drugs_ema_2023.csv"))
    args = parser.parse_args()

    fda_products = [item for item in fda.load_orange_book(args.orange_book) if item["authority"] == "FDA"]
    with args.master_csv.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    for column, _label, _kind in COLUMN_SPECS:
        if column not in fieldnames:
            fieldnames.append(column)

    flagged, fda_blocked = flag_rows(rows, fda_products, ema_products(args.ema_csv), curated_products())

    with args.master_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    if args.master_html.exists():
        fda.update_html_columns(args.master_html, rows, COLUMN_SPECS)
    print(f"rows={len(rows)} flagged={flagged} suppressed_because_fda_approved={fda_blocked}")


if __name__ == "__main__":
    main()
