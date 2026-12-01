"""FDA Orange Book and OptimusKG gate enrichment for Care-Draco-regen.

Evaluates the 9 automated screening gates from `rank.GATES` while explicitly
leaving `safety_acceptable` and `not_common_offlabel` as `unknown` (unless an
automated OptimusKG contraindication/withdrawn/off-label flag forces `no`) so
human clinicians/reviewers retain final sign-off.
"""
from __future__ import annotations

import csv
import datetime
import re
from pathlib import Path

from rank import GATES
from regen_diseases import CURATED_SEED_MESH_ALLOWLIST, norm


SALT_TOKENS = {
    "HCL",
    "HYDROCHLORIDE",
    "SODIUM",
    "POTASSIUM",
    "CALCIUM",
    "MAGNESIUM",
    "SULFATE",
    "TARTRATE",
    "MALEATE",
    "FUMARATE",
    "SUCCINATE",
    "BESYLATE",
    "MESYLATE",
    "ACETATE",
    "PHOSPHATE",
    "CITRATE",
    "BROMIDE",
    "CHLORIDE",
    "MONOHYDRATE",
    "DIHYDRATE",
    "HYDRATE",
    "DIHYDROCHLORIDE",
    "DISODIUM",
    "DIPROPIONATE",
    "VALERATE",
    "PROPIONATE",
    "HEMISUCCINATE",
    "PAMOATE",
    "TOSYLATE",
    "NITRATE",
    "OXALATE",
    "GLUCOPHAGE",
}

STANDARD_DOSAGE_HINTS = (
    "TABLET",
    "CAPSULE",
    "ORAL",
    "SOLUTION",
    "SUSPENSION",
    "SYRUP",
    "POWDER",
    "GRANULE",
    "CHEWABLE",
)


def _as_list(val) -> list:
    """Safely convert PyArrow/NumPy sequence values without ambiguous truthiness."""
    if val is None:
        return []
    if isinstance(val, (list, tuple)):
        return list(val)
    try:
        return list(val)
    except TypeError:
        return [val]


def _parse_ob_date(raw: str) -> datetime.date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _base_ingredient(ing: str) -> str:
    tokens = [t for t in re.split(r"[^A-Z0-9]+", (ing or "").upper()) if t]
    while len(tokens) > 1 and tokens[-1] in SALT_TOKENS:
        tokens.pop()
    return " ".join(tokens)


def _split_ob_ingredients(raw_ing: str) -> list[str]:
    return [part.strip().upper() for part in (raw_ing or "").split(";") if part.strip()]


