#!/usr/bin/env python3
"""Build MeSH -> MONDO hits for every condition in the DRACO triplet universe.

build_disease_mapping.py consumes a hits file shaped like the Monarch API results
used for the original 45 conditions. For the full universe (1,769 conditions) the
hits are derived locally from the MONDO ontology release instead of one API call per
condition:

  1. mondo_mesh_xref   : the MONDO class lists `xref: MESH:<id>` for the condition.
  2. mondo_exact_name  : no MeSH xref reached a PrimeKG disease node, and the
                         condition name equals (case-insensitive) the name or an
                         exact synonym of exactly one MONDO class that has a PrimeKG node.

The original 45 conditions keep their existing Monarch hits so earlier scores do not
change. Writes the hits JSON (same schema, plus a `source` per hit) and a side CSV
recording the source of each condition's hit.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SYNONYM = re.compile(r'^synonym: "(.*)" EXACT')


def parse_mondo(path: Path):
    mesh_to_mondo = collections.defaultdict(list)
    name_to_mondo = collections.defaultdict(set)
    current = None
    for line in path.open(encoding="utf-8"):
        line = line.rstrip("\n")
        if line.startswith("id: MONDO:"):
            current = line[4:]
        elif current is None:
            continue
        elif line.startswith("name: "):
            name_to_mondo[line[6:].lower()].add(current)
        elif line.startswith("xref: MESH:"):
            mesh_to_mondo[line.split()[1].split(":")[1]].append(current)
        else:
            match = SYNONYM.match(line)
            if match:
                name_to_mondo[match.group(1).lower()].add(current)
    return mesh_to_mondo, name_to_mondo


def primekg_parts(node_csv: Path) -> set:
    nodes = pd.read_csv(node_csv, sep="\t", low_memory=False)
    parts = set()
    for node_id in nodes[nodes["node_type"] == "disease"]["node_id"].astype(str):
        parts.update(node_id.split("_"))
    return parts


def in_primekg(mondo_id: str, parts: set) -> bool:
    return str(int(mondo_id.split(":")[1])) in parts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--universe", type=Path, default=ROOT / "private/draco_universe_all_tables.csv")
    parser.add_argument("--mondo-obo", type=Path, default=Path("/tmp/mondo.obo"))
    parser.add_argument("--node-csv", type=Path, default=Path("/tmp/txgnn_data/kg_data/node.csv"))
    parser.add_argument("--existing-hits", type=Path, default=Path("/tmp/txgnn_data/monarch_hits.json"))
    parser.add_argument("--out-hits", type=Path, default=Path("/tmp/txgnn_data/monarch_hits_full.json"))
    parser.add_argument("--out-sources", type=Path, default=ROOT / "private/txgnn_disease_mapping_sources.csv")
    args = parser.parse_args()

    conditions = pd.read_csv(args.universe, dtype=str).drop_duplicates("condition_id")[["condition_id", "condition"]]
    mesh_to_mondo, name_to_mondo = parse_mondo(args.mondo_obo)
    parts = primekg_parts(args.node_csv)
    existing = {item["mesh_id"]: item for item in json.loads(args.existing_hits.read_text())}

    hits_out, sources = [], []
    for cid, name in zip(conditions["condition_id"], conditions["condition"]):
        if cid in existing:
            hits_out.append(existing[cid])
            sources.append((cid, "monarch_api_original_45"))
            continue
        xref = [m for m in mesh_to_mondo.get(cid, []) if in_primekg(m, parts)]
        if xref:
            hits_out.append({"mesh_id": cid, "table_name": name, "hits": [{"id": m, "source": "mondo_mesh_xref"} for m in xref], "error": ""})
            sources.append((cid, "mondo_mesh_xref"))
            continue
        named = [m for m in name_to_mondo.get(name.lower(), []) if in_primekg(m, parts)]
        if len(named) == 1:
            hits_out.append({"mesh_id": cid, "table_name": name, "hits": [{"id": named[0], "source": "mondo_exact_name"}], "error": ""})
            sources.append((cid, "mondo_exact_name"))
        else:
            hits_out.append({"mesh_id": cid, "table_name": name, "hits": [], "error": ""})
            sources.append((cid, "no_primekg_match" if not named else "ambiguous_exact_name"))

    args.out_hits.write_text(json.dumps(hits_out))
    side = pd.DataFrame(sources, columns=["mesh_id", "mapping_source"])
    side.to_csv(args.out_sources, index=bool(0))
    print(side["mapping_source"].value_counts().to_string())


if __name__ == "__main__":
    main()
