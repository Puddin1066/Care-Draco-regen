"""Join versioned CARE assessments without ranking missing evidence as zero."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path

from .inventory import private_destination


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def opened(path):
    return gzip.open(path, "rt", encoding="utf-8") if path.suffix == ".gz" else path.open(encoding="utf-8")


def rows(path):
    with opened(path) as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def key(row):
    k = row["candidate_key"]
    if not isinstance(k, list) or len(k) != 2 or any(not isinstance(x, str) or not x.strip() for x in k):
        raise ValueError("Each candidate_key must contain two nonempty IDs")
    scope = row.get("scope_id", "")
    if not isinstance(scope, str):
        raise ValueError("scope_id must be a string")
    return (*k, scope)


def index(source):
    out = {}
    for row in source:
        k = key(row)
        if k in out:
            raise ValueError("Duplicate candidate and scope key")
        out[k] = row
    return out


def join(base, layers):
    b = index(base)
    subs = {n: index(vals) for n, vals in sorted(layers.items())}
    for k, row in sorted(b.items()):
        yield {"candidate_key": list(k[:2]), "scope_id": k[2], "base": row,
               "assessments": {n: vals.get(k) for n, vals in subs.items()}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--layer", nargs=2, action="append", default=[], metavar=("NAME", "JSONL"))
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    paths = {name: Path(path) for name, path in a.layer}
    if len(paths) != len(a.layer) or any(not name.replace("-", "").replace("_", "").isalnum() for name in paths):
        p.error("Layer names must be unique and alphanumeric, with optional - or _")
    out = private_destination(a.out)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    result = out / "comparison.jsonl"
    matrix = out / "comparison.csv"
    count = 0
    coverage = dict.fromkeys(sorted(paths), 0)
    with result.open("w", encoding="utf-8", newline="") as f, matrix.open("w", encoding="utf-8", newline="") as s:
        w = csv.writer(s)
        w.writerow(["Drug ID", "Indication ID", "Scope ID", "Base (JSON)", *coverage])
        for row in join(rows(a.base), {n: rows(path) for n, path in paths.items()}):
            f.write(encode(row) + "\n")
            vals = row["assessments"]
            count += 1
            for name, v in vals.items():
                coverage[name] += v is not None
            w.writerow([*row["candidate_key"], row["scope_id"], encode(row["base"]),
                        *[encode(vals[n]) if vals[n] is not None else "" for n in coverage]])
    m = {"base_sha256": digest(a.base), "input_sha256": {n: digest(path) for n, path in paths.items()},
         "output_sha256": {x.name: digest(x) for x in (result, matrix)}, "rows": count, "rows_with_layer": coverage}
    (out / "manifest.json").write_text(encode(m) + "\n", encoding="utf-8")
    print(encode(m))


if __name__ == "__main__":
    main()
