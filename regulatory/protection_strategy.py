"""U.S. listing context and reproducible defense triage; not an FTO opinion."""
from collections import defaultdict
import csv
from datetime import date
from hashlib import sha256
from io import StringIO
from zipfile import ZipFile

SOURCE = "https://www.fda.gov/drugs/drug-approvals-and-databases/orange-book-data-files"
PRECEDENTS = {
    "formulation_or_route": "NDA 216018 / US10898444B2: inspect independent claims and compare labeled administration against all approved forms, including discontinued.",
    "method_of_use": "Colcrys/Mitigare, D.Del. 14-1268: test whether a different label or routine generic use can bypass the proposed claim.",
    "fixed_combination": "NDA 216660: compare the exact combination with separate components; an FDA-approved combination is not itself a patent precedent.",
}
RULES = (
    ("formulation_or_route", "real_administration_gap", "equivalent_approved_form",
     "Compare all approved dosage forms and verify the claimed benefit; if an equivalent exists, assess licensing before any duplicate development."),
    ("fixed_combination", "distinct_fixed_combination_benefit", "separate_components_equivalent",
     "Compare against separate components and chart claims for the exact product; keep co-packs separate."),
    ("method_of_use", "distinct_clinical_use", "proposed_use_already_disclosed",
     "Search dated publications and claim families for the exact use; test whether generic prescribing or a different label bypasses the claim."),
    ("exclusive_product_license", "relevant_product_rights_available", None,
     "Confirm the rights holder, U.S. scope, exclusivity and willingness to grant product rights before underwriting a license."),
    ("data_option", "filing_relevant_data_available", None,
     "Verify the data controller and filing rights, and identify the study the package could replace; this is an execution advantage, not a sales moat."),
    ("five_year_nce", "no_prior_fda_active_moiety", "prior_fda_active_moiety",
     "Check complete FDA history, active moieties, salts, and combinations; no match in one listing is not evidence of NCE eligibility."),
    ("seven_year_orphan", "documented_orphan_rationale", "orphan_criteria_not_met",
     "Verify U.S. population and exact use, prior same-drug approvals and any clinical-superiority requirement; designation does not confer exclusivity."),
    ("three_year_new_investigations", "essential_new_human_study_and_sponsor_rights", "no_qualifying_clinical_investigation",
     "Identify the new, essential non-bioavailability human investigation and qualifying applicant rights; map which conditions of approval could be protected."),
    ("pediatric_extension", "qualifying_pediatric_written_request", "no_eligible_underlying_protection",
     "Verify an FDA Written Request and eligible underlying patent or exclusivity; do not treat this as standalone protection."),
)

def orange_book(path, as_of):
    digest = sha256(path.read_bytes()).hexdigest()
    index = defaultdict(list)
    fields = ("Appl_Type", "Appl_No", "Product_No")
    def key(row):
        return tuple(row[f] for f in fields)
    with ZipFile(path) as archive:
        def rows(name):
            return csv.DictReader(StringIO(archive.read(name+".txt").decode("latin-1")), delimiter="~")
        patents, exclusivities = defaultdict(list), defaultdict(list)
        for row in rows("patent"):
            if row["Submission_Date"] and listing_date(row["Submission_Date"]) > as_of:
                continue
            patents[key(row)].append(row)
        for row in rows("exclusivity"):
            exclusivities[key(row)].append(row)
        for row in rows("products"):
            if row["Approval_Date"] == "Approved Prior to Jan 1, 1982":
                if as_of < date(1982,1,1):
                    continue  # precise date unavailable
            elif not row["Approval_Date"] or listing_date(row["Approval_Date"]) > as_of:
                continue
            k = key(row)
            index[normalize(row["Ingredient"])].append({
                "key":list(k), "ingredient":row["Ingredient"], "form_route":row["DF;Route"],
                "strength":row["Strength"], "market_status_code":row["Type"], "approval_date":row["Approval_Date"],
                "patent_listing_count":len(patents[k]), "exclusivity_listing_count":len(exclusivities[k]),
                "patents":sorted([dict(number=x["Patent_No"], expiry=x["Patent_Expire_Date_Text"],
                    drug_product=x["Drug_Product_Flag"], drug_substance=x["Drug_Substance_Flag"],
                    use_code=x["Patent_Use_Code"], delist=x["Delist_Flag"]) for x in patents[k]],key=lambda x:tuple(x.values())),
                "exclusivities":sorted([dict(code=x["Exclusivity_Code"], expiry=x["Exclusivity_Date"])
                    for x in exclusivities[k]],key=lambda x:(x["code"],x["expiry"])),
            })
    return {k:sorted(v,key=lambda p:p["key"]) for k,v in index.items()},digest

def listing_date(s):
    from datetime import datetime
    return datetime.strptime(s, "%b %d, %Y").date()

def normalize(s):
    return " ".join(s.casefold().split())

def evaluate(pair, review, cutoff, context=None):
    yes = {}
    # A fact is bound to the reviewed product/use, not inferred from a name match.
    scope = review.get("protection_scope")
    if scope:
        for row in review.get("protection_facts", []):
            try:
                dated = date.fromisoformat(row["available_on"]) <= cutoff
                sources = row["sources"]
                if (dated and row["scope"] == scope and row["verified"] is True and
                        isinstance(sources,list) and sources and
                        all(isinstance(x,str) and x.startswith("https://") for x in sources)):
                    yes.setdefault(row["fact"], []).extend(sources)
            except (ValueError, TypeError, KeyError):
                continue
    name = pair.get("anda_name_key") or pair.get("drug_name") or ""
    if context is not None:
        index, digest = context
        products = index.get(normalize(name), [])
    else:
        products, digest = [], None
    paths = []
    for lane, favorable, unfavorable, check in RULES:
        positive, negative = favorable in yes, unfavorable in yes
        # ANDA match is a conservative reason not to assume the moiety is new.
        existing_anda = lane == "five_year_nce" and any(x["key"][0]=="A" for x in products)
        status = ("conflicting_evidence" if positive and (negative or existing_anda) else
                  "known_barrier" if negative else "prior_anda_match_verify_identity" if existing_anda else
                  "plausible_verify" if positive else "unassessed")
        paths.append({"route":lane,"status":status,"next_check":check,
                      "support_sources":sorted(set(yes.get(favorable,[]))),
                      "barrier_sources":sorted(set(yes.get(unfavorable,[]))),
                      "precedent":PRECEDENTS.get(lane)})
    return {"paths":paths,"scope":scope,"best_supported_hypotheses":
            [r["route"] for r in paths if r["status"]=="plausible_verify"],
            "listing_context": {"exact_name":name,"products":len(products),
                "discontinued":sum(p["market_status_code"]=="DISCN" for p in products),
                "patent_listings":sum(p["patent_listing_count"] for p in products),
                "exclusivity_listings":sum(p["exclusivity_listing_count"] for p in products),
                "source":SOURCE if digest else None,"snapshot_sha256":digest},
            "generic_bypass": "Compare what the product changes against off-label generics, alternate labels and separately available components.",
            "fto": "not_determined", "changes_eligibility":False}
