"""Inferred disease-signature reversal from LINCS L1000 consensus drug signatures.

Real reversal of a disease-specific expression signature by a *combination* needs a
measured pair signature, which LINCS does not provide for these pairs. The closest
defensible construction available from public LINCS data is used instead:

* monotherapy signatures: LINCS L1000 consensus up/down gene sets (Enrichr mirror)
* disease signatures: human GEO disease-vs-control up/down gene sets (Enrichr mirror)
* combination signature: union of the two monotherapy signatures (ADDITIVITY ASSUMED).
  Genes the two drugs push in opposite directions are dropped and counted.

Every combination result is labeled INFERRED, never measured. Anything that cannot be
computed is reported as `unknown:not_computed (...)`, never as zero and never as
"no effect".
"""
from __future__ import annotations

import bisect
import hashlib
import json
import math
import re
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from evidence_states import NOT_SUPPORTIVE, SUPPORTIVE, UNKNOWN, unknown
from drug_names import normalize as _drug_key
from drug_names import strip_salts as _strip_salts

ENRICHR_LIB_URL = "https://maayanlab.cloud/Enrichr/geneSetLibrary?mode=text&libraryName={}"
DRUG_LIB = "LINCS_L1000_Chem_Pert_Consensus_Sigs"
DISEASE_UP_LIB = "Disease_Perturbations_from_GEO_up"
DISEASE_DOWN_LIB = "Disease_Perturbations_from_GEO_down"

REVERSAL_METHOD = (
    "INFERRED reversal (not measured): pair signature = union of monotherapy LINCS L1000 "
    "consensus up/down gene sets, additivity assumed, opposing genes dropped; score = log2 "
    "ratio of fold-enrichment of reversal overlap vs concordant overlap against human GEO "
    "disease up/down sets; percentile is vs all LINCS single-drug scores for the same disease signature"
)

# condition_id -> substrings that must appear in a human GEO disease-signature term.
# Absent keys mean no defensible human signature exists in the library.
DISEASE_SIGNATURE_PATTERNS: dict[str, tuple[str, ...]] = {
    "D000544": ("alzheimer",),
    "D020370": ("osteoarthritis",),
    "D003920": ("diabetes mellitus",),
    "D003924": ("type 2 diabetes mellitus",),
    "D010300": ("parkinson",),
    "D002292": ("renal cell carcinoma",),
}
ABSENT_SIGNATURE_REASONS: dict[str, str] = {
    "D006333": "no human heart-failure signature in GEO disease library (cardiomyopathy is a different disease)",
    "D007676": "no human chronic kidney disease signature in GEO disease library",
    "D051436": "no human chronic kidney disease signature in GEO disease library",
    "D000437": "no human alcohol-use-disorder signature in GEO disease library",
}

EXCLUDE_TERM_TOKENS = ("kidney", "nephropathy", "retinopathy", "neuropathy", "gestational", "obesity")
MIN_SIGNATURE_GENES = 10
MIN_TERM_FRACTION = 0.25
SUPPORT_PERCENTILE = 0.90
PSEUDOCOUNT = 0.5


class LincsUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)  # pragma: allowlist secret
class Signature:
    up: frozenset
    down: frozenset
    label: str = ""

    def __bool__(self) -> bool:
        return bool(self.up or self.down)


def _parse_library(text: str) -> dict[str, frozenset]:
    out = {}
    for line in text.splitlines():
        parts = line.rstrip("\n").split("\t")
        if len(parts) > 2 and parts[0]:
            out[parts[0]] = frozenset(g for g in parts[2:] if g)
    return out


def fetch_library(name: str, cache_dir: Path, fetcher=None, sleep_s: float = 0.5) -> tuple[str, dict]:
    """Return (text, manifest_entry). `fetcher(url) -> str` is injectable for tests."""
    cache_dir.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret
    path = cache_dir / f"{name}.txt"
    url = ENRICHR_LIB_URL.format(quote(name))
    if not path.exists():
        time.sleep(sleep_s)
        try:
            text = (fetcher or _http_text)(url)
        except Exception as e:  # network/HTTP failure is reported, not hidden
            raise LincsUnavailable(f"{name}: {e}") from e
        path.write_text(text)
    text = path.read_text()
    entry = {
        "library": name,
        "url": url,
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "bytes": len(text),
        "cached_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(path.stat().st_mtime)),
    }
    return text, entry


def _http_text(url: str) -> str:
    req = Request(url, headers={"User-Agent": "Care-Draco-regen/0.1 (research)"})
    with urlopen(req, timeout=120) as resp:
        return resp.read().decode("utf-8", errors="replace")


