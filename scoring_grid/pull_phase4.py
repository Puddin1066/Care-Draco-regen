"""Pull every phase 4 interventional study from ClinicalTrials.gov.

Why phase 4: a phase 4 trial runs after approval, so the distinct active
ingredients appearing in phase 4 studies of a condition are a computable proxy
for how much approved therapy that condition already has. It is a proxy and
not a fact, because a drug can be studied off-label in phase 4, and because a
drug approved but never studied again does not appear. Both limits are stated
in the write-up.

The alternative was the Orange Book, and it does not work: neither
products.txt nor Drugs@FDA carries an indication field, so no count of
"approved products for this condition" can be derived from them at all. The
2,892 patent use codes carry a code and no text.
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request

OUT = os.path.join(os.environ.get("CARE_DATA_ROOT", "/mnt/project-files"),
                   "scoring-grid", "output", "phase4_studies.json")
API = "https://clinicaltrials.gov/api/v2/studies"
FIELDS = "NCTId,Condition,InterventionName,InterventionType,OverallStatus,Phase"


def fetch(token=None, size=1000):
    params = {
        "filter.advanced": "AREA[Phase]PHASE4 AND AREA[StudyType]INTERVENTIONAL",
        "fields": FIELDS,
        "pageSize": str(size),
    }
    if token:
        params["pageToken"] = token
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as fh:
        return json.load(fh)


def flatten(study):
    p = study.get("protocolSection") or {}
    ident = p.get("identificationModule") or {}
    cond = p.get("conditionsModule") or {}
    arms = p.get("armsInterventionsModule") or {}
    status = p.get("statusModule") or {}
    drugs = [i.get("name") for i in (arms.get("interventions") or [])
             if (i.get("type") or "").upper() in ("DRUG", "BIOLOGICAL")]
    return {
        "nct": ident.get("nctId"),
        "conditions": cond.get("conditions") or [],
        "drugs": [d for d in drugs if d],
        "status": status.get("overallStatus"),
    }


def main():
    rows = []
    token = None
    pages = 0
    while True:
        for attempt in range(4):
            try:
                data = fetch(token)
                break
            except Exception as exc:
                if attempt == 3:
                    print(f"giving up after {pages} pages: {exc}", file=sys.stderr)
                    data = None
                    break
                time.sleep(3 * (attempt + 1))
        if data is None:
            break
        for s in data.get("studies") or []:
            rows.append(flatten(s))
        pages += 1
        token = data.get("nextPageToken")
        if pages % 10 == 0:
            print(f"  {pages} pages, {len(rows)} studies")
        if not token:
            break
        time.sleep(0.3)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as fh:
        json.dump({
            "source": "ClinicalTrials.gov API v2",
            "filter": "phase 4, interventional",
            "pages": pages,
            "n_studies": len(rows),
            "studies": rows,
        }, fh)
    print(f"wrote {len(rows)} phase 4 studies over {pages} pages to {OUT}")


if __name__ == "__main__":
    main()
