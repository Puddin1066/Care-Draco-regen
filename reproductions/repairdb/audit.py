"""Audit published RePairDB counts; not a reproduction of upstream logic."""
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

EXPECTED = dict(rows=168742, drugs=8310, diseases=4772, trials=156388, columns=56)

def audit(path, drug, disease, trial, delimiter):
    drugs, diseases, trials, pairs = set(), set(), set(), set()
    rows = duplicates = missing = 0
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        if not {drug, disease, trial}.issubset(headers):
            raise ValueError(f"Column not present; actual headers: {headers}")
        for row in reader:
            rows += 1
            d, c = row[drug].strip(), row[disease].strip()
            if not d or not c:
                missing += 1
            if d: drugs.add(d)
            if c: diseases.add(c)
            if (d,c) in pairs: duplicates += 1
            pairs.add((d,c))
            for token in row[trial].split(delimiter):
                token = token.strip()
                if not token: continue
                if not re.fullmatch(r"NCT[0-9]{8}", token):
                    raise ValueError(f"Unexpected trial ID serialization: {token!r}")
                trials.add(token)
    measured = dict(rows=rows, drugs=len(drugs), diseases=len(diseases), trials=len(trials), columns=len(headers))
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""): h.update(chunk)
    return dict(source=str(path), sha256=h.hexdigest(), headers=headers, mapping=dict(drug=drug,disease=disease,trial=trial,delimiter=delimiter), expected=EXPECTED, measured=measured, differences={k:measured[k]-v for k,v in EXPECTED.items()}, duplicate_keys=duplicates, missing_keys=missing, status="count_audit_only")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv", type=Path, required=True)
    for k in ("drug-column","disease-column","trial-column","trial-delimiter"): p.add_argument("--"+k, required=True)
    p.add_argument("--out", type=Path, default=Path("outputs/reference_audit.json"))
    a = p.parse_args()
    report = audit(a.csv,a.drug_column,a.disease_column,a.trial_column,a.trial_delimiter)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
