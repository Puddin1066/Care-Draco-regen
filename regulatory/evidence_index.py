"""Join standalone Orange Book ANDA records to RePairDB evidence leads, not efficacy."""
import argparse
import collections
import csv
import hashlib
import json
import lzma
from pathlib import Path

from .inventory import norm, private_destination

CSV_SHA = "b1f3b192ba3ef1469a9030c8e509bace726e98580385e41661cbf29b1a87a645"
DOI = "https://doi.org/10.17632/8wjx8yb55n.1"


def standalone_anda(records):
    found = collections.defaultdict(list)
    for r in records:
        if (r["source"] == "orange" and r["approval_type"] == "A" and
                r["source_status"] in ("RX", "OTC") and len(r["ingredients"]) == 1):
            name = norm(r["ingredients"][0]["name"])
            if name:
                found[name].append({"reference": r["product_locator"], "form_route": r["form_route_raw"],
                                    "strength": r["strength_raw"], "provenance": r["provenance"]})
    return found


def review_aliases(records):
    out = {}
    for r in records:
        k, v = norm(r["trial_name"]), norm(r["anda_name"])
        if (not k or not v or k in out or not r["source"].startswith("https://") or
                not r["verified_on"] or r["mapping_scope"] != "ingredient_identity_only"):
            raise ValueError("Invalid or duplicate sourced identity map")
        out[k] = {**r, "anda_name":v}
    return out


def lead(row, generics, aliases=None):
    ingredient_key = norm(row["drug_name"])
    alias = (aliases or {}).get(ingredient_key) if ingredient_key not in generics else None
    if alias:
        ingredient_key = alias["anda_name"]
    matches = generics.get(ingredient_key)
    if not matches:
        return None
    ncts = sorted(set(v.strip() for v in row["nct_ids_attributable"].split(";") if v.strip()))
    flags = {
        "repaired_any_approved_flag": row["is_approved"].casefold() in ("true", "1"),
        "reported_results_count_any_arm": int(row["n_results_reported"] or 0),
        "attributable_negative_or_safety_count": int(row["n_stop_negative_or_safety"] or 0),
    }
    return {"drug_id":row["drug_id"], "drug_name":row["drug_name"], "disease_id":row["disease_id"],
            "disease_name":row["disease_name"], "attributable_trial_ids":ncts, "prior_flags":flags,
            "status":"outcome_review_required" if ncts else "no_attributable_trial_id",
            "efficacy_status":"unadjudicated", "us_indication_status":"unadjudicated",
            "source": DOI, "anda_name_key":ingredient_key, "anda_product_match_count":len(matches),
            "ingredient_identity_alias":alias, "formulation_equivalence":"unadjudicated"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inventory", type=Path, required=True)
    p.add_argument("--repairdb", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True, help="New private JSONL file")
    p.add_argument("--anda-index", type=Path, required=True, help="New private JSON product-reference index")
    p.add_argument("--aliases", type=Path, help="Source-reviewed ingredient names, not equivalence mappings")
    args = p.parse_args()
    alias_bytes = args.aliases.read_bytes() if args.aliases else b"[]"
    aliases = review_aliases(json.loads(alias_bytes))
    if args.repairdb.suffix != ".xz":
        raise ValueError("Expected the vendored XZ reference")
    with lzma.open(args.repairdb, "rb") as f:
        calculated = hashlib.file_digest(f, "sha256").hexdigest()
    if calculated != CSV_SHA:
        raise ValueError("RePairDB decompressed checksum mismatch")
    with args.inventory.open() as f:
        generics = standalone_anda(json.loads(line) for line in f)
    counts = collections.Counter()
    out = private_destination(args.out)
    index_path = private_destination(args.anda_index)
    if out == index_path or out.exists() or index_path.exists():
        raise ValueError("Use distinct new private output paths")
    with index_path.open("x") as f:
        json.dump(generics, f, sort_keys=True)
    with lzma.open(args.repairdb, "rt", encoding="utf-8-sig", newline="") as f, out.open("x") as to:
        for row in csv.DictReader(f):
            counts["source_pairs"] += 1
            result = lead(row, generics, aliases)
            if result is None:
                continue
            counts["name_joined_pairs"] += 1
            if result["ingredient_identity_alias"]:
                counts["alias_only_joined_pairs"] += 1
            result["alias_sha256"] = hashlib.sha256(alias_bytes).hexdigest()
            counts[result["status"]] += 1
            result["repairdb_csv_sha256"] = calculated
            to.write(json.dumps(result, sort_keys=True) + "\n")
    print(json.dumps({"unique_standalone_anda_name_keys":len(generics), **counts},sort_keys=True))


if __name__ == "__main__":
    main()
