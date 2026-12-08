"""Women's-health PrimeKG diseases and the 25 DRACO condition names.

The node filter keeps gynecological, obstetric, breast, and menopause disease
names, then drops the false matches named in the standing instruction.
Eustachian salpingitis and cervical vertebral, spine, or rib names are the
same kind of false match as cervical esophagus, so they are dropped too.
Leiomyoma is dropped only as a whole word, so lymphangioleiomyomatosis stays.
"""

import csv
import re

YES = 1 == 1
NO = 1 == 0

DRACO_TABLE_URL = (
    "https://raw.githubusercontent.com/jke20/DRACO-DRug-combinAtion-for-COnditions/"
    "main/final_result_tables_mapping/top_3_triplets_per_condition_w_names.csv"
)

CONDITIONS = (
    "malignant neoplasm of breast",
    "osteoporosis, postmenopausal",
    "endometrial neoplasms",
    "uterine neoplasms",
    "neoplasm, ovarian",
    "triple negative breast neoplasms",
    "carcinoma, endometrioid",
    "endometrial hyperplasia",
    "vulvar neoplasms",
    "polycystic ovary syndrome",
    "uterine cervical neoplasm",
    "endometriosis",
    "fallopian tube neoplasms",
    "endometritis",
    "adnexitis",
    "ovarian diseases",
    "uterine diseases",
    "breast diseases",
    "hemorrhage, uterine",
    "vulvar diseases",
    "uterine cervical incompetence",
    "dysplasia, cervical",
    "carcinoma, ovarian epithelial",
    "cervix diseases",
    "adnexal diseases",
)

_PATTERNS = (
    r"endometri",
    r"\bovar(?:y|ies|ian|ii)\b",
    r"\buterin",
    r"\buterus\b",
    r"\bfallopian\b",
    r"\bvulva",
    r"vagina",
    r"vaginal",
    r"vaginitis",
    r"vaginosis",
    r"menopaus",
    r"preeclamp",
    r"\beclampsia\b",
    r"gestational",
    r"\bpregnan",
    r"postpartum",
    r"\bobstetric",
    r"\bplacenta",
    r"miscarriage",
    r"fibroid",
    r"polycystic ovary",
    r"\bpcos\b",
    r"amenorrh",
    r"dysmenorrh",
    r"menorrhagia",
    r"oligomenorrh",
    r"gynec",
    r"gynaec",
    r"\badnex",
    r"bartholin",
    r"hydatidiform",
    r"mullerian",
    r"müllerian",
    r"mastitis",
    r"\blactation\b",
    r"puerper",
    r"salping",
    r"oophor",
    r"hysterectom",
    r"myometri",
    r"female infertility",
    r"\bbreasts?\b",
    r"\bmammary\b",
    r"pelvic inflammatory",
    r"lymphangioleiomyomatosis",
    r"\bcervix\b",
    r"cervicit",
    r"endocervi",
    r"exocervi",
    r"\bturner syndrome\b",
    r"cervical incompetence",
    r"\bcervical\b.{0,30}(?:cancer|carcinoma|neoplasm|intraepithelial|dysplasia|tumor|tumour)",
    r"(?:cancer|carcinoma|neoplasm|intraepithelial|dysplasia|tumor|tumour).{0,30}\bcervical\b",
)
_COMPILED = tuple(re.compile(p) for p in _PATTERNS)
_LEIO_OK = ("uterin", "uterus", "cervix", "cervical", "vagin", "vulva", "fallopian", "ovar", "endometr")
_STOP = {"of", "the", "and", "with", "a", "an", "in", "to", "for"}
_CANCER = {"neoplasm", "neoplasia", "cancer", "carcinoma", "tumor", "tumour"}
_SYN = {
    "neoplasm": _CANCER,
    "neoplasia": _CANCER,
    "cancer": _CANCER,
    "carcinoma": _CANCER,
    "tumor": _CANCER,
    "tumour": _CANCER,
    "disease": {"disease", "disorder"},
    "hemorrhage": {"hemorrhage", "haemorrhage", "bleeding"},
    "dysplasia": {"dysplasia", "intraepithelial"},
}
_SINGULAR = _CANCER | {"disease", "disorder"}