class OrangeBookIndex:
    """Dosage-form-aware FDA Orange Book index."""

    def __init__(
        self,
        ob_dir: str | Path = "private/orange_book",
        cutoff_date: datetime.date | None = None,
    ) -> None:
        self.ob_dir = Path(ob_dir)
        self.cutoff_date = cutoff_date or datetime.date.today()
        self.available = (self.ob_dir / "products.txt").exists()
        self.products_by_ing: dict[str, list[dict]] = {}
        self.active_combo_sets: list[tuple[set[str], str]] = []
        self.active_patents_by_appl: dict[str, list[dict]] = {}
        self.active_excl_by_appl: dict[str, list[dict]] = {}
        if self.available:
            self._load()

    def _load(self) -> None:
        pat_path = self.ob_dir / "patent.txt"
        if pat_path.exists():
            with pat_path.open(encoding="latin-1", newline="") as f:
                for row in csv.DictReader(f, delimiter="~"):
                    exp = _parse_ob_date(row.get("Patent_Expire_Date_Text", ""))
                    if exp and exp > self.cutoff_date:
                        appl = (row.get("Appl_No") or "").strip()
                        self.active_patents_by_appl.setdefault(appl, []).append(row)

        excl_path = self.ob_dir / "exclusivity.txt"
        if excl_path.exists():
            with excl_path.open(encoding="latin-1", newline="") as f:
                for row in csv.DictReader(f, delimiter="~"):
                    exp = _parse_ob_date(row.get("Exclusivity_Date", ""))
                    if exp and exp > self.cutoff_date:
                        appl = (row.get("Appl_No") or "").strip()
                        self.active_excl_by_appl.setdefault(appl, []).append(row)

        with (self.ob_dir / "products.txt").open(encoding="latin-1", newline="") as f:
            for row in csv.DictReader(f, delimiter="~"):
                raw_ing = row.get("Ingredient") or ""
                parts = _split_ob_ingredients(raw_ing)
                if len(parts) == 1:
                    full_key = parts[0]
                    base_key = _base_ingredient(parts[0])
                    self.products_by_ing.setdefault(full_key, []).append(row)
                    if base_key != full_key:
                        self.products_by_ing.setdefault(base_key, []).append(row)
                elif len(parts) > 1 and (row.get("Type") or "").strip() in {"RX", "OTC"}:
                    bases = {_base_ingredient(p) for p in parts} | set(parts)
                    self.active_combo_sets.append((bases, (row.get("Trade_Name") or "").strip()))

    def assess_drug(self, drug_name: str) -> dict:
        if not self.available:
            return {
                "in_ob": False,
                "generic": "unknown",
                "patent_free": "unknown",
                "standard_form": "unknown",
                "detail": "orange_book_missing",
            }
        key_upper = (drug_name or "").strip().upper()
        key_base = _base_ingredient(key_upper)
        rows = self.products_by_ing.get(key_upper) or self.products_by_ing.get(key_base) or []
        if not rows:
            return {
                "in_ob": False,
                "generic": "unknown",
                "patent_free": "unknown",
                "standard_form": "unknown",
                "detail": "not_in_orange_book",
            }

        active_rows = [r for r in rows if (r.get("Type") or "").strip() in {"RX", "OTC"}]
        andas = [r for r in active_rows if (r.get("Appl_Type") or "").strip() == "A"]
        ndas = [r for r in active_rows if (r.get("Appl_Type") or "").strip() == "N"]

        generic_gate = "yes" if andas else "no"

        # Any active Drug_Substance_Flag=='Y' patent on any active NDA blocks patent_free
        ds_patents = []
        for r in ndas:
            appl = (r.get("Appl_No") or "").strip()
            for pat in self.active_patents_by_appl.get(appl, []):
                if (pat.get("Drug_Substance_Flag") or "").strip().upper() == "Y":
                    ds_patents.append(pat.get("Patent_No") or appl)

        # Evaluate patent/exclusivity status per active DF;Route
        patents_by_df: dict[str, list[str]] = {}
        for r in active_rows:
            df_route = (r.get("DF;Route") or "").strip()
            appl = (r.get("Appl_No") or "").strip()
            pats = [p.get("Patent_No") or appl for p in self.active_patents_by_appl.get(appl, [])]
            excls = [e.get("Exclusivity_Code") or appl for e in self.active_excl_by_appl.get(appl, [])]
            if pats or excls:
                patents_by_df.setdefault(df_route, []).extend(pats + excls)

        anda_dfs = {(r.get("DF;Route") or "").strip() for r in andas}
        clear_anda_dfs = [df for df in sorted(anda_dfs) if not patents_by_df.get(df)]

        if ds_patents:
            patent_free = "no"
        elif clear_anda_dfs:
            patent_free = "yes"
        elif andas or ndas:
            patent_free = "no"
        else:
            # All listings are DISCN
            patent_free = "no"

        standard_clear = [
            df
            for df in (clear_anda_dfs or sorted(anda_dfs))
            if any(h in df.upper() for h in STANDARD_DOSAGE_HINTS)
        ]
        if standard_clear:
            standard_form = "yes"
        elif clear_anda_dfs or andas:
            standard_form = "unknown"
        else:
            standard_form = "no"

        return {
            "in_ob": True,  # pragma: allowlist secret
            "generic": generic_gate,
            "patent_free": patent_free,
            "standard_form": standard_form,
            "active_andas": len(andas),
            "active_ndas": len(ndas),
            "discn_count": len(rows) - len(active_rows),
            "clear_anda_dfs": clear_anda_dfs[:3],
            "ds_patents": sorted(set(ds_patents)),
        }

    def find_active_fdc(self, drug_a: str, drug_b: str) -> str | None:
        if not self.available:
            return None
        a_keys = {(drug_a or "").strip().upper(), _base_ingredient(drug_a)}
        b_keys = {(drug_b or "").strip().upper(), _base_ingredient(drug_b)}
        for bases, trade_name in self.active_combo_sets:
            if (a_keys & bases) and (b_keys & bases):
                return trade_name or "FDA_APPROVED_FDC"
        return None


