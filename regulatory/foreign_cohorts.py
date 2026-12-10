"""Generate real foreign product queues, without inferring United States approval gaps."""
import argparse
import collections
import csv
import hashlib
import io
import itertools
import re
import json
from pathlib import Path

from .inventory import ingredient_key, norm, private_destination, write_jsonl

BDPM = "https://base-donnees-publique.medicaments.gouv.fr/download/file/"
EMA = "https://www.ema.europa.eu/en/documents/report/medicines-output-medicines_json-report_en.json"

ARTICLE57 = "https://www.ema.europa.eu/en/documents/other/article-57-product-data_en.xlsx"


def load_article57(path):
    from openpyxl import load_workbook

    with path.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = enumerate(book["Art57 product data"].iter_rows(max_col=4, values_only=True), 1)
        snapshot = revision = None
        for _, cells in itertools.islice(rows, 50):
            name, active, route, country = (str(x or "").strip() for x in cells)
            if name.startswith("Data as present in the Article 57 database on "):
                snapshot = re.search(r"\d{2}/\d{2}/\d{4}", name)
            elif name.startswith("EMA/"):
                revision = name
            if name.startswith("Product name") and active.startswith("Active substance") and route == "Route of administration" and country == "Product authorisation country":
                break
        else:
            raise ValueError("Article 57 header not found; verify source schema")
        if not snapshot or not revision or "different pharmaceutical products" not in active:
            raise ValueError("Article 57 revision/date or pharmaceutical-product delimiter missing")
        dd, mm, yyyy = snapshot.group().split("/")
        provenance = {"url": ARTICLE57, "sha256": sha, "publisher_date": f"{yyyy}-{mm}-{dd}",
                      "revision": revision, "verification_status": "official_workbook_row"}
        for row, cells in rows:
            name, raw, route, country = (str(x or "").strip() for x in cells)
            if not any((name, raw, route, country)):
                continue
            # Pipe separates pharmaceutical products; commas also occur in a single
            # substance name. Keep the original whole expression for label review.
            shape = "multi_product_expression" if "|" in raw else "ambiguous_comma_expression" if "," in raw else "single_expression" if raw else "missing"
            has_locator = bool(name and country)
            yield {"source": "ema_article57", "id": f"{sha[:16]}:{row}", "name": name,
                   "country": country, "source_row": row, "source_active_text": raw,
                   "active_expression_kind": shape, "route": route,
                   "source_locator_complete": has_locator,
                   "ingredients": [{"name": raw}] if shape == "single_expression" and has_locator else [],
                   "market_status": "authorised_actual_marketing_unknown", "provenance": provenance}
    finally:
        book.close()


def load_fr(path):
    files = {}
    def table(stem):
        filename = stem + ".txt"
        b = (path / filename).read_bytes()
        try:
            text = b.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = b.decode("cp1252")
        files[stem] = {"url":BDPM+stem+"_bdpm.txt","sha256":hashlib.sha256(b).hexdigest()}
        return csv.reader(io.StringIO(text),delimiter="\t",quoting=csv.QUOTE_NONE)
    ingredients = collections.defaultdict(list)
    for r in table("CIS_COMPO"):
        if r[6] == "SA":  # FT entries describe equivalent expression, not additional actives.
            ingredients[r[0]].append({"name":r[3],"product_component":r[1],
                                     "strength":r[4],"unit":r[5],"source_active_id":r[2]})
    prep = collections.defaultdict(list)
    for r in table("CIS_CIP"):
        prep[r[0]].append({"presentation":r[2],"status":r[3],"marketing_status":r[4],"cip13":r[6]})
    for r in table("CIS"):
        if r[4]=="Autorisation active" and r[6]=="Commercialisée":
            yield {"source":"fr_bdpm","id":r[0],"name":r[1],"ingredients":ingredients[r[0]],
                   "form":r[2],"route":r[3],"market_status":"marketed",
                   "presentations":prep[r[0]],"provenance":files.copy()}


def load_ema(path):
    b=path.read_bytes()
    d=json.loads(b)
    sha=hashlib.sha256(b).hexdigest()
    for r in d["data"]:
        if r.get("category")!="Human" or r.get("medicine_status")!="Authorised":
            continue
        raw=r.get("active_substance") or ""
        # EMA central's semicolon separates listed substances, not proof of co-formulation.
        # Reject pipes rather than merging presentations or products.
        ingredients=[{"name":s.strip()} for s in raw.split(";") if s.strip()] if "|" not in raw else []
        if r.get("ema_product_number"):
            yield {"source":"ema_central","id":r["ema_product_number"],"name":r["name_of_medicine"],
                   "ingredients":ingredients,"market_status":"authorised_actual_marketing_unknown",
                   "provenance":{"url":EMA,"sha256":sha,
                                 "publisher_timestamp":d["meta"]["timestamp"]},"source_active_text":raw}


