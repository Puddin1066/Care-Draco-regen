"""Stage public Form D pooled investment fund filings, not verified VC prospects."""
import argparse
import csv
import json
from pathlib import Path

def rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if not reader.fieldnames or "ACCESSIONNUMBER" not in reader.fieldnames:
            raise ValueError("Unexpected SEC schema: ACCESSIONNUMBER missing")
        yield from reader

def stage(submissions, issuers):
    # Join by filing accession; preserve source identifiers for verification.
    filings = {r["ACCESSIONNUMBER"]: r for r in rows(submissions)}
    for issuer in rows(issuers):
        accession = issuer["ACCESSIONNUMBER"]
        filing = filings.get(accession, {})
        industry = filing.get("INDUSTRYGROUPTYPE", "") or issuer.get("INDUSTRYGROUPTYPE", "")
        # SEC offering details may be in a separate table; do not infer sector.
        name = issuer.get("ENTITYNAME", "").strip()
        if not name:
            continue
        yield {"accession": accession, "name": name,
               "cik": issuer.get("CIK"), "industry_reported": industry or None,
               "qualification": "unreviewed", "fund_size": None,
               "follow_on_reserves": None, "source": "SEC Form D",
               "source_url": "https://www.sec.gov/data-research/sec-markets-data/form-d-data-sets"}

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("submissions"); p.add_argument("issuers")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    output = Path(a.out).resolve()
    if Path(__file__).resolve().parents[1] in output.parents:
        raise ValueError("Store investor records outside the public repository")
    with output.open("x", encoding="utf-8") as f:
        for record in stage(a.submissions, a.issuers):
            f.write(json.dumps(record) + "\n")