class OptimusKGIndex:
    """DrugBank -> ChEMBL mapping, cross-class check, safety flags, and MOA/target lookup."""

    def __init__(self, okg_dir: str | Path = "private/optimuskg") -> None:
        self.okg_dir = Path(okg_dir)
        self.available = (self.okg_dir / "drug.parquet").exists()
        self.db_to_chembl: dict[str, str] = {}
        self.name_to_chembl: dict[str, str] = {}
        self.drug_props: dict[str, dict] = {}
        self.gene_symbols: dict[str, str] = {}
        self.drug_targets: dict[str, list[tuple[str, str]]] = {}
        self.drug_disease_rels: dict[tuple[str, str], dict] = {}
        if self.available:
            self._load()

    def _load(self) -> None:
        import pandas as pd

        drug_df = pd.read_parquet(self.okg_dir / "drug.parquet")
        for r in drug_df.itertuples():
            cid = str(r.id)
            props = r.properties or {}
            src_ids = _as_list(props.get("source_ids"))
            # Keep richer record when duplicate ChEMBL/name entries exist
            prev = self.drug_props.get(cid)
            if prev is None or (props.get("is_approved") is not None and prev.get("is_approved") is None):
                self.drug_props[cid] = props

            nm = norm(str(props.get("name") or ""))
            if nm:
                existing_cid = self.name_to_chembl.get(nm)
                if existing_cid is None or (
                    props.get("is_approved") is True  # pragma: allowlist secret
                    and self.drug_props.get(existing_cid, {}).get("is_approved") is not True  # pragma: allowlist secret
                ):
                    self.name_to_chembl[nm] = cid

            for sid in src_ids:
                s = str(sid)
                if s.startswith("DrugBank:"):
                    db_id = s.split(":", 1)[1]
                    self.db_to_chembl[db_id] = cid

        gene_path = self.okg_dir / "gene.parquet"
        if gene_path.exists():
            gene_df = pd.read_parquet(gene_path)
            for r in gene_df.itertuples():
                p = r.properties or {}
                sym = p.get("symbol") or p.get("name") or str(r.id)
                self.gene_symbols[str(r.id)] = str(sym)

        dg_path = self.okg_dir / "drug_gene.parquet"
        if dg_path.exists():
            dg_df = pd.read_parquet(dg_path)
            adme_rels = {"ENZYME", "TRANSPORTER", "CARRIER", "SUBSTRATE"}
            pd_edges: dict[str, list[tuple[int, str, str]]] = {}
            adme_edges: dict[str, list[tuple[str, str]]] = {}
            for src_val, tgt_val, rel_val, p_val in zip(
                dg_df["from"], dg_df["to"], dg_df["relation"], dg_df["properties"]
            ):
                p = p_val or {}
                src = str(src_val)
                tgt = str(tgt_val)
                action = str(rel_val or p.get("action_type") or p.get("predicate") or "").strip().upper()
                sym = self.gene_symbols.get(tgt, tgt)
                if action in adme_rels:
                    adme_edges.setdefault(src, []).append((sym, action))
                else:
                    # Rank specific PD mechanisms ahead of generic TARGET edges
                    prio = 1 if action == "TARGET" else 0
                    pd_edges.setdefault(src, []).append((prio, sym, action))
            for src, items in pd_edges.items():
                items.sort(key=lambda x: (x[0], x[2], x[1]))
                self.drug_targets[src] = [(sym, act) for _, sym, act in items]
            for src, items in adme_edges.items():
                if src not in self.drug_targets:
                    self.drug_targets[src] = items

        dd_path = self.okg_dir / "drug_disease.parquet"
        if dd_path.exists():
            dd_df = pd.read_parquet(dd_path)
            label_indirect_sources = {"DAILY_MED", "EMA", "FDA", "ATC"}
            for src_val, tgt_val, rel_val, p_val in zip(
                dd_df["from"], dd_df["to"], dd_df["relation"], dd_df["properties"]
            ):
                p = p_val or {}
                rel = str(rel_val or "").upper()
                key = (str(src_val), str(tgt_val))
                srcs = p.get("sources") or {}
                direct = {str(x).upper() for x in _as_list(srcs.get("direct"))}
                indirect = {str(x).upper() for x in _as_list(srcs.get("indirect"))}
                entry = self.drug_disease_rels.setdefault(
                    key,
                    {"indication": False, "contraindication": False, "off_label": False},
                )
                if rel == "INDICATION" and (
                    "DRUG_CENTRAL" in direct or bool(indirect & label_indirect_sources)
                ):
                    entry["indication"] = True  # pragma: allowlist secret
                elif rel == "CONTRAINDICATION":
                    entry["contraindication"] = True  # pragma: allowlist secret
                elif rel == "OFF_LABEL_USE":
                    entry["off_label"] = True  # pragma: allowlist secret

    def resolve_chembl(self, drugbank_id: str, drug_name: str) -> str | None:
        if not self.available:
            return None
        return self.db_to_chembl.get(drugbank_id) or self.name_to_chembl.get(norm(drug_name))

    def assess_drug_disease(
        self,
        drugbank_id: str,
        drug_name: str,
        disease_ids: list[str],
    ) -> dict:
        cid = self.resolve_chembl(drugbank_id, drug_name)
        if not cid:
            return {
                "chembl_id": None,
                "cross_class": "unknown",
                "withdrawn": False,
                "black_box_warning": False,
                "contraindicated": False,
                "off_label": False,
                "moas": [],
                "targets": [],
            }
        props = self.drug_props.get(cid, {})
        moas = [str(m) for m in _as_list(props.get("mechanisms_of_action")) if m]
        targets = []
        seen_t = set()
        for sym, act in self.drug_targets.get(cid, []):
            label = f"{sym} ({act})" if act else sym
            if label not in seen_t:
                seen_t.add(label)
                targets.append(label)

        indication = False
        contraindicated = False
        off_label = False
        for did in disease_ids:
            rel = self.drug_disease_rels.get((cid, did))
            if rel:
                indication = indication or rel["indication"]
                contraindicated = contraindicated or rel["contraindication"]
                off_label = off_label or rel["off_label"]

        return {
            "chembl_id": cid,
            "cross_class": "no" if indication else "yes",
            "withdrawn": bool(props.get("has_been_withdrawn")),
            "black_box_warning": bool(props.get("black_box_warning")),
            "contraindicated": contraindicated,
            "off_label": off_label,
            "moas": moas[:3],
            "targets": targets[:5],
        }


