"""Find human drug-combination study records without supplying candidate drug names."""
import argparse
import json
import re
from urllib.parse import urlencode
from urllib.request import urlopen

NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
CTG = "https://clinicaltrials.gov/api/v2/studies"
COMBINATION = '(combin*[tiab] OR "add-on"[tiab] OR adjunct*[tiab] OR factorial[tiab])'
TRIAL = '(clinical trial[pt] OR randomiz*[tiab] OR randomis*[tiab] OR "controlled trial"[tiab])'


def fetch(url, params):
    with urlopen(url + "?" + urlencode(params), timeout=12) as response:
        return json.load(response)


def pubmed(indication, limit, get=fetch):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ,()/-]{1,149}", indication):
        raise ValueError("Use a plain indication name, not a search expression")
    query = f'"{indication}"[tiab] AND {COMBINATION} AND {TRIAL}'
    q = get(NCBI + "/esearch.fcgi", dict(db="pubmed", term=query, retmax=limit, retmode="json", sort="relevance"))
    hits = q["esearchresult"]
    ids = hits["idlist"]
    records = []
    if ids:
        data = get(NCBI + "/esummary.fcgi", dict(db="pubmed", id=",".join(ids), retmode="json"))["result"]
        for pmid in ids:
            if pmid not in data or "error" in data[pmid]:
                raise ValueError(f"Missing publication metadata for PMID {pmid}")
            item = data[pmid]
            records.append({"id": pmid, "title": item["title"], "date": item.get("pubdate"),
                            "link": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                            "review_status": "publication_found_verify_arms_and_results"})
    return {"query": query, "total": int(hits["count"]), "records": records}


def registry(indication, limit, get=fetch):
    query = "Combination OR Adjunct OR Add-on OR Factorial"
    data = get(CTG, {"query.cond": indication, "query.term": query, "pageSize": limit,
                     "filter.advanced": "AREA[StudyType]INTERVENTIONAL", "countTotal": "true"})
    records = []
    for study in data.get("studies", []):
        p = study["protocolSection"]
        i = p["identificationModule"]
        a = p.get("armsInterventionsModule", {})
        interventions = [{"name": x["name"], "type": x.get("type"), "arms": x.get("armGroupLabels", [])}
                         for x in a.get("interventions", [])]
        records.append({"id": i["nctId"], "title": i["briefTitle"],
                        "link": f"https://clinicaltrials.gov/study/{i['nctId']}",
                        "arms": [{"label": x["label"], "type": x.get("type")} for x in a.get("armGroups", [])],
                        "interventions": interventions, "results_posted": study.get("hasResults"),
                        "review_status": "registry_found_verify_arms_and_results"})
    return {"query": query, "total": data.get("totalCount"), "records": records}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("indication")
    cli.add_argument("--limit", type=int, default=20)
    cli.add_argument("--source", choices=("pubmed", "registry", "both"), default="both")
    cli.add_argument("--out", required=True)
    args = cli.parse_args()
    if not 1 <= args.limit <= 100:
        cli.error("--limit must be between 1 and 100")
    result = {"indication": args.indication, "sources": {}, "errors": {}}
    for name, func in (("pubmed", pubmed), ("registry", registry)):
        if args.source not in (name, "both"):
            continue
        try:
            result["sources"][name] = func(args.indication, args.limit)
        except (OSError, ValueError, KeyError) as e:
            result["errors"][name] = str(e)
    with open(args.out, "w", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
        out.write("\n")
    if not result["sources"]:
        return 1
    return 2 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
