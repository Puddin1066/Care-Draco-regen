"""Daily private staging pipeline. No email sending; CRM writes opt-in."""
import argparse, json, os, subprocess, sys, uuid
from pathlib import Path
from urllib.request import Request, urlopen

def qualify(row):
    # Require independently sourced manager identity and sector evidence.
    size=row.get("fund_size")
    evidence=row.get("life_sciences_evidence")
    return bool(row.get("manager_id") and row.get("manager_name") and isinstance(size,(int,float)) and 10_000_000<=size<=75_000_000 and row.get("fund_size_source") and evidence and row.get("evidence_url"))

def crm_request(path, body=None):
    base=os.environ["TWENTY_URL"].rstrip("/")
    req=Request(base+path, data=None if body is None else json.dumps(body).encode(), headers={"Authorization":"Bearer "+os.environ["TWENTY_API_KEY"],"Content-Type":"application/json"})
    with urlopen(req,timeout=30) as res: return json.load(res)

def main():
    p=argparse.ArgumentParser();p.add_argument("--runtime",required=True);p.add_argument("--refresh",action="store_true");p.add_argument("--publish",action="store_true");a=p.parse_args()
    root=Path(a.runtime).resolve();repo=Path(__file__).resolve().parents[1]
    if root==repo or repo in root.parents: raise ValueError("Private runtime required")
    if a.refresh: subprocess.run([sys.executable,str(Path(__file__).with_name("sec_sync.py")),"--runtime",str(root),"--user-agent",os.environ["SEC_USER_AGENT"]],check=True)
    rows=[json.loads(x) for x in (root/"venture_filings.jsonl").read_text().splitlines() if x.strip()]
    # Evidence enrichment is a separate sourced input, never guessed from names.
    enrich=root/"manager_evidence.jsonl"
    evidence={x["accession"]:x for x in map(json.loads,enrich.read_text().splitlines())} if enrich.exists() else {}
    qualified={}
    for row in rows:
        merged={**row,**evidence.get(row["accession"],{})}
        if qualify(merged): qualified[merged["manager_id"]]=merged
    (root/"qualified.jsonl").write_text("".join(json.dumps(x)+"\n" for x in qualified.values()))
    if a.publish:
        crm_request("/rest/metadata/objects")
        # Stable UUID; verify workspace supports id-based upsert before enabling.
        if os.environ.get("TWENTY_UPSERT_VERIFIED")!="yes": raise RuntimeError("Validate workspace upsert semantics first")
        for key,row in qualified.items():
            crm_request("/rest/batch/companies?upsert=true",[{"id":str(uuid.uuid5(uuid.NAMESPACE_URL,"care:manager:"+key)),"name":row["manager_name"]}])
    print(json.dumps({"staged":len(rows),"qualified":len(qualified),"publish_requested":a.publish,"email_sent":0}))
if __name__=="__main__": main()