def clinical_signal_strength(row: dict) -> tuple[str, str]:
    """Compute (gate_value, strength_label) without treating phase=0 as positive."""
    c_raw = row.get("rd_combo_max_phase", "")
    a_raw = row.get("rd_mono_a_max_phase", "")
    b_raw = row.get("rd_mono_b_max_phase", "")

    def _p(val: str) -> int:
        if val in ("", None):
            return -1
        try:
            return int(float(val))
        except (TypeError, ValueError):
            return -1

    c_p, a_p, b_p = _p(c_raw), _p(a_raw), _p(b_raw)
    has_pos = (c_p >= 1) or (a_p >= 1) or (b_p >= 1)
    has_zero_only = (not has_pos) and (c_p == 0 or a_p == 0 or b_p == 0)

    if has_pos:
        gate = "yes"
    elif has_zero_only:
        gate = "no"
    else:
        gate = "unknown"

    parts = []
    if c_p >= 0:
        parts.append(f"combo:P{c_p}")
    if a_p >= 0:
        parts.append(f"monoA:P{a_p}")
    if b_p >= 0:
        parts.append(f"monoB:P{b_p}")
    return gate, "; ".join(parts) if parts else "none"


def enrich_rows_with_gates(
    rows: list[dict],
    ob_index: OrangeBookIndex,
    okg_index: OptimusKGIndex,
    allowlist: dict[str, dict] | None = None,
) -> list[dict]:
    """Populate all 11 rank.GATES, clinical signal strength, and mechanism notes."""
    allowlist = allowlist or CURATED_SEED_MESH_ALLOWLIST
    enriched: list[dict] = []
    for row in rows:
        r = dict(row)
        cid = r.get("condition_id", "")
        entry = allowlist.get(cid, {})
        disease_ids = entry.get("optimuskg_ids", [])

        ob_a = ob_index.assess_drug(r["drug_a"])
        ob_b = ob_index.assess_drug(r["drug_b"])
        fdc = ob_index.find_active_fdc(r["drug_a"], r["drug_b"])

        okg_a = okg_index.assess_drug_disease(r.get("drug_a_id", ""), r["drug_a"], disease_ids)
        okg_b = okg_index.assess_drug_disease(r.get("drug_b_id", ""), r["drug_b"], disease_ids)

        sig_gate, sig_label = clinical_signal_strength(r)

        if ob_a["standard_form"] == "yes" and ob_b["standard_form"] == "yes":
            no_reform = "yes"
        elif ob_a["standard_form"] == "no" or ob_b["standard_form"] == "no":
            no_reform = "no"
        else:
            no_reform = "unknown"

        # Conservative human-sign-off defaults unless automated DB flags an explicit blocker
        if okg_a["withdrawn"] or okg_b["withdrawn"] or okg_a["contraindicated"] or okg_b["contraindicated"]:
            safety_gate = "no"
        else:
            safety_gate = "unknown"

        if okg_a["off_label"] or okg_b["off_label"]:
            offlabel_gate = "no"
        else:
            offlabel_gate = "unknown"

        r["generic_a"] = ob_a["generic"]
        r["generic_b"] = ob_b["generic"]
        r["patent_free_a"] = ob_a["patent_free"]
        r["patent_free_b"] = ob_b["patent_free"]
        r["no_reformulation"] = no_reform
        r["burden_verified"] = "yes" if cid in allowlist else "unknown"
        r["cross_class_a"] = okg_a["cross_class"]
        r["cross_class_b"] = okg_b["cross_class"]
        r["clinical_signal"] = sig_gate
        r["safety_acceptable"] = safety_gate
        r["not_common_offlabel"] = offlabel_gate

        r["approved_fdc_in_ob"] = fdc or ""
        r["clinical_signal_strength"] = sig_label

        flags = []
        if fdc:
            flags.append(f"active_OB_FDC={fdc}")
        if okg_a["withdrawn"] or okg_b["withdrawn"]:
            flags.append("OptimusKG_withdrawn")
        if okg_a["contraindicated"] or okg_b["contraindicated"]:
            flags.append("OptimusKG_contraindicated")
        if okg_a["off_label"] or okg_b["off_label"]:
            flags.append("OptimusKG_off_label")
        if okg_a["black_box_warning"]:
            flags.append(f"{r['drug_a']}:BBW")
        if okg_b["black_box_warning"]:
            flags.append(f"{r['drug_b']}:BBW")
        r["automated_flags"] = "; ".join(flags)

        def _fmt_mech(name: str, info: dict) -> str:
            tgts = ", ".join(info["targets"][:3]) if info["targets"] else "no_okg_targets"
            if info["moas"]:
                return f"{name}: {', '.join(info['moas'])} ({tgts})"
            return f"{name}: {tgts}"

        r["mechanism_notes"] = f"{_fmt_mech(r['drug_a'], okg_a)} || {_fmt_mech(r['drug_b'], okg_b)}"

        # Ensure provenance is non-empty for DRACO-backed rows if RD had no merged refs
        if not r.get("evidence_urls") and r.get("source"):
            r["evidence_urls"] = f"draco:{r['source']}"

        r["gates_passed"] = sum(1 for g in GATES if r.get(g) == "yes")
        r["gates_failed"] = sum(1 for g in GATES if r.get(g) == "no")
        r["gates_unknown"] = sum(1 for g in GATES if r.get(g) not in ("yes", "no"))
        enriched.append(r)

    return enriched
