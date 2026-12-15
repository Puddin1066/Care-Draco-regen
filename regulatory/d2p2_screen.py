"""AACT discovery only. No registry record proves FDA direct Phase II clearance."""
import csv, datetime as dt, io, json, re, urllib.request, zipfile
from pathlib import Path
import duckdb
OUT=Path("d2p2-output"); OUT.mkdir(exist_ok=True)
URL="https://huggingface.co/datasets/Nason/clinicaltrials-database/resolve/main/clinicaltrials.duckdb"
def norm(s):
    return re.sub(r"\s+"," ",s.strip().lower())
def main():
    # Historical ANDA approval is a conservative proxy for generic availability.
    # Use the official bulk ZIP directly, with a dated archival fallback.
    urls=["https://www.accessdata.fda.gov/drugsatfda_docs/ob/eobzip.zip",
          "https://zenodo.org/records/18701150/files/EOBZIP_2026_01.zip?download=1"]
    errors=[]
    for oburl in urls:
        try:
            req=urllib.request.Request(oburl,headers={"User-Agent":"Mozilla/5.0"})
            raw=urllib.request.urlopen(req,timeout=120).read()
            if not zipfile.is_zipfile(io.BytesIO(raw)): raise ValueError("Not a ZIP")
            break
        except Exception as e:
            errors.append(str(e))
    else: raise RuntimeError("Orange Book retrieval failed: "+"; ".join(errors))
    z=zipfile.ZipFile(io.BytesIO(raw))
    name=next(x for x in z.namelist() if x.lower().endswith("products.txt"))
    approvals={}; aliases={}
    for row in csv.DictReader(io.StringIO(z.read(name).decode("latin1")),delimiter="~"):
        r={k.lower().replace(" ","_"):v for k,v in row.items()}
        parts=tuple(sorted(norm(x) for x in r["ingredient"].split(";")))
        for key in (norm(r["ingredient"]),norm(r["trade_name"])):
            aliases.setdefault(key,set()).add(parts)
        if r["appl_type"]!="A" or len(parts)!=1: continue
        d=r["approval_date"]
        try: date=dt.date(1982,1,1) if "prior to" in d.lower() else dt.datetime.strptime(d,"%b %d, %Y").date()
        except ValueError: continue
        approvals[parts[0]]=min(date,approvals.get(parts[0],date))
    con=duckdb.connect(); con.execute("INSTALL httpfs; LOAD httpfs")
    con.execute("ATTACH '"+URL+"' AS ct (READ_ONLY)")
    con.execute("CREATE TABLE aliases(name VARCHAR, ingredient VARCHAR, approved DATE)")
    records=[(k,a,approvals.get(a)) for k,v in aliases.items() if len(v)==1 for a in next(iter(v))]
    con.executemany("INSERT INTO aliases VALUES (?,?,?)",records)
    # Scan all phases globally first, then select US phase II arms. Exact names and aliases only.
    con.execute("""CREATE TABLE arms AS
    SELECT s.nct_id,s.phase,s.start_date,s.source,g.id arm_id,g.title arm_title,
    list_sort(list_distinct(list(a.ingredient))) ingredients,
    bool_and(coalesce(a.approved <= s.start_date,false)) historical_anda
    FROM ct.studies s JOIN ct.design_groups g ON s.nct_id=g.nct_id
    JOIN ct.design_group_interventions x ON x.design_group_id=g.id AND x.nct_id=s.nct_id
    JOIN ct.interventions i ON x.intervention_id=i.id AND i.nct_id=s.nct_id
    LEFT JOIN aliases a ON lower(trim(i.name))=a.name
    WHERE upper(i.intervention_type)='DRUG' AND upper(s.study_type)='INTERVENTIONAL'
    GROUP BY ALL HAVING count(DISTINCT a.ingredient)>=2 AND count(*) FILTER (WHERE a.ingredient IS NULL)=0""")
    con.execute("""CREATE TABLE leads AS
    SELECT a.*, list_distinct(list(c.name)) conditions,
    EXISTS(SELECT 1 FROM arms b WHERE b.ingredients=a.ingredients AND b.start_date<=a.start_date
       AND upper(b.phase) LIKE '%PHASE1%') prior_phase1_pair,
    'UNCONFIRMED' regulatory_status
    FROM arms a JOIN ct.conditions c ON a.nct_id=c.nct_id
    WHERE upper(a.phase)='PHASE2' AND a.historical_anda
    AND EXISTS(SELECT 1 FROM ct.countries u WHERE u.nct_id=a.nct_id AND u.name='United States' AND NOT u.removed)
    GROUP BY ALL""")
    con.execute("COPY leads TO 'd2p2-output/registry_leads.csv' (HEADER, DELIMITER ',')")
    # Never promote a lead without independent source adjudication.
    (OUT/"confirmed.csv").write_text("nct_id,ingredients,sponsor,source_url,verbatim_evidence,review_status\n")
    stats={"studies":con.execute("SELECT count(*) FROM ct.studies").fetchone()[0],"mapped_combination_arms":con.execute("SELECT count(*) FROM arms").fetchone()[0],"registry_leads":con.execute("SELECT count(*) FROM leads").fetchone()[0],"confirmed":0,"status":"registry_screen_complete_confirmation_pending","aact_url":URL,"orange_book_url":oburl,"limitations":"Exact ingredient or trade name matches only; unresolved salt, dosage, combined name, missing arm mapping and historical withdrawn ANDAs may cause false negatives. Arm mapping does not prove simultaneous dosing. Prior Phase I flag is pair-level, not program-level."}
    (OUT/"manifest.json").write_text(json.dumps(stats,indent=2)); print(json.dumps(stats))
if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        (OUT/"manifest.json").write_text(json.dumps({"status":"failed","error":str(exc),"confirmed":0,"registry_leads":None},indent=2))
        raise