def reversal_score(drug: Signature, disease: Signature, universe: int) -> tuple[float, int, int]:
    """log2 ratio of fold enrichments: reversal overlap vs concordant overlap."""
    rev = len(drug.up & disease.down) + len(drug.down & disease.up)
    conc = len(drug.up & disease.up) + len(drug.down & disease.down)
    exp_rev = (len(drug.up) * len(disease.down) + len(drug.down) * len(disease.up)) / universe
    exp_conc = (len(drug.up) * len(disease.up) + len(drug.down) * len(disease.down)) / universe
    fe_rev = (rev + PSEUDOCOUNT) / (exp_rev + PSEUDOCOUNT)
    fe_conc = (conc + PSEUDOCOUNT) / (exp_conc + PSEUDOCOUNT)
    return math.log2(fe_rev / fe_conc), rev, conc


def combine_additive(a: Signature, b: Signature) -> tuple[Signature, int]:
    """Additive union of two monotherapy signatures; returns (signature, n_conflicting_genes)."""
    up, down = a.up | b.up, a.down | b.down
    conflict = up & down
    return Signature(frozenset(up - conflict), frozenset(down - conflict), f"{a.label}+{b.label}"), len(conflict)


def build_disease_signature(
    terms_up: dict[str, frozenset],
    terms_down: dict[str, frozenset],
    patterns: tuple[str, ...],
    universe: frozenset,
) -> tuple[Signature | None, int]:
    """Consensus over matching human GEO terms: genes in >= max(1, 25%) of terms."""
    terms = [
        t for t in terms_up
        if t in terms_down
        and " human " in t.lower()
        and any(p in t.lower() for p in patterns)
        and not any(x in t.lower() for x in EXCLUDE_TERM_TOKENS)
    ]
    if not terms:
        return None, 0
    need = max(1, math.ceil(MIN_TERM_FRACTION * len(terms)))
    up_c = Counter(g for t in terms for g in terms_up[t] if g in universe)
    down_c = Counter(g for t in terms for g in terms_down[t] if g in universe)
    up = {g for g, c in up_c.items() if c >= need}
    down = {g for g, c in down_c.items() if c >= need}
    conflict = up & down
    sig = Signature(frozenset(up - conflict), frozenset(down - conflict), f"{len(terms)} human GEO terms")
    return sig, len(terms)


