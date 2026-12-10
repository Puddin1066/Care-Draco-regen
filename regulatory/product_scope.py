"""Define traceable drug/indication hypotheses without inferring clinical eligibility."""
import argparse
from collections import Counter
from datetime import date
import gzip
from hashlib import sha256
import json
from pathlib import Path
from .inventory import private_destination
from .protection_strategy import normalize, orange_book, SOURCE
from .screen_and_rank import read_jsonl

def key(r):
    return r["drug_id"], r["disease_id"]

def render(x):
    return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"))

def filehash(path):
    with path.open("rb") as f:
        h=sha256()
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
        return h.hexdigest()

def registry(paths, cutoff):
    out = {}
    for folder in paths:  # caller controls priority; pinned files, not live reads
        for item in json.loads((folder/"snapshot-manifest.json").read_text()):
            if not item.get("file") or date.fromisoformat(item["retrieved_at"][:10]) > cutoff:
                continue
            raw = (folder/item["file"]).read_bytes()
            if sha256(raw).hexdigest()!=item["sha256"]:
                raise ValueError("Registry snapshot hash mismatch")
            for study in json.loads(raw)["studies"]:
                p=study["protocolSection"]; nct=p["identificationModule"]["nctId"]
                if nct not in item["found"]:
                    raise ValueError("Undeclared study in snapshot")
                out[nct]=(p,item)
    return out

def trial_matches(pair, trials):
    name=normalize(pair.get("drug_name") or pair.get("anda_name_key") or "")
    indication=normalize(pair.get("disease_name") or "")
    matches=[]
    if not name:
        return matches
    for nct in sorted(set(pair.get("attributable_trial_ids",[])) & trials.keys()):
        p,meta=trials[nct]; am=p.get("armsInterventionsModule",{})
        actual={normalize(i) for i in p.get("conditionsModule",{}).get("conditions",[])}
        matched=[x for x in am.get("interventions",[]) if x.get("type")=="DRUG" and
                 name in {normalize(s) for s in [x.get("name",""),*x.get("otherNames",[])]}]
        if not matched:
            continue
        matches.append({"nct":nct,"use_name_status":"registry_exact" if indication in actual else "linked_not_exact",
            "registered_conditions":sorted(actual),
            "trial_age_sex_fields":{k:v for k,v in p.get("eligibilityModule",{}).items()
                                    if k in ("minimumAge","maximumAge","sex","healthyVolunteers")},
            "registered_drug_details":[{k:x[k] for k in ("name","description","armGroupLabels") if k in x}
                                        for x in matched],
            "source":"https://clinicaltrials.gov/study/"+nct,
            "snapshot_sha256":meta["sha256"],"retrieved_at":meta["retrieved_at"]})
    return matches

def scope(pair, products, foreign, trials, review):
    name=pair.get("anda_name_key") or pair.get("drug_name") or ""
    rows=products.get(normalize(name),[])
    # Group real products by formulation/route. Don't select a route from counts,
    # pick a strength, or substitute another jurisdiction's approval for FDA.
    groups={}
    for p in rows:
        if p["key"][0]!="A":
            continue
        row=groups.setdefault(p["form_route"],{"reference_keys":[],"strengths":set(),"any_not_discontinued":False})
        row["reference_keys"].append("-".join(p["key"]))
        row["strengths"].add(p["strength"])
        row["any_not_discontinued"] |= p["market_status_code"]!="DISCN"
    options=[dict(form_route=form,reference_keys=sorted(set(g["reference_keys"])),
                  strengths=sorted(g["strengths"]),any_not_discontinued=g["any_not_discontinued"])
             for form,g in sorted(groups.items())]
    reg=trial_matches(pair,trials)
    foreign_product=foreign.get(tuple(pair.get("source_product_key",[])))
    if foreign_product:
        product_state="exact_foreign_reference_us_bridge_unverified"
    elif len(options)==1:
        product_state="single_us_generic_form_route_reference"
    elif options:
        product_state="multiple_us_generic_forms_no_selection"
    else:
        product_state="missing_reference_product"
    ids=sorted(set(pair.get("attributable_trial_ids",[])))
    use=pair.get("disease_name") or pair["disease_id"]
    use_state=("registry_exact_use_and_drug_review_arms" if any(
        m["use_name_status"]=="registry_exact" for m in reg) else
        "trial_link_no_verified_exact_match" if ids else "ontology_association_only")
    curated=review.get("protection_scope")
    # Checked product reference is not proof of equivalence to the tested regimen.
    return {"candidate_key":list(key(pair)), "cohort":pair.get("cohort","us_anda_repurposing"),
            "ingredient_lookup":name or None,"proposed_use":use,"use_source":pair.get("source") or pair.get("regimen_source"),
            "use_state":use_state,"product_state":product_state,
            "us_generic_options":options,"foreign_reference":foreign_product,
            "evidence_tier":"association_only" if not ids else "trial_link_requires_review",
            "registry_support":reg,"linked_trial_ids":ids,
            "curated_review_scope":curated,"exact_regimen_verified":False,
            "eligible_for_claim_or_development":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("pairs","orange-book","foreign-controls","out"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--as-of",type=date.fromisoformat,required=True)
    p.add_argument("--registry",type=Path,action="append",default=[])
    p.add_argument("--reviews",type=Path)
    a=p.parse_args()
    out=private_destination(a.out); out.mkdir(mode=0o700,parents=True,exist_ok=False)
    products,orange=orange_book(a.orange_book,a.as_of)
    controls={}
    for x in json.loads(a.foreign_controls.read_text()):
        product=x["product"]
        lab=x.get("label_adjudication") or {}
        if not lab.get("label_url") or date.fromisoformat(lab["verified_on"])>a.as_of:
            continue
        controls[(product["source"],str(product["id"]))]={
            "id":product["id"],"source":product["source"],"name":product["name"],
            "ingredients":product["ingredients"],"form":product.get("form"),"route":product.get("route"),
            "market_status":product.get("market_status"),"configuration":lab.get("configuration"),
            "label_url":lab["label_url"],"verified_on":lab["verified_on"],"provenance":product.get("provenance"),
            "label_details":{k:product[k] for k in ("verified_label_presentations","label_scope_source","confirmed_label_use") if k in product}}
    registry_index=registry(a.registry,a.as_of)
    reviews={key(x):x for x in read_jsonl(a.reviews)} if a.reviews else {}
    counts=Counter(); seen=set()
    # Stable gzip header for hash reproducibility across executions.
    path=out/"CARE-product-and-use-all.jsonl.gz"
    with path.open("wb") as raw,gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0) as f:
        for x in read_jsonl(a.pairs):
            k=key(x)
            if k in seen: raise ValueError("Duplicate candidate")
            seen.add(k)
            row=scope(x,products,controls,registry_index,reviews.get(k,{}))
            counts[row["product_state"]]+=1; counts[row["use_state"]]+=1
            f.write((render(row)+"\n").encode())
    manifest={"as_of":a.as_of.isoformat(),"pairs":len(seen),"registry_records":len(registry_index),
        "counts":dict(counts),"output_sha256":filehash(path),"orange_book":{"url":SOURCE,"sha256":orange},
        "pairs_sha256":filehash(a.pairs),"foreign_controls_sha256":filehash(a.foreign_controls),
        "reviews_sha256":filehash(a.reviews) if a.reviews else None,
        "registry_manifests_sha256":[filehash(f/"snapshot-manifest.json") for f in a.registry]}
    (out/"CARE-product-and-use-manifest.json").write_text(render(manifest)+"\n")
    print(render(manifest))

if __name__=="__main__":
    main()
