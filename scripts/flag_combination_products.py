#!/usr/bin/env python3
"""Flag candidate pairs that are already an approved combination product.

A row is "yes" when drug 1 and drug 2 are both active ingredients of one
FDA Orange Book product (marketed or discontinued, including co-packaged
kits) or of a combination product checked directly against FDA or EMA
because it is not in the Orange Book (Phesgo; Eucreas and the same
vildagliptin/metformin product).

A row is "unknown" when a component is not a specific drug substance, so
the pair cannot be looked up. Every other unmatched pair is "no".

Does not change ranking weights. Adds:
  existing_combination_product
  existing_combination_product_name
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Set, Tuple

FLAG = "existing_combination_product"
NAME = "existing_combination_product_name"

# Longer suffixes first. These are salts, hydrates, and marketed esters/prodrugs
# that Orange Book appends to the parent name used in the candidate table.
SALT_SUFFIXES = sorted(
    {
        "hydrochloride",
        "dihydrochloride",
        "hydrobromide",
        "hemifumarate",
        "furoate",
        "etabonate",
        "cilexetil",
        "cypionate",
        "etexilate",
        "medoxomil",
        "pivoxil",
        "axetil",
        "proxetil",
        "mofetil",
        "oxalate",
        "hyclate",
        "sodium",
        "potassium",
        "calcium",
        "magnesium",
        "zinc",
        "aluminum",
        "aluminium",
        "phosphate",
        "diphosphate",
        "bisphosphate",
        "sulfate",
        "sulphate",
        "bisulfate",
        "mesylate",
        "methanesulfonate",
        "maleate",
        "tartrate",
        "bitartrate",
        "acetate",
        "besylate",
        "besilate",
        "fumarate",
        "succinate",
        "citrate",
        "carbonate",
        "bicarbonate",
        "valerate",
        "propionate",
        "palmitate",
        "stearate",
        "decanoate",
        "enanthate",
        "pamoate",
        "napsylate",
        "tannate",
        "gluconate",
        "lactate",
        "nitrate",
        "camsylate",
        "esylate",
        "edisylate",
        "tosylate",
        "tromethamine",
        "lysine",
        "arginine",
        "meglumine",
        "olamine",
        "benzoate",
        "bromide",
        "chloride",
        "iodide",
        "monohydrate",
        "dihydrate",
        "trihydrate",
        "hemihydrate",
        "anhydrous",
        "micronized",
        "disodium",
        "monosodium",
        "dipotassium",
        "monopotassium",
        "hcl",
    },
    key=len,
    reverse=True,  # pragma: allowlist secret
)

# Parent name in the candidate table -> Orange Book parent name.
SYNONYMS = {
    "clavulanic acid": "clavulanate",
    "alendronic acid": "alendronate",
    "risedronic acid": "risedronate",
    "torasemide": "torsemide",
    "torsemide": "torasemide",
    "glyburide": "glibenclamide",
    "glibenclamide": "glyburide",
    "acetaminophen": "paracetamol",
    "paracetamol": "acetaminophen",
    "salbutamol": "albuterol",
    "albuterol": "salbutamol",
    "rifampicin": "rifampin",
    "rifampin": "rifampicin",
    "mycophenolic acid": "mycophenolate",
    "benzylpenicillin": "penicillin g",
    "phenoxymethylpenicillin": "penicillin v",
    "glycopyrronium": "glycopyrrolate",
    "glycopyrrolate": "glycopyrronium",
    "ciclosporin": "cyclosporine",
    "cyclosporine": "ciclosporin",
}

# Not a single active substance, so a negative Orange Book lookup is not a
# verification. Pairs that contain one of these and do not match a product
# stay "unknown".
AMBIGUOUS = {
    "biguanide",
    "ethanol",
    "curcumin",
    "quercetin",
    "resveratrol",
    "enoxolone",
    "petrolatum",
    "polihexanide",
    "propamidine",
    "cholecystokinin",
}

# FDA or EMA combination products that are not Orange Book small-molecule rows.
# Phesgo is a biologic fixed combination (Purple Book BLA 761170; also EMA).
# Eucreas is the EMA central vildagliptin/metformin product (also Icandra).
SUPPLEMENTAL = [
    {
        "ingredients": frozenset({"pertuzumab", "trastuzumab"}),
        "trade": "PHESGO",
        "type": "RX",
        "authority": "FDA",
        "form": "INJECTION;SUBCUTANEOUS",
        "ingredient_text": "PERTUZUMAB; TRASTUZUMAB; HYALURONIDASE-ZZXF",
        "n_ings": 2,
        "rld": "Yes",
        "approval": datetime(2020, 6, 29),
    },
    {
        "ingredients": frozenset({"vildagliptin", "metformin"}),
        "trade": "EUCREAS",
        "type": "authorised",
        "authority": "EMA",
        "form": "TABLET;ORAL",
        "ingredient_text": "VILDAGLIPTIN; METFORMIN HYDROCHLORIDE",
        "n_ings": 2,
        "rld": "Yes",
        "approval": datetime(2007, 11, 14),
    },
]


def normalize(text: str) -> str:
    text = text.lower().replace("/", " ")
    text = re.sub(r"[^a-z0-9\s\-]", " ", text).replace("-", " ")
    return re.sub(r"\s+", " ", text).strip()


def strip_salts(text: str) -> str:
    name = normalize(text)
    changed = True  # pragma: allowlist secret
    while changed:
        changed = False  # pragma: allowlist secret
        for salt in SALT_SUFFIXES:
            suffix = " " + salt
            if name.endswith(suffix) and len(name) > len(suffix):
                name = name[: -len(suffix)].strip()
                changed = True  # pragma: allowlist secret
                break
    return name


def name_keys(drug: str) -> Set[str]:
    base = strip_salts(drug)
    keys = {base}
    synonym = SYNONYMS.get(base)
    if synonym:
        keys.add(strip_salts(synonym))
    return {key for key in keys if key}


def load_orange_book(path: Path) -> List[dict]:
    products: List[dict] = []
    with path.open(encoding="latin1") as handle:
        header = handle.readline().rstrip("\n").split("~")
        for line in handle:
            parts = line.rstrip("\n").split("~")
            if len(parts) < len(header):
                continue
            record = dict(zip(header, parts))
            raw_ingredients = [part.strip() for part in record["Ingredient"].split(";") if part.strip()]
            if len(raw_ingredients) < 2:
                continue
            keys = []
            for ingredient in raw_ingredients:
                key = strip_salts(ingredient)
                if key:
                    keys.append(key)
            if len(set(keys)) < 2:
                continue
            products.append(
                {
                    "ingredients": frozenset(keys),
                    "trade": record["Trade_Name"].strip(),
                    "type": record["Type"].strip(),
                    "authority": "FDA",
                    "form": record["DF;Route"].strip(),
                    "ingredient_text": record["Ingredient"].strip(),
                    "n_ings": len(set(keys)),
                    "rld": record.get("RLD", "").strip(),
                    "approval": parse_approval(record.get("Approval_Date", "")),
                }
            )
    products.extend(SUPPLEMENTAL)
    return products


def is_brand(trade: str) -> bool:
    upper = trade.upper()
    return " AND " not in upper and ";" not in upper


def parse_approval(text: str) -> datetime:
    cleaned = text.strip()
    if cleaned.lower().startswith("approved prior"):
        return datetime(1981, 12, 31)
    try:
        return datetime.strptime(cleaned, "%b %d, %Y")
    except ValueError:
        return datetime(1900, 1, 1)


def marketed(item: dict) -> bool:
    return item["type"] in {"RX", "OTC", "authorised"}


def product_label(matches: List[dict]) -> str:
    """Name the best-known product. Prefer the earliest marketed reference brand."""

    def tier(item: dict) -> Tuple:
        return (
            0 if marketed(item) else 1,
            0 if item["n_ings"] == 2 else 1,
            0 if is_brand(item["trade"]) else 1,
            0 if item.get("rld") == "Yes" else 1,
            item["approval"],
            item["trade"],
        )

    current_brands = [item for item in matches if marketed(item) and is_brand(item["trade"]) and item.get("rld") == "Yes"]
    innovator_brands = [item for item in matches if is_brand(item["trade"]) and item.get("rld") == "Yes"]
    chosen = sorted(current_brands or matches, key=tier)[0]
    innovator = sorted(innovator_brands, key=tier)[0] if innovator_brands else chosen
    still_marketed = any(marketed(item) for item in matches)
    copack = "COPACK" in chosen["trade"].upper() or chosen["form"].upper().startswith("KIT")
    notes = [chosen["authority"]]
    display = chosen["trade"]
    if current_brands:
        display = sorted(current_brands, key=tier)[0]["trade"]
        notes = [sorted(current_brands, key=tier)[0]["authority"]]
    elif innovator_brands and not marketed(innovator) and still_marketed:
        display = innovator["trade"]
        notes = [innovator["authority"], "discontinued", "generic still approved"]
    elif not still_marketed:
        display = innovator["trade"] if innovator_brands else chosen["trade"]
        notes = [innovator["authority"] if innovator_brands else chosen["authority"], "discontinued"]
    if copack and "copackaged" not in notes:
        notes.append("copackaged")
    if chosen["n_ings"] > 2 and not any(note.startswith("generic") for note in notes):
        notes.append(f"{chosen['n_ings']} ingredients")
    return f"{display} ({', '.join(notes)})"


def match_pair(drug_a: str, drug_b: str, products: Iterable[dict]) -> List[dict]:
    keys_a = name_keys(drug_a)
    keys_b = name_keys(drug_b)
    hits = []
    for product in products:
        ingredients = product["ingredients"]
        if keys_a & ingredients and keys_b & ingredients:
            hits.append(product)
    return hits


def flag_for(drug_a: str, drug_b: str, hits: List[dict]) -> Tuple[str, str]:
    if hits:
        return "yes", product_label(hits)
    keys = name_keys(drug_a) | name_keys(drug_b)
    if keys & AMBIGUOUS or normalize(drug_a) in AMBIGUOUS or normalize(drug_b) in AMBIGUOUS:
        return "unknown", ""
    return "no", ""


COLUMN_SPECS = [
    (FLAG, "Approved combination product", "cat"),
    (NAME, "Combination product name", "text"),
]


def update_html_columns(html_path: Path, rows: List[dict], specs: List[Tuple[str, str, str]]) -> None:
    """Add (key, label, kind) columns to the master HTML payload from the matching master rows."""
    html = html_path.read_text(encoding="utf-8")
    match = re.search(
        r'(<script id="payload" type="application/json">)(.*?)(</script>)',
        html,
        re.S,
    )
    if not match:
        raise RuntimeError(f"Could not locate payload script in {html_path}")
    payload = json.loads(match.group(2))
    columns = payload["columns"]
    existing = {column["key"] for column in columns}
    for key, label, kind in specs:
        if key not in existing:
            columns.append({"key": key, "label": label, "kind": kind})
    by_key: Dict[Tuple[str, str, str], dict] = {}
    for row in rows:
        by_key[(row["condition_id"], row["drug_a_id"], row["drug_b_id"])] = row
    if len(payload["rows"]) != len(rows):
        raise RuntimeError("HTML row count does not match the master CSV")
    for payload_row in payload["rows"]:
        source = by_key[(payload_row["condition_id"], payload_row["drug_a_id"], payload_row["drug_b_id"])]
        for key, _label, _kind in specs:
            payload_row[key] = source[key]
    new_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))  # pragma: allowlist secret
    html_path.write_text(html[: match.start(2)] + new_json + html[match.end(2) :], encoding="utf-8")


def load_master(csv_path: Path, specs: List[Tuple[str, str, str]]) -> Tuple[List[str], List[dict]]:
    """Read the master CSV and make sure every spec column exists in the header."""
    with csv_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    for column, _label, _kind in specs:
        if column not in fieldnames:
            fieldnames.append(column)
    return fieldnames, rows


def save_master(
    csv_path: Path,
    html_path: Path,
    fieldnames: List[str],
    rows: List[dict],
    specs: List[Tuple[str, str, str]],
) -> None:
    """Write the master CSV and mirror the spec columns into the master HTML payload."""
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    if html_path.exists():
        update_html_columns(html_path, rows, specs)


def update_html(html_path: Path, rows: List[dict]) -> None:
    update_html_columns(html_path, rows, COLUMN_SPECS)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--master-csv",
        type=Path,
        default=Path("/workspace/private/novel_candidates_master.csv"),
    )
    parser.add_argument(
        "--master-html",
        type=Path,
        default=Path("/workspace/private/master_table_view.html"),
    )
    parser.add_argument(
        "--orange-book",
        type=Path,
        default=Path("/tmp/combo_sources/products.txt"),
    )
    args = parser.parse_args()

    products = load_orange_book(args.orange_book)
    with args.master_csv.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    for column in (FLAG, NAME):
        if column not in fieldnames:
            fieldnames.append(column)
    counts = {"yes": 0, "no": 0, "unknown": 0}
    for row in rows:
        flag, label = flag_for(row["drug_a"], row["drug_b"], match_pair(row["drug_a"], row["drug_b"], products))
        row[FLAG] = flag
        row[NAME] = label
        counts[flag] += 1
    with args.master_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    if args.master_html.exists():
        update_html(args.master_html, rows)
    print(f"rows={len(rows)} yes={counts['yes']} no={counts['no']} unknown={counts['unknown']}")


if __name__ == "__main__":
    main()
