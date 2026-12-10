"""Link source-reviewed foreign product/regimen trial evidence to the common CARE screen."""
import argparse
from datetime import date
import re
import json
from pathlib import Path
from .inventory import private_destination, write_jsonl
from .screen_and_rank import read_jsonl


def bridge(products, links):
    index={(r["product"]["source"],r["product"]["id"]):r for r in products}
    for link in links:
        k=(link["source"],link["product_id"])
        row=index[k]
        iso=date.fromisoformat(link["verified_on"])
        ncts=link["attributable_trial_ids"]
        if (not isinstance(ncts,list) or not ncts or any(not re.fullmatch(r"NCT\d{8}",n) for n in ncts)
                or not link["regimen_source"].startswith("https://") or not link["indication_id"]):
            raise ValueError("Invalid exact-indication trial linkage")
        label=row.get("label_adjudication") or {}
        shape=label.get("configuration")
        if shape not in {"single","fixed_multi_active"}:
            raise ValueError("Review the actual labeled configuration before linking clinical trials")
        ingredient_count=len(row["ingredient_key"])
        if (shape=="single" and ingredient_count!=1) or (shape=="fixed_multi_active" and ingredient_count<2):
            raise ValueError("Label configuration conflicts with matched ingredient count")
        yield {"drug_id":":".join(k),"disease_id":link["indication_id"],"attributable_trial_ids":sorted(set(ncts)),
               "source_product_key":list(k), "configuration":shape, "cohort":
               "foreign_single" if shape=="single" else "foreign_finished_combination",
               "product_provenance":row["product"]["provenance"],"regimen_source":link["regimen_source"],
               "verified_on":iso.isoformat()}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("products","links","out"):
        p.add_argument("--"+key,type=Path,required=True)
    a=p.parse_args()
    out=private_destination(a.out)
    if out.exists(): raise ValueError("Expected a new output file")
    print(write_jsonl(out,bridge(read_jsonl(a.products),read_jsonl(a.links))))


if __name__=="__main__": main()