class LincsReversalIndex:
    def __init__(self, drug_sets_up, drug_sets_down, disease_terms_up, disease_terms_down, manifest=None):
        """`drug_sets_*`: {drug term -> gene set}; term text is '<name> <cell/dose info>' or the plain name."""
        self.manifest = manifest or []
        ups, downs = {}, {}
        for term, genes in drug_sets_up.items():
            ups[_drug_key(re.sub(r"\s+up$", "", term, flags=re.I))] = genes
        for term, genes in drug_sets_down.items():
            downs[_drug_key(re.sub(r"\s+down$", "", term, flags=re.I))] = genes
        self.drugs = {
            k: Signature(ups.get(k, frozenset()), downs.get(k, frozenset()), k)
            for k in set(ups) | set(downs)
        }
        self.universe = frozenset(g for s in self.drugs.values() for g in s.up | s.down)
        self._disease_cache: dict[str, tuple] = {}
        self._disease_terms = (disease_terms_up, disease_terms_down)
        self._background: dict[str, list[float]] = {}

    @classmethod
    def from_enrichr(cls, cache_dir: str | Path = "private/lincs", fetcher=None) -> "LincsReversalIndex":
        cache_dir = Path(cache_dir)
        drug_text, m1 = fetch_library(DRUG_LIB, cache_dir, fetcher)
        up_text, m2 = fetch_library(DISEASE_UP_LIB, cache_dir, fetcher)
        down_text, m3 = fetch_library(DISEASE_DOWN_LIB, cache_dir, fetcher)
        drug_sets = _parse_library(drug_text)
        d_up = {k: v for k, v in drug_sets.items() if k.lower().endswith(" up")}
        d_down = {k: v for k, v in drug_sets.items() if k.lower().endswith(" down")}
        return cls(d_up, d_down, _parse_library(up_text), _parse_library(down_text), [m1, m2, m3])

    def lookup_drug(self, name: str) -> Signature | None:
        for key in (_drug_key(name), _strip_salts(name)):
            sig = self.drugs.get(key)
            if sig and sig:
                return sig
        return None

    def disease_signature(self, condition_id: str):
        """-> (Signature | None, n_terms, reason_if_none)."""
        if condition_id in self._disease_cache:
            return self._disease_cache[condition_id]
        if condition_id in ABSENT_SIGNATURE_REASONS:
            res = (None, 0, ABSENT_SIGNATURE_REASONS[condition_id])
        elif condition_id not in DISEASE_SIGNATURE_PATTERNS:
            res = (None, 0, "no disease-signature mapping defined for this condition")
        else:
            sig, n = build_disease_signature(
                *self._disease_terms, DISEASE_SIGNATURE_PATTERNS[condition_id], self.universe
            )
            if sig is None:
                res = (None, 0, "no matching human GEO terms")
            elif len(sig.up) < MIN_SIGNATURE_GENES or len(sig.down) < MIN_SIGNATURE_GENES:
                res = (None, n, f"disease signature too small (up={len(sig.up)}, down={len(sig.down)})")
            else:
                res = (sig, n, "")
        self._disease_cache[condition_id] = res
        return res

    def _background_scores(self, condition_id: str, sig: Signature) -> list[float]:
        if condition_id not in self._background:
            n = len(self.universe)
            self._background[condition_id] = sorted(
                reversal_score(d, sig, n)[0] for d in self.drugs.values() if d
            )
        return self._background[condition_id]

    def percentile(self, condition_id: str, sig: Signature, score: float) -> float:
        bg = self._background_scores(condition_id, sig)
        return bisect.bisect_right(bg, score) / len(bg)

    def score_pair(self, condition_id: str, drug_a: str, drug_b: str) -> dict:
        """All reversal fields for one pair. Unknowns are explicit strings, never 0."""
        out = {
            "reversal_kind": UNKNOWN,
            "reversal_method": REVERSAL_METHOD,
            "reversal_score": UNKNOWN,
            "reversal_percentile_vs_lincs": UNKNOWN,
            "reversal_support": UNKNOWN,
            "reversal_a_score": UNKNOWN,
            "reversal_b_score": UNKNOWN,
            "reversal_overlap_reversing": UNKNOWN,
            "reversal_overlap_concordant": UNKNOWN,
            "reversal_conflicting_genes": UNKNOWN,
            "reversal_disease_signature": UNKNOWN,
        }
        dsig, n_terms, why = self.disease_signature(condition_id)
        if dsig is None:
            out["reversal_status"] = unknown(f"disease signature: {why}")
            return out
        out["reversal_disease_signature"] = f"{dsig.label}; up={len(dsig.up)} down={len(dsig.down)}"
        sig_a, sig_b = self.lookup_drug(drug_a), self.lookup_drug(drug_b)
        n = len(self.universe)
        for key, sig in (("reversal_a_score", sig_a), ("reversal_b_score", sig_b)):
            if sig is not None:
                out[key] = f"{reversal_score(sig, dsig, n)[0]:.3f}"
        missing = [nm for nm, s in ((drug_a, sig_a), (drug_b, sig_b)) if s is None]
        if missing:
            out["reversal_status"] = unknown("no LINCS consensus signature for " + ", ".join(missing))
            return out
        combo, conflicts = combine_additive(sig_a, sig_b)
        score, rev, conc = reversal_score(combo, dsig, n)
        pct = self.percentile(condition_id, dsig, score)
        out.update(
            reversal_status="computed",
            reversal_kind="inferred_additive_monotherapy_union",
            reversal_score=f"{score:.3f}",
            reversal_percentile_vs_lincs=f"{pct:.3f}",
            reversal_support=SUPPORTIVE if (score > 0 and pct >= SUPPORT_PERCENTILE) else NOT_SUPPORTIVE,
            reversal_overlap_reversing=str(rev),
            reversal_overlap_concordant=str(conc),
            reversal_conflicting_genes=str(conflicts),
        )
        return out


def annotate_rows(rows: list[dict], index: LincsReversalIndex | None, why_missing: str = "") -> list[dict]:
    """Add reversal columns to evidence rows; index=None marks every row unknown."""
    out = []
    for r in rows:
        if index is None:
            fields = {k: UNKNOWN for k in (
                "reversal_kind", "reversal_score", "reversal_percentile_vs_lincs", "reversal_support",
                "reversal_a_score", "reversal_b_score", "reversal_overlap_reversing",
                "reversal_overlap_concordant", "reversal_conflicting_genes", "reversal_disease_signature",
            )}
            fields.update(reversal_method=REVERSAL_METHOD, reversal_status=unknown(why_missing or "LINCS unavailable"))
        else:
            fields = index.score_pair(r.get("condition_id", ""), r.get("drug_a", ""), r.get("drug_b", ""))
        out.append({**r, **fields})
    return out
