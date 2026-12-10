"""Snapshot selected public NCT records and preserve primary results for review."""
import argparse
import collections
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .inventory import private_destination, write_jsonl

ROOT="https://clinicaltrials.gov/api/v2/studies"
NCT=re.compile(r"NCT[0-9]{8}")
MAX_BODY=35*1024*1024


def body(url):
    with urlopen(Request(url,headers={"User-Agent":"CARE reproducible academic registry audit"}),timeout=45) as r:
        raw=r.read(MAX_BODY+1)
        if len(raw)>MAX_BODY:
            raise ValueError("Response too large for configured snapshot limit")
    return raw


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def get_id(study):
    return study["protocolSection"]["identificationModule"]["nctId"]


def snap(ids, directory):
    # The requested IDs are authoritative. Discard unexpected rows, never infer absence from an API error.
    wanted=list(sorted(set(ids)))
    if not wanted or any(not NCT.fullmatch(i) for i in wanted):
        raise ValueError("Invalid NCT manifest")
    manifest=[]
    for off in range(0,len(wanted),25):
        batch=wanted[off:off+25]
        url=ROOT+"?"+urlencode({"filter.ids":",".join(batch),"pageSize":100,"format":"json"})
        created=datetime.now(timezone.utc).isoformat()
        try:
            raw=body(url); obj=json.loads(raw)
            found={get_id(r) for r in obj["studies"]}
            if obj.get("nextPageToken") or found-set(batch) or len(found)!=len(obj["studies"]):
                raise ValueError("Registry response mismatch: unexpected IDs, pagination, or duplicates")
            filename=f"batch-{off//25:03d}.json"
            (directory/filename).write_bytes(raw)
            record={"source":url,"sha256":digest(raw),"retrieved_at":created,"file":filename,
                    "verification":"parsed_official_requested_id_match","requested":batch,"found":sorted(found),
                    "missing":sorted(set(batch)-found)}
        except (OSError,ValueError,KeyError) as e:
            record={"source":url,"retrieved_at":created,"verification":"fetch_unverified",
                    "requested":batch,"found":[],"missing":batch,"error":type(e).__name__}
        manifest.append(record)
        if off+25<len(wanted): time.sleep(0.65)
    (directory/"snapshot-manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    return manifest


def extract(study, provenance):
    p=study["protocolSection"]
    d=p.get("designModule",{})
    st=p.get("statusModule",{})
    am=p.get("armsInterventionsModule",{})
    results=study.get("resultsSection",{})
    prim=[x for x in results.get("outcomeMeasuresModule",{}).get("outcomeMeasures",[])
          if x.get("type")=="PRIMARY"]
    assigned=any(a.get("interventionNames") for a in am.get("armGroups",[]))
    comparisons=sum(len(x.get("analyses",[])) for x in prim)
    if not study.get("hasResults"):
        status="no_registry_results_check_publications"
    elif not prim:
        status="posted_without_primary_measures"
    elif not assigned or not comparisons:
        status="primary_results_manual_arm_or_comparator_review"
    else:
        status="primary_results_with_analysis_manual_adjudication"
    refs=p.get("referencesModule",{}).get("references",[])
    return {"nct_id":get_id(study),"status":status,"design":d,"study_status":st,
            "arms":am.get("armGroups",[]),"interventions":am.get("interventions",[]),
            "prespecified_primary":p.get("outcomesModule",{}).get("primaryOutcomes",[]),
            "posted_primary_result_blocks":prim,"primary_analysis_count":comparisons,
            "registry_result_references":[r for r in refs if r.get("type")=="RESULT"],
            "other_pmid_references":[r for r in refs if r.get("pmid") and r.get("type")!="RESULT"],
            "provenance":provenance,"efficacy_adjudication":"unknown"}


def summaries(manifest, directory):
    for record in manifest:
        if "file" not in record:
            continue
        p=directory/record["file"]; raw=p.read_bytes()
        if digest(raw)!=record["sha256"]:
            raise ValueError("Snapshot checksum differs from manifest")
        for study in json.loads(raw)["studies"]:
            yield extract(study,{k:record[k] for k in ("source","sha256","retrieved_at","verification")})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ids",type=Path,required=True,help="Private list of NCT IDs, one per line")
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    out=private_destination(a.out)
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    ids=a.ids.read_text().split()
    manifest=snap(ids,out)
    rows=list(summaries(manifest,out))
    write_jsonl(out/"results-review.jsonl",rows)
    print(json.dumps({"requested":len(set(ids)),"verified_snapshots":len(rows),
                      "results_status_counts":dict(collections.Counter(r["status"] for r in rows)),
                      "result_references":sum(bool(r["registry_result_references"]) for r in rows)},sort_keys=True))


if __name__=="__main__": main()