def is_womens_health_disease(name):
    text = name.lower()
    if "wilson-turner" in text or "wilson turner" in text:
        return NO
    if "cervical esophagus" in text or "cervical oesophagus" in text:
        return NO
    if "cervical vertebral" in text or "cervical spine" in text or "cervical rib" in text:
        return NO
    if "invaginat" in text:
        return NO
    if re.search(r"\btest(?:icular|is)\b", text):
        return NO
    if "male breast" in text:
        return NO
    if "eustachian" in text:
        return NO
    if not any(p.search(text) for p in _COMPILED):
        return NO
    if re.search(r"\bleiomyomas?\b", text) and not any(s in text for s in _LEIO_OK):
        return NO
    if "choriocarcinoma" in text:
        organ = any(s in text for s in ("ovar", "uter", "placenta", "cervix", "fallopian", "vagin"))
        gestational = "gestational" in text and "non-gestational" not in text
        if not organ and not gestational:
            return NO
    if "inflammatory fibroid" in text and "gastrointestinal" in text:
        return NO
    return YES


def select_nodes(rows):
    chosen = []
    for row in rows:
        if row.get("node_type") != "disease":
            continue
        if row.get("node_source") not in ("MONDO", "MONDO_grouped"):
            continue
        if is_womens_health_disease(row["node_name"]):
            chosen.append(row)
    chosen.sort(key=lambda row: int(row["node_index"]))
    return chosen


def read_nodes(path):
    with open(path, newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def _tokens(text):
    cleaned = re.sub(r"[^a-z0-9]+", " ", text.lower().replace(",", " "))
    out = []
    for tok in cleaned.split():
        if tok in _STOP:
            continue
        if tok.endswith("s") and tok[:-1] in _SINGULAR:
            tok = tok[:-1]
        out.append(tok)
    return out


def _query_tokens(condition):
    toks = _tokens(condition)
    if "malignant" in toks and any(tok in _CANCER for tok in toks):
        toks = [tok for tok in toks if tok != "malignant"]
    if "uterine" in toks and any(tok in ("cervical", "cervix") for tok in toks):
        toks = [tok for tok in toks if tok != "uterine"]
    return toks


def _has_token(tok, node_toks):
    if tok in node_toks:
        return YES
    alts = _SYN.get(tok)
    if alts and any(alt in node_toks for alt in alts):
        return YES
    if tok == "cervical" and "cervix" in node_toks:
        return YES
    if tok == "cervix" and "cervical" in node_toks:
        return YES
    if tok == "ovarian" and ("ovary" in node_toks or "ovaries" in node_toks):
        return YES
    if tok == "uterine" and "uterus" in node_toks:
        return YES
    if tok == "vulvar" and "vulva" in node_toks:
        return YES
    return NO


def _rejected_adnexal(name):
    text = name.lower()
    return any(bit in text for bit in ("eye", "orbital", "ocular", "salivary", "sweat"))


def map_conditions(nodes, conditions=CONDITIONS):
    """Name-match each DRACO condition onto PrimeKG nodes. Unmatched stays unmatched."""
    prepared = [(row, set(_tokens(row["node_name"]))) for row in nodes]
    mapped = []
    for condition in conditions:
        query = _query_tokens(condition)
        hits = []
        for row, node_toks in prepared:
            if condition == "adnexal diseases" and _rejected_adnexal(row["node_name"]):
                continue
            if all(_has_token(tok, node_toks) for tok in query):
                hits.append(row)
        if not hits:
            mapped.append({
                "draco_condition": condition,
                "node_index": "",
                "node_id": "",
                "node_source": "",
                "node_name": "",
                "match": "unmatched",
            })
            continue
        for row in hits:
            mapped.append({
                "draco_condition": condition,
                "node_index": row["node_index"],
                "node_id": row["node_id"],
                "node_source": row["node_source"],
                "node_name": row["node_name"],
                "match": "name",
            })
    return mapped


def write_tsv(path, rows, fieldnames):
    with open(path, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, delimiter="\t", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


NODE_FIELDS = ("node_index", "node_id", "node_type", "node_name", "node_source")
MAP_FIELDS = ("draco_condition", "node_index", "node_id", "node_source", "node_name", "match")
