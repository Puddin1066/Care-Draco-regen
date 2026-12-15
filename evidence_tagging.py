"""Hard gate on trial-registry evidence: an NCT identifier may drive a ranking change only if it is tagged.

Trial records (curated, or ingested from AACT) must carry four required fields before they can affect rank:
  pair (both drug names), indication (MeSH ID), phase, and outcome.
A record missing any of the four is *incomplete*: labeled as such and excluded from rank influence.

A complete trial is *qualified* for a candidate pair on a disease only if its tag also records
  (1) both drugs of the pair,
  (2) the specific indication (MeSH ID), and
  (3) whether it tested the combination or each drug alone (`design`).
Every other cited NCT is *circumstantial* (untagged, wrong drug or wrong indication): it stays visible in the audit
columns but is excluded from the clinical-signal credit that moves rank, and a ranking change driven by it is blocked.

Tags live in `evidence_tags/nct_tags.json` (curated by a human; an empty registry means everything is circumstantial).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from drug_names import SALT_TOKENS
from gates_enrichment import clinical_signal_strength
from rank import GATES, assess

TAGS_PATH = Path("evidence_tags/nct_tags.json")
DESIGNS = ("combination", "each_alone")
QUALIFIED, CIRCUMSTANTIAL, INCOMPLETE = "qualified", "circumstantial", "incomplete"
REQUIRED_FIELDS = ("pair", "indication", "phase", "outcome")
MISSING_OUTCOME = {"", "unknown", "unknown:not_computed", "n/a", "na", "none", "not reported", "null"}
NCT_RE = re.compile(r"NCT\d{8}")
EVIDENCE_COLUMNS = ("rd_combo_refs", "rd_mono_refs", "evidence_urls")
PHASE_COLUMNS = ("rd_combo_max_phase", "rd_mono_a_max_phase", "rd_mono_b_max_phase")
MESH_RE = re.compile(r"^D\d{6}$")


class TagError(ValueError):
    """A tag entry is malformed (it would otherwise silently qualify evidence)."""


class RankChangeBlocked(RuntimeError):
    """A proposed ranking change is driven by evidence that is not fully tagged."""

    def __init__(self, message: str, circumstantial: dict[str, list[str]]):
        super().__init__(message)
        self.circumstantial = circumstantial


def canon_drug(name: str) -> str:
    tokens = [t for t in re.split(r"[^A-Z0-9]+", (name or "").upper()) if t]
    while len(tokens) > 1 and tokens[-1] in SALT_TOKENS:
        tokens.pop()
    return " ".join(tokens)


@dataclass(frozen=True)  # pragma: allowlist secret
class TrialTag:
    nct_id: str
    drugs: frozenset[str]
    mesh_ids: frozenset[str]
    design: str
    phase: int | None
    outcome: str
    source: str
    curated_by: str

    @property
    def missing_fields(self) -> list[str]:
        missing = []
        if len(self.drugs) < 2:
            missing.append("pair")
        if not self.mesh_ids or any(not MESH_RE.match(m) for m in self.mesh_ids):
            missing.append("indication")
        if self.phase is None:
            missing.append("phase")
        if self.outcome.strip().casefold() in MISSING_OUTCOME:
            missing.append("outcome")
        return missing


@dataclass(frozen=True)  # pragma: allowlist secret
class Verdict:
    nct_id: str
    label: str
    reason: str
    tag: TrialTag | None = None

    @property
    def qualified(self) -> bool:
        return self.label == QUALIFIED


def parse_tag(nct_id: str, raw: dict) -> TrialTag:
    """Parse a trial record. Missing pair/indication/phase/outcome load as an *incomplete* tag, not an error."""
    if not NCT_RE.fullmatch(nct_id):
        raise TagError(f"{nct_id}: not an NCT identifier")
    if raw.get("design") not in DESIGNS:
        raise TagError(f"{nct_id}: design must be one of {DESIGNS} (got {raw.get('design')!r})")
    if not raw.get("source") or not raw.get("curated_by"):
        raise TagError(f"{nct_id}: tag needs a source citation and curated_by")
    try:
        phase = int(raw["phase"])
    except (KeyError, TypeError, ValueError):
        phase = None
    return TrialTag(
        nct_id,
        frozenset(canon_drug(d) for d in raw.get("drugs", []) if canon_drug(d)),
        frozenset(raw.get("mesh_ids", [])),
        raw["design"],
        phase,
        str(raw.get("outcome") or ""),
        raw["source"],
        raw["curated_by"],
    )


def load_tags(path: str | Path = TAGS_PATH) -> dict[str, TrialTag]:
    path = Path(path)
    if not path.exists():
        return {}
    trials = json.loads(path.read_text(encoding="utf-8")).get("trials", {})
    return {nct: parse_tag(nct, raw) for nct, raw in trials.items()}


def nct_ids(*cells: str) -> list[str]:
    seen: dict[str, None] = {}
    for cell in cells:
        for nct in NCT_RE.findall(cell or ""):
            seen.setdefault(nct)
    return list(seen)


def classify(nct_id: str, drug_a: str, drug_b: str, mesh_id: str, tags: dict[str, TrialTag]) -> Verdict:
    tag = tags.get(nct_id)
    if tag is None:
        return Verdict(nct_id, CIRCUMSTANTIAL, "untagged")
    if tag.missing_fields:
        return Verdict(nct_id, INCOMPLETE, f"missing {', '.join(tag.missing_fields)}", tag)
    missing = [d for d in (drug_a, drug_b) if canon_drug(d) not in tag.drugs]
    if missing:
        return Verdict(nct_id, CIRCUMSTANTIAL, f"tag lacks drug(s): {', '.join(missing)}", tag)
    if mesh_id not in tag.mesh_ids:
        return Verdict(nct_id, CIRCUMSTANTIAL, f"tag indication {sorted(tag.mesh_ids)} does not include {mesh_id}", tag)
    return Verdict(nct_id, QUALIFIED, f"{tag.design} P{tag.phase}", tag)


def row_verdicts(row: dict, tags: dict[str, TrialTag]) -> dict[str, Verdict]:
    return {
        nct: classify(nct, row.get("drug_a", ""), row.get("drug_b", ""), row.get("condition_id", ""), tags)
        for nct in nct_ids(*(row.get(c, "") for c in EVIDENCE_COLUMNS))
    }


def _max_phase(verdicts: Iterable[Verdict], design: str) -> str:
    phases = [v.tag.phase for v in verdicts if v.qualified and v.tag.design == design]
    return str(max(phases)) if phases else ""


def gate_row(row: dict, tags: dict[str, TrialTag]) -> dict:
    """Copy of `row` whose trial-derived clinical credit comes only from qualified NCTs.

    Ungated phases are kept in `*_ungated` columns; gates_* counts are recomputed from rank.GATES because the sort
    key reads the stored counts.
    """
    verdicts = row_verdicts(row, tags)
    combo_ncts = set(nct_ids(row.get("rd_combo_refs", "")))
    mono_ncts = set(nct_ids(row.get("rd_mono_refs", "")))
    out = dict(row)
    for col in PHASE_COLUMNS:
        out[f"{col}_ungated"] = row.get(col, "")
    out["rd_combo_max_phase"] = _max_phase((v for n, v in verdicts.items() if n in combo_ncts), "combination")
    mono_phase = _max_phase((v for n, v in verdicts.items() if n in mono_ncts), "each_alone")
    out["rd_mono_a_max_phase"] = out["rd_mono_b_max_phase"] = mono_phase
    out["nct_qualified"] = " | ".join(n for n, v in verdicts.items() if v.qualified)
    out["nct_circumstantial"] = " | ".join(f"{n} ({v.reason})" for n, v in verdicts.items() if v.label == CIRCUMSTANTIAL)
    out["nct_incomplete"] = " | ".join(f"{n} ({v.reason})" for n, v in verdicts.items() if v.label == INCOMPLETE)
    signal, strength = clinical_signal_strength(out)
    out["clinical_signal"], out["clinical_signal_strength"] = signal, strength
    out["gates_passed"] = sum(1 for g in GATES if out.get(g) == "yes")
    out["gates_failed"] = sum(1 for g in GATES if out.get(g) == "no")
    out["gates_unknown"] = len(GATES) - out["gates_passed"] - out["gates_failed"]
    return out


def default_sort_key() -> Callable[[dict], tuple]:
    from run_pipeline import _ranking_sort_key

    return _ranking_sort_key


def rank_rows(rows: list[dict], sort_key: Callable[[dict], tuple] | None = None) -> list[dict]:
    key = sort_key or default_sort_key()
    scored = []
    for r in rows:
        status, score, reason = assess(r)
        scored.append(dict(r, status=status, regen_score=score, reason=reason))
    return sorted(scored, key=key, reverse=True)  # pragma: allowlist secret


def gated_ranking(rows: list[dict], tags: dict[str, TrialTag], sort_key=None) -> list[dict]:
    return rank_rows([gate_row(r, tags) for r in rows], sort_key)


def _id(r: dict) -> tuple[str, str, str]:
    return r.get("condition_id", ""), r.get("drug_a", ""), r.get("drug_b", "")


def _evidence_signature(r: dict) -> tuple:
    return tuple(r.get(c, "") for c in EVIDENCE_COLUMNS + PHASE_COLUMNS)


def check_rank_change(
    before: list[dict],
    after: list[dict],
    tags: dict[str, TrialTag],
    sort_key=None,
    scope: str = "drivers",
) -> list[tuple[str, str, str]]:
    """Raise RankChangeBlocked unless every row driving the change cites only qualified NCTs.

    A driver is a row whose rank position changed and whose own trial evidence changed. scope="all" is the strict
    form: every NCT cited anywhere in `after` must be tagged and qualified.
    """
    pos_before = {_id(r): i for i, r in enumerate(rank_rows(before, sort_key))}
    pos_after = {_id(r): i for i, r in enumerate(rank_rows(after, sort_key))}
    sig_before = {_id(r): _evidence_signature(r) for r in before}
    after_by_id = {_id(r): r for r in after}
    if scope == "all":
        suspects = list(after_by_id)
    else:
        suspects = [
            k for k in after_by_id
            if pos_before.get(k) != pos_after[k] and sig_before.get(k) != _evidence_signature(after_by_id[k])
        ]
    blocked: dict[str, list[str]] = {}
    for k in suspects:
        bad = [f"{n} ({v.label}: {v.reason})" for n, v in row_verdicts(after_by_id[k], tags).items() if not v.qualified]
        if bad:
            blocked[" / ".join(k)] = bad
    if blocked:
        detail = "; ".join(f"{who}: {', '.join(ncts)}" for who, ncts in blocked.items())
        raise RankChangeBlocked(f"ranking change blocked: circumstantial NCT evidence drives it -> {detail}", blocked)
    return suspects


def audit(rows: list[dict], tags: dict[str, TrialTag]) -> list[dict]:
    return [
        {"condition_id": r.get("condition_id"), "pair": f"{r.get('drug_a')} + {r.get('drug_b')}", "nct": n,
         "label": v.label, "reason": v.reason}
        for r in rows for n, v in row_verdicts(r, tags).items()
    ]


def draft_tag_from_ctgov(record: dict, drug_a: str, drug_b: str) -> dict:
    """Suggest a tag from a ClinicalTrials.gov v2 study record. A draft only: a human adds outcome, source and curated_by and files it."""
    proto = record.get("protocolSection", {})
    arms = proto.get("armsInterventionsModule", {}).get("armGroups", [])
    a, b = canon_drug(drug_a), canon_drug(drug_b)

    def arm_drugs(arm: dict) -> set[str]:
        names = {re.sub(r"^[A-Za-z ]+:\s*", "", n) for n in arm.get("interventionNames", [])}
        return {d for d in (a, b) if any(d in canon_drug(n) for n in names)}

    per_arm = [arm_drugs(arm) for arm in arms]
    if any({a, b} <= s for s in per_arm):
        design = "combination"
    elif any(a in s for s in per_arm) and any(b in s for s in per_arm):
        design = "each_alone"
    else:
        design = ""
    meshes = record.get("derivedSection", {}).get("conditionBrowseModule", {}).get("meshes", [])
    phases = proto.get("designModule", {}).get("phases", [])
    phase = max((int(re.sub(r"\D", "", p) or 0) for p in phases if re.search(r"\d", p)), default=0)
    return {
        "drugs": [drug_a, drug_b] if design else [],
        "mesh_ids": [m["id"] for m in meshes if MESH_RE.match(m.get("id", ""))],
        "design": design,
        "phase": phase,
        "outcome": "",
        "source": f"https://clinicaltrials.gov/study/{proto.get('identificationModule', {}).get('nctId', '')}",
        "curated_by": "",
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Audit NCT evidence tagging for a pair on a disease.")
    p.add_argument("--evidence", default="private/evidence.csv")
    p.add_argument("--tags", default=str(TAGS_PATH))
    p.add_argument("--condition", required=True, help="MeSH id, e.g. D003920")  # pragma: allowlist secret
    p.add_argument("--pair", required=True, help="'DrugA,DrugB'")  # pragma: allowlist secret
    a = p.parse_args(argv)
    want = {canon_drug(x) for x in a.pair.split(",")}
    with open(a.evidence, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f)
                if r["condition_id"] == a.condition and {canon_drug(r["drug_a"]), canon_drug(r["drug_b"])} == want]
    tags = load_tags(a.tags)
    report = audit(rows, tags)
    json.dump(report, sys.stdout, indent=2)
    print()
    return 0 if report and all(x["label"] == QUALIFIED for x in report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
