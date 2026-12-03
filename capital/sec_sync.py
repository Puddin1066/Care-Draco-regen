"""Download official SEC Form D archives and stage venture fund filings.
Run outside public Git checkout: python capital/sec_sync.py --runtime /private/care --user-agent 'CARE contact@example.com'
"""
import argparse, csv, io, json, re, time, zipfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urljoin

INDEX = "https://www.sec.gov/data-research/sec-markets-data/form-d-data-sets"

def fetch(url, agent):
    with urlopen(Request(url, headers={"User-Agent": agent}), timeout=90) as response:
        return response.read()

def archives(html):
    links = re.findall(r'href=["\']([^"\']+_d\.zip)["\']', html, re.I)
    return sorted({urljoin(INDEX, link) for link in links if urljoin(INDEX, link).startswith("https://www.sec.gov/")}, key=lambda x: x.rsplit("/",1)[-1], reverse=True)

def table(z, name):
    matches = [n for n in z.namelist() if Path(n).stem.upper() == name]
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous table: " + name)
    with z.open(matches[0]) as f:
        reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", errors="replace"), delimiter="\t")
        if "ACCESSIONNUMBER" not in (reader.fieldnames or []):
            raise ValueError("Unexpected SEC accession schema")
        yield from reader

def parse(data, source):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        filings = {r["ACCESSIONNUMBER"]:r for r in table(z,"FORMDSUBMISSION")}
        offers = {r["ACCESSIONNUMBER"]:r for r in table(z,"OFFERING") if r.get("INVESTMENTFUNDTYPE","").strip().lower()=="venture capital fund"}
        for issuer in table(z,"ISSUERS"):
            key = issuer["ACCESSIONNUMBER"]
            if key not in offers or issuer.get("IS_PRIMARYISSUER_FLAG","").upper() not in ("Y","YES","TRUE","1"):
                continue
            o=offers[key]
            yield {"accession":key,"name":issuer.get("ENTITYNAME"),"cik":issuer.get("CIK"),"state":issuer.get("STATEORCOUNTRY"),"offering_amount_reported":o.get("TOTALOFFERINGAMOUNT"),"amount_sold_reported":o.get("TOTALAMOUNTSOLD"),"filing_date":filings.get(key,{}).get("FILING_DATE"),"source_url":source,"fund_size":None,"follow_on_reserves":None,"life_sciences_evidence":None,"qualification":"unreviewed"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--runtime",required=True); p.add_argument("--user-agent",required=True); p.add_argument("--quarters",type=int,default=12)
    a=p.parse_args(); root=Path(a.runtime).resolve()
    if root == Path(__file__).resolve().parents[1] or Path(__file__).resolve().parents[1] in root.parents:
        raise ValueError("Runtime must be outside repository")
    root.mkdir(parents=True,exist_ok=True)
    links=archives(fetch(INDEX,a.user_agent).decode())
    if not links: raise RuntimeError("No SEC archive links found")
    records={}
    for url in links[:a.quarters]:
        path=root/url.rsplit("/",1)[-1]
        if not path.exists():
            data=fetch(url,a.user_agent); path.write_bytes(data); time.sleep(.3)
        for row in parse(path.read_bytes(),url):
            records[row["accession"]]=row
    if not records: raise RuntimeError("Zero venture filings; inspect SEC schema")
    tmp=root/"venture_filings.tmp"
    tmp.write_text("".join(json.dumps(r)+"\n" for r in records.values()))
    tmp.replace(root/"venture_filings.jsonl")
    print(json.dumps({"filings":len(records),"archives":len(links[:a.quarters]),"qualified":0}))
if __name__=="__main__": main()
