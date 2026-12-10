# RePairDB v1 reference data

Joydeb Gan Prokas, Md Abdullah Al Mahin, and Dr. Kamrul Hasan Talukder, *RePairDB: An interventional clinical trial drug-disease dataset for evaluating repurposing outcomes*, Mendeley Data, version 1 (September 24, 2026). [Original DOI and documentation](https://doi.org/10.17632/8wjx8yb55n.1). Licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This copy does not imply the authors' endorsement of CARE. The accompanying upstream guide and other files are available at the DOI; they are not vendored here.

The original CSV is byte-for-byte unchanged after decompression. XZ is a storage change only. No CARE output, rankings, credentials, clinical efficacy adjudications or private material are included.

| File | Bytes | SHA-256 |
|---|---:|---|
| repairdb_v1.0.0.csv.xz | 5159236 | 5c7adec6215d7af962d2b920f3c6a0f8ded331b13614c3b34988d4d56d61c675 |
| repairdb_v1.0.0.csv | 69372345 | b1f3b192ba3ef1469a9030c8e509bace726e98580385e41661cbf29b1a87a645 |

Verified December 10, 2026 against the publisher's original CSV checksum. CARE's existing audit independently reproduced 168,742 rows, 56 columns, 8,310 drugs, 4,772 disease IDs and 156,388 distinct NCT IDs without duplicate pairs or missing pair keys.

From the repository root:

```sh
umask 077
work="$(mktemp -d)"
xz -dc reproductions/repairdb/reference/repairdb_v1.0.0.csv.xz > "$work/repairdb_v1.0.0.csv"
python reproductions/repairdb/audit.py --csv "$work/repairdb_v1.0.0.csv" --drug-column drug_id --disease-column disease_id --trial-column nct_ids --trial-delimiter ';' --out "$work/reference_audit.json"
```

Use the registered trial evidence as a discovery index, not positive human efficacy or a census of internationally marketed finished products. Verify assigned regimens and outcomes in primary sources. The earlier GitHub Actions acquisition report documents a failed download attempt; it is historical, not the status of this vendored reference.
