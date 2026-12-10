"""Build a source-traceable Canada/FDA product inventory and private review queue."""
import argparse
import collections
import csv
import hashlib
import io
import itertools
import json
import re
import unicodedata
from pathlib import Path
from zipfile import ZipFile

HC = "https://www.canada.ca/content/dam/hc-sc/documents/services/drug-product-database/"
SOURCES = {
    "hc": HC + "allfiles.zip",
    "hc_ap": HC + "allfiles_ap.zip",
    "hc_dr": HC + "allfiles_dr.zip",
    "hc_ia": HC + "allfiles_ia.zip",
    "orange": "https://www.fda.gov/media/76860/download?attachment=",
    "drugsatfda": "https://www.fda.gov/media/89850/download?attachment",
}
GATES = ("product_and_us_history_verified", "human_efficacy", "human_safety",
         "pk_and_exposure", "formulation_and_cmc", "toxicology",
         "evidence_access_and_ind", "patents_and_fto", "commercial_and_capital")


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def rows(z, name, header=False, delimiter=","):
    members = [m for m in z.namelist() if m.rsplit("/", 1)[-1].lower() == name.lower()]
    if len(members) != 1:
        raise ValueError(f"Expected one {name}: {members}")
    with z.open(members[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", errors="surrogateescape", newline="") as f:
        reader = (csv.DictReader if header else csv.reader)(f, delimiter=delimiter)
        yield from reader


def hc_inventory(z, source):
    suffix = source.removeprefix("hc")
    ingredients = collections.defaultdict(list)
    forms, routes, history = (collections.defaultdict(list) for _ in range(3))
    for row in rows(z, f"ingred{suffix}.txt"):
        ingredients[row[0]].append({"name": row[2], "ingredient_code": row[1], "strength": row[4], "unit": row[5]})
    for member, target, idx in (("form", forms, 2), ("route", routes, 2)):
        for row in rows(z, f"{member}{suffix}.txt"):
            target[row[0]].append(row[idx])
    for row in rows(z, f"status{suffix}.txt"):
        history[row[0]].append({"status": row[2], "date": row[3], "current_flag": row[1]})
    for row in rows(z, f"drug{suffix}.txt"):
        code, _, cls, din, name, _, _, _, count, *_ = row
        if cls != "Human":
            continue
        active = ingredients[code]
        yield {"source": source, "product_locator": {"drug_code": code, "din": din}, "name": name,
               "ingredients": active, "expected_count": int(count) if count.isdigit() else None, "forms": forms[code],
               "routes": routes[code], "status_history": history[code],
               "coverage_segment": {"hc":"marketed","hc_ap":"approved","hc_dr":"dormant","hc_ia":"cancelled"}[source]}


def us_inventory(z, source):
    marketing, approval, kinds = collections.defaultdict(set), collections.defaultdict(set), {}
    if source == "drugsatfda":
        lookup = {r["MarketingStatusID"]: r["MarketingStatusDescription"]
                  for r in rows(z, "MarketingStatus_Lookup.txt", True, "\t")}
        for r in rows(z, "MarketingStatus.txt", True, "\t"):
            marketing[(r["ApplNo"], r["ProductNo"])].add(lookup[r["MarketingStatusID"]])
        for r in rows(z, "Submissions.txt", True, "\t"):
            if r["SubmissionType"] == "ORIG" and r["SubmissionStatus"] == "AP":
                approval[r["ApplNo"]].add(r["SubmissionStatusDate"])
        kinds = {r["ApplNo"]: r["ApplType"] for r in rows(z, "Applications.txt", True, "\t")}
    for row in rows(z, "products.txt", header=True, delimiter="~" if source == "orange" else "\t"):
        if source == "orange":
            ing, name, status, route, strength = (row[x] for x in ("Ingredient","Trade_Name","Type","DF;Route","Strength"))
            application, product, kind = (row[x] for x in ("Appl_No","Product_No","Appl_Type"))
        else:
            ing, name, route, strength = (row[x] for x in ("ActiveIngredient","DrugName","Form","Strength"))
            application, product = row["ApplNo"], row["ProductNo"]
            status, kind = sorted(marketing[(application, product)]), kinds.get(application)
        yield {"source": source, "product_locator":{"application": application, "product": product}, "name":name,
               "ingredients":[{"name":i.strip()} for i in ing.split(";") if i.strip()], "form_route_raw":route,
               "strength_raw":strength, "approval_type":kind, "source_status":status,
               "application_original_approval_dates":sorted(approval[application])}


def ingredient_key(row, aliases):
    names = [norm(i["name"]) for i in row["ingredients"] if norm(i["name"])]
    return tuple(sorted(set(aliases.get(i,i) for i in names)))


def compare(canada, us, aliases, covered):
    index, components = collections.defaultdict(list), collections.defaultdict(set)
    for row in us:
        key = ingredient_key(row, aliases)
        if key:
            index[key].append(row)
            for component in key:
                components[component].add(row["source"])
    for row in canada:
        if row["coverage_segment"] not in ("marketed","approved"):
            continue
        key = ingredient_key(row, aliases)
        if not key or len(key) != row["expected_count"]:
            yield {"canada": row["product_locator"], "status":"ingredient_count_or_identity_review", "gates":{g:"not_evaluated" for g in GATES}}
            continue
        matches = index.get(key, [])
        yield {"canada": row["product_locator"], "name":row["name"], "ingredient_key":key,
               "cohort_hint":"foreign_multi_active_needs_formulation_review" if len(key)>1 else "foreign_single",
               "status":"us_ingredient_set_record_found" if matches else "no_lexical_match_in_loaded_sources",
               "us_matches":[{"source": m["source"], **m["product_locator"]} for m in matches],
               "component_us_sources":{i:sorted(components[i]) for i in key},
               "us_sources_loaded": covered, "gates":{g:"not_evaluated" for g in GATES},
               "phase_ii_ready":False, "fda_authorization":"not_assessed"}


def write_jsonl(path, records):
    count = 0
    with path.open("w", encoding="utf-8") as f:
        for row in records:
            f.write(json.dumps(row, sort_keys=True) + "\n")
            count += 1
    return count


def private_destination(path):
    resolved = path.resolve()
    if any((p / ".git").is_file() or (p / ".git" / "HEAD").is_file() for p in (resolved, *resolved.parents)):
        raise ValueError("Write candidate outputs outside all Git checkouts")
    return resolved


def run(args):
    args.out = private_destination(args.out)
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    inventory, manifest = {}, {}
    aliases = {}
    if args.aliases:
        raw = args.aliases.read_bytes()
        for row in json.loads(raw):
            if not row["source"] or not row["verified_on"]:
                raise ValueError("Alias needs a source and verification date")
            key, value = norm(row["synonym"]), norm(row["canonical"])
            if not key or not value or (key in aliases and aliases[key] != value):
                raise ValueError("Empty or conflicting alias")
            aliases[key] = value
        manifest["curated_aliases"] = {"sha256": hashlib.sha256(raw).hexdigest(), "rows": len(aliases)}
    for source, url in SOURCES.items():
        path = args.snapshots / f"{source}.zip"
        if not path.exists():
            manifest[source] = {"url": url, "verification":"not_acquired"}
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        with ZipFile(path) as z:
            parsed = list((hc_inventory if source.startswith("hc") else us_inventory)(z, source))
        for row in parsed:
            row["provenance"] = {"url":url, "snapshot_sha256": digest, "extraction_date":args.date,
                                 "verification":"parsed_official_extract_not_independently_adjudicated"}
        inventory[source] = parsed
        manifest[source] = {"url":url,"sha256":digest,"bytes":path.stat().st_size,"rows":len(parsed),
                            "extraction_date":args.date,"verification":"parsed"}
    if not inventory.get("hc") or not inventory.get("orange"):
        raise ValueError("Marketed DPD and Orange Book are required for this pilot")
    ca = list(itertools.chain.from_iterable(v for s,v in inventory.items() if s.startswith("hc")))
    us = list(itertools.chain.from_iterable(v for s,v in inventory.items() if not s.startswith("hc")))
    records = list(compare(ca, us, aliases, sorted(s for s in inventory if not s.startswith("hc"))))
    summary = {"sources":manifest, "review_queue_by_status":dict(collections.Counter(r["status"] for r in records)),
               "cohort_by_status": {"|".join(k):v for k,v in collections.Counter(
                   (r.get("cohort_hint","unclassified"),r["status"]) for r in records).items()},
               "phase_ii_qualified":0,
               "limitations":["Lexical match only unless a sourced alias is supplied.",
                              "No match is not proof of absent U.S. approval or same formulation.",
                              "Multi-active source records can be co-packs, kits, or other non-fixed-dose products.",
                              "No patent, human efficacy, commercial or IND determination made.",
                              "Generic new-indication screening is not implemented in this slice."]}
    write_jsonl(args.out / "inventory.jsonl", itertools.chain(ca,us))
    write_jsonl(args.out / "review_queue.jsonl", records)
    (args.out / "manifest.json").write_text(json.dumps(summary, sort_keys=True, indent=2)+"\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshots",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True,help="New directory outside a public checkout")
    parser.add_argument("--date",required=True,help="UTC date of row extraction (YYYY-MM-DD)")
    parser.add_argument("--aliases",type=Path,help="Optional provenance-annotated synonym JSON array")
    args = parser.parse_args()
    from datetime import date
    date.fromisoformat(args.date)
    print(json.dumps(run(args), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
