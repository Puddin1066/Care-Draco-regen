"""Registry-first discovery. No inferred efficacy or FDA absence from a missing match."""
import argparse,csv,json,hashlib,datetime,urllib.request,urllib.parse,zipfile,io,re
from pathlib import Path
CT="https://clinicaltrials.gov/api/v2/studies"
OB="https://www.fda.gov/media/76860/download?attachment="
FDA="https://www.fda.gov/media/89850/download?attachment="
def get(url):
    req=urllib.request.Request(url,headers={"User-Agent":"CARE research/1.0"})
    with urllib.request.urlopen(req,timeout=90) as r: return r.read()
def norm(s): return re.sub(r"[^a-z0-9]+"," ",s.lower()).strip()
def table(data,name,delimiter):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        key=next(k for k in z.namelist() if k.lower().split("/")[-1]==name.lower())
        return list(csv.DictReader(io.StringIO(z.read(key).decode("latin-1")),delimiter=delimiter))
def ingredients(rows,key):
    return {norm(i) for r in rows for i in re.split(r";",r.get(key,"") or "") if norm(i)}
def screen(st,ob,fda):
    p=st.get("protocolSection",{}); ident=p.get("identificationModule",{}); nct=ident.get("nctId")
    d=p.get("designModule",{}); status=p.get("statusModule",{})
    if d.get("studyType")!="INTERVENTIONAL" or status.get("overallStatus")!="COMPLETED" or not set(d.get("phases",[]))&{"PHASE2","PHASE3"}: return []
    countries=sorted({x["country"] for x in p.get("contactsLocationsModule",{}).get("locations",[]) if x.get("country")})
    if not countries or not any(x!="United States" for x in countries):return []
    rows=[]
    for i in p.get("armsInterventionsModule",{}).get("interventions",[]):
        if i.get("type")!="DRUG" or not i.get("name"):continue
        names=[i["name"]]+i.get("otherNames",[]); keys={norm(x) for x in names}
        matched=sorted(keys&(ob|fda))
        rows.append(dict(nct=nct,drug=i["name"],aliases=names,conditions=p.get("conditionsModule",{}).get("conditions",[]),phase=d.get("phases"),countries=countries,us_site="United States" in countries, enrollment=d.get("enrollmentInfo",{}).get("count"),results_posted=bool(st.get("hasResults") or st.get("resultsSection")),fda_exact_matches=matched,approval_review="exact_name_match" if matched else "unresolved_no_exact_match",efficacy="unreviewed",small_molecule="unverified",source="https://clinicaltrials.gov/study/"+nct))
    return rows
def main():
    a=argparse.ArgumentParser();a.add_argument("--pages",type=int,default=1);a.add_argument("--out",default="runs/registry_intake");a.add_argument("--country",default="Japan");a.add_argument("--orange-book-zip");a.add_argument("--drugs-fda-zip");args=a.parse_args()
    if args.pages<1: a.error("pages must be positive")
    out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    now=datetime.datetime.now(datetime.timezone.utc).isoformat();run=out/now.replace(":","-");run.mkdir()
    m={"timestamp":now,"country":args.country,"pages_requested":args.pages,"sources":{},"studies":0,"rows":0,"status":"incomplete"}
    rows=[]
    ob=set();fda=set();fda_errors=[]
    try:
        for name,url,local,file,sep,col in [("orange_book",OB,args.orange_book_zip,"products.txt","~","Ingredient"),("drugs_fda",FDA,args.drugs_fda_zip,"Products.txt","\t","ActiveIngredient")]:
            try:
                data=Path(local).read_bytes() if local else get(url)
                records=table(data,file,sep); index=ingredients(records,col)
                if not index:raise ValueError("Empty FDA ingredient index: "+name)
                m["sources"][name]={"source":url,"local_input":local,"sha256":hashlib.sha256(data).hexdigest(),"ingredients":len(index)}
                if name=="orange_book":ob=index
                else:fda=index
            except Exception as exc:
                fda_errors.append(name)
                m["sources"][name]={"source":url,"error":str(exc)}
        token=None
        for page in range(args.pages):
            params={"query.locn":args.country,"filter.advanced":"AREA[StudyType]INTERVENTIONAL AND AREA[Phase](PHASE2 OR PHASE3)","filter.overallStatus":"COMPLETED","pageSize":100}
            if token:params["pageToken"]=token
            url=CT+"?"+urllib.parse.urlencode(params); raw=get(url); data=json.loads(raw)
            (run/f"page-{page+1}.json").write_bytes(raw)
            m["sources"][f"ctgov_{page+1}"]={"url":url,"sha256":hashlib.sha256(raw).hexdigest()}
            for st in data.get("studies",[]):
                m["studies"]+=1;rows.extend(screen(st,ob,fda))
            token=data.get("nextPageToken")
            if not token:break
        m["status"]="bounded_sample" if token else "query_exhausted"
        if fda_errors:
            m["status"]="partial_fda_unavailable"
            for row in rows:
                if not row["fda_exact_matches"]:row["approval_review"]="unresolved_fda_source_unavailable"
            m["fda_errors"]=fda_errors
    except Exception as e:
        m["error"]=str(e)
        raise
    finally:
        m["rows"]=len(rows);(run/"leads.json").write_text(json.dumps(rows,indent=2));(run/"manifest.json").write_text(json.dumps(m,indent=2));print(run)
if __name__=="__main__":main()
