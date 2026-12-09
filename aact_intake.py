"""Import an AACT pipe-delimited snapshot without database credentials.
The input directory must contain the official extracted flat files.
Output is a queue of trial-level leads, not reviewed efficacy or approval evidence.
"""
import argparse,csv,json,hashlib,datetime,re
from collections import defaultdict
from pathlib import Path
from registry_intake import screen,table,ingredients

def rows(root,name,required):
    with (root/(name+".txt")).open(encoding="utf-8-sig",newline="") as f:
        r=csv.DictReader(f,delimiter="|")
        if not set(required)<=set(r.fieldnames or []):
            raise ValueError("Unexpected AACT schema: "+name)
        yield from r

def enum(s):
    return re.sub(r"[^A-Z0-9]+","",s.upper())

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1048576),b""):h.update(chunk)
    return h.hexdigest()

def load(root):
    studies={}
    for s in rows(root,"studies",["nct_id","study_type","overall_status","phase","enrollment","results_first_posted_date"]):
        phase=enum(s["phase"])
        if enum(s["study_type"])!="INTERVENTIONAL" or enum(s["overall_status"])!="COMPLETED":continue
        if not ("PHASE2" in phase or "PHASE3" in phase):continue
        studies[s["nct_id"]]=s
    countries=defaultdict(set)
    for r in rows(root,"countries",["nct_id","name","removed"]):
        if r["nct_id"] in studies and r["removed"].lower() in ("f","false","0"):
            if r["name"]:countries[r["nct_id"]].add(r["name"])
    eligible={k for k,v in countries.items() if v-{"United States"}}
    conditions=defaultdict(set)
    for r in rows(root,"conditions",["nct_id","name"]):
        if r["nct_id"] in eligible and r["name"]:conditions[r["nct_id"]].add(r["name"])
    interventions={}
    for r in rows(root,"interventions",["id","nct_id","intervention_type","name"]):
        if r["nct_id"] in eligible and enum(r["intervention_type"])=="DRUG" and r["name"]:
            interventions[r["id"]]=r
    aliases=defaultdict(set)
    for r in rows(root,"intervention_other_names",["intervention_id","name"]):
        if r["intervention_id"] in interventions and r["name"]:aliases[r["intervention_id"]].add(r["name"])
    for iid,r in interventions.items():
        nct=r["nct_id"];s=studies[nct];phase=enum(s["phase"])
        phases=[p for p in ("PHASE1","PHASE2","PHASE3","PHASE4") if p in phase]
        yield {"hasResults":bool(s["results_first_posted_date"]),"protocolSection":{"identificationModule":{"nctId":nct},"designModule":{"studyType":"INTERVENTIONAL","phases":phases,"enrollmentInfo":{"count":int(s["enrollment"]) if s["enrollment"].isdigit() else None}},"statusModule":{"overallStatus":"COMPLETED"},"contactsLocationsModule":{"locations":[{"country":c} for c in sorted(countries[nct])]},"conditionsModule":{"conditions":sorted(conditions[nct])},"armsInterventionsModule":{"interventions":[{"type":"DRUG","name":r["name"],"otherNames":sorted(aliases[iid])}]}}}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",required=True,type=Path)
    p.add_argument("--orange-book-zip",required=True,type=Path)
    p.add_argument("--drugs-fda-zip",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    files=[a.snapshot/(n+".txt") for n in ("studies","countries","conditions","interventions","intervention_other_names")]+[a.orange_book_zip,a.drugs_fda_zip]
    manifest={"timestamp":datetime.datetime.now(datetime.timezone.utc).isoformat(),"source":"AACT / ClinicalTrials.gov","source_url":"https://aact.ctti-clinicaltrials.org/","inputs":{},"status":"incomplete","rows":0}
    seen=set()
    try:
        manifest["inputs"]={str(f):sha(f) for f in files}
        ob=ingredients(table(a.orange_book_zip.read_bytes(),"products.txt","~"),"Ingredient")
        fda=ingredients(table(a.drugs_fda_zip.read_bytes(),"Products.txt","\t"),"ActiveIngredient")
        if not ob or not fda:raise ValueError("Empty FDA indexes")
        with (a.out/"leads.jsonl.tmp").open("w") as f:
            for s in load(a.snapshot):
                for r in screen(s,ob,fda):
                    key=(r["nct"],r["drug"].casefold())
                    if key in seen:continue
                    seen.add(key);f.write(json.dumps(r)+"\n");manifest["rows"]+=1
        (a.out/"leads.jsonl.tmp").replace(a.out/"leads.jsonl")
        manifest["status"]="complete_snapshot_screen"
    except Exception as e:
        manifest["error"]=str(e);raise
    finally:
        (a.out/"manifest.json").write_text(json.dumps(manifest,indent=2))
if __name__=="__main__":main()