def load_labels(path):
    labels = {}
    for r in json.loads(path.read_text()):
        k = (r["source"], r["id"])
        if k in labels or not r["label_url"].startswith("https://") or not r["verified_on"]:
            raise ValueError("Label record is duplicated or missing provenance")
        if r["configuration"] not in {"fixed_multi_active","copack","single"}:
            raise ValueError("Unknown product configuration")
        labels[k]=r
    return labels


def us_index(us, aliases):
    out = collections.defaultdict(list)
    standalone = set()
    for p in us:
        key = ingredient_key(p,aliases)
        if key:
            out[key].append({"source":p["source"],**p["product_locator"],
                             "status":p.get("source_status"),"application_original_approval_dates":p.get("application_original_approval_dates",[])})
            if len(key)==1:
                standalone.add(key[0])
    return out,standalone


def screen(product, index, standalone, aliases, labels):
    key=ingredient_key(product,aliases)
    label = labels.get((product["source"], product["id"]))
    matched = index.get(key, [])
    shape = label["configuration"] if label else "unknown"
    if product.get("source_locator_complete") is False:
        state = "hold_incomplete_source_product_locator"
    elif shape == "copack":
        state = "exclude_copack_from_fixed_combination_lane"
    elif not key:
        state = "hold_missing_or_ambiguous_active_identifier"
    elif shape == "fixed_multi_active" and len(key)<2:
        state = "hold_label_inventory_disagreement"
    elif len(key)>1 and shape!="fixed_multi_active":
        state = "hold_finished_configuration_not_verified"
    elif matched:
        state = "hold_us_ingredient_set_history_review"
    else:
        state = "hold_no_us_name_match_not_verified_gap"
    return {"product":product,"screen_state":state,"ingredient_key":key,"label_adjudication":label,
            "fda_records_with_same_ingredient_key":matched,"fda_standalone_component_name_matches":
            sorted(set(key)&standalone),"eligible":False,"clinical_effect":"not_adjudicated"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("inventory","fr","ema","labels","out"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--date",type=str,required=True)
    p.add_argument("--aliases",type=Path)
    p.add_argument("--article57",type=Path,help="Optional official EMA Article 57 XLSX (requires openpyxl)")
    a=p.parse_args()
    aliases={}
    if a.aliases:
        for r in json.loads(a.aliases.read_text()):
            if not r["source"].startswith("https://") or not r["verified_on"] or r["scope"]!="ingredient_identity_only":
                raise ValueError("Alias requires source/date and ingredient-only scope")
            k,v=norm(r["alias"]),norm(r["canonical"])
            if k in aliases or not k or not v: raise ValueError("Empty or duplicate alias")
            aliases[k]=v
    us=[]; foreign=[]
    with a.inventory.open() as f:
        for line in f:
            r=json.loads(line)
            if r["source"] in ("orange","drugsatfda"):
                us.append(r)
            elif r["source"]=="hc":
                foreign.append({"source":"hc","id":r["product_locator"]["drug_code"],"name":r["name"],
                                "ingredients":r["ingredients"],"route":r["routes"],"form":r["forms"],
                                "market_status":"marketed_archive","provenance":r["provenance"]})
    foreign.extend(load_fr(a.fr))
    foreign.extend(load_ema(a.ema))
    labels=load_labels(a.labels)
    ix, standalone=us_index(us,aliases)
    out=private_destination(a.out);out.mkdir(mode=0o700,parents=True,exist_ok=False)
    counts=collections.Counter()
    article57_country_counts=collections.Counter()
    article57_expression_counts=collections.Counter()
    def records():
        article57 = load_article57(a.article57) if a.article57 else ()
        for prod in itertools.chain(foreign, article57):
            row=screen(prod,ix,standalone,aliases,labels)
            if prod["source"] == "ema_article57":
                article57_country_counts[prod["country"]] += 1
                article57_expression_counts[prod["active_expression_kind"]] += 1
                # Avoid duplicating the full U.S. application history for every
                # country/brand row. The shared ingredient key can rejoin it.
                row["fda_same_ingredient_record_count"] = len(row.pop("fda_records_with_same_ingredient_key"))
            row["extraction_date"]=a.date
            counts[(prod["source"],row["screen_state"])]+=1
            yield row
    n=write_jsonl(out/"foreign-queue.jsonl",records())
    d={"total_product_records":n,"by_source_and_state":{"|".join(k):v for k,v in counts.items()},
       "label_controls":len(labels),"rankable":0,
       "article57_country_counts":dict(article57_country_counts),
       "article57_expression_counts":dict(article57_expression_counts)}
    (out/"counts.json").write_text(json.dumps(d,sort_keys=True,indent=2)+"\n")
    print(json.dumps(d,sort_keys=True))


if __name__=="__main__": main()
