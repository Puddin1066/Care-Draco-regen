"""Choose the next diligence decision, never an automatic IP qualification."""
from datetime import date

VERSION = 1
# Relative diligence order, not a dollar or duration estimate. Research before spend.
ACTIONS = {
    "define_scope": (0, "Record the exact U.S. product, route, intended use, patients, and real-world substitute."),
    "verify_source": (1, "Resolve conflicting evidence in the underlying claim, regulator record or study."),
    "rule_out_equivalent": (1, "Compare FDA labels of approved and discontinued products and scope the putative product difference."),
    "rights_before_rebuild": (2, "Identify the owner and verify product, territory, exclusivity and transferable regulatory/data rights; do not assume availability."),
    "prior_art_first": (1, "Spot-check independent claims, patent families and dated nonpatent disclosures for the exact feature or use."),
    "verify_moiety_history": (1, "Check historical FDA approvals for the normalized active moiety and any relevant component or salt."),
    "verify_orphan_use": (1, "Verify the exact proposed use, U.S. patient population, prior approval and same-drug context."),
    "verify_study_rights": (2, "Confirm which human investigation is essential to approval, who controls it, and qualifying applicant rights."),
    "verify_written_request": (2, "Check for a qualifying FDA Written Request and underlying protection; do not assume standalone coverage."),
    "check_generic_bypass": (1, "Test whether the generic with a different label, an existing formulation, or separate components deliver the same benefit."),
    "review_comparative_evidence": (2, "Review comparative human or product-performance evidence for material advantage over the best existing alternative."),
    "counsel_claim_chart": (3, "Have counsel compare actual proposed claim elements with prior art and separately assess third-party patent claims and status."),
    "monitor_readout": (0, "Review available human results at the next readout before commissioning new formulation or patent work."),
    "stop_failed_gate": (0, "Resolve or accept the failed development gate; a protection thesis does not rescue this candidate."),
}
LANES = {
    "formulation_or_route": ("Claim a specific product architecture and measurable performance feature, not the route alone.", "rule_out_equivalent"),
    "fixed_combination": ("Claim a technically distinct fixed composition with demonstrable benefit over separately sourced components.", "check_generic_bypass"),
    "method_of_use": ("Claim a defined treatment method tied to a distinct, supported patient selection or regimen feature.", "prior_art_first"),
    "exclusive_product_license": ("Secure exclusive U.S. rights to the specific product/use; contract scope is not patent scope.", "rights_before_rebuild"),
    "data_option": ("Secure diligence and filing access; an option is not product or market exclusivity.", "verify_study_rights"),
    "five_year_nce": ("Test new-active-moiety eligibility; do not assume an award.", "verify_moiety_history"),
    "seven_year_orphan": ("Test orphan eligibility for the exact drug and protected use.", "verify_orphan_use"),
    "three_year_new_investigations": ("Test exclusivity tied to conditions of approval supported by essential new clinical studies.", "verify_study_rights"),
    "pediatric_extension": ("Test whether eligible existing protection could receive a pediatric extension.", "verify_written_request"),
}
ORDER = tuple(LANES)

def program_option(review, scope, cutoff):
    """Accept only scoped, sourced facts dated on or before cutoff."""
    facts = {}
    if not scope:
        return facts
    for f in review.get("protection_facts", []):
        try:
            sources = f["sources"]
            if (f["scope"] == scope and f["verified"] is True and
                date.fromisoformat(f["available_on"]) <= cutoff and
                isinstance(sources,list) and sources and
                all(isinstance(url,str) and url.startswith("https://") for url in sources)):
                facts.setdefault(f["fact"],set()).update(sources)
        except (KeyError, TypeError, ValueError):
            continue
    return facts

def action(name):
    level, detail = ACTIONS[name]
    return {"id":name,"relative_effort":level,"description":detail}

def choose(review, defense, strategy, eligibility, cutoff):
    scope = strategy["scope"]
    facts = program_option(review, scope, cutoff)
    if eligibility["failed_gates"]:
        return {"version":VERSION,"state":"stop_failed_gate","next_action":action("stop_failed_gate"),
                "paths":[],"scope":scope,"can_change_eligibility":False}
    if not scope:
        return {"version":VERSION,"state":"needs_scope","next_action":action("define_scope"),
                "paths":[],"scope":None,"can_change_eligibility":False}

    relevant = [p for p in defense["paths"] if p["scope"][0] == "us" and
                p["scope"][1] == " ".join(scope.casefold().split())]
    bypass = ("documented_generic_or_equivalent" if
              ("practical_equivalent_substitute" in facts or
               any(p["state"]=="generic_substitution_risk" for p in relevant))
              else "no_bypass_verified" if "substitution_review_no_equivalent" in facts
              else "unchecked")
    routes = []
    for row in strategy["paths"]:
        lane, status = row["route"],row["status"]
        hypothesis, check = LANES[lane]
        sources = set(row["support_sources"]) | set(row["barrier_sources"])
        # Broad prior art kills that scope, not every future narrower new invention.
        if lane == "formulation_or_route" and "equivalent_approved_form" in facts:
            state, check = "license_before_duplicate_development", "rights_before_rebuild"
        elif status == "conflicting_evidence":
            state, check = "resolve_conflict", "verify_source"
        elif status in {"known_barrier","prior_anda_match_verify_identity"}:
            state = "do_not_pursue_this_scope"
        elif status == "plausible_verify":
            state = "investigate"
            if lane in {"formulation_or_route","fixed_combination","method_of_use"}:
                comparative = "comparative_advantage_established" in facts
                # An equivalent substitute makes a same-scope commercial claim weak
                # regardless of how attractive the technical claim looks.
                if bypass == "documented_generic_or_equivalent":
                    state, check = "weak_commercial_scope", "check_generic_bypass"
                elif comparative and bypass == "no_bypass_verified":
                    state, check = "refer_for_claim_chart", "counsel_claim_chart"
                elif bypass == "no_bypass_verified":
                    check = "review_comparative_evidence"
                sources.update(facts.get("comparative_advantage_established",set()))
        else:
            state = "insufficient_evidence"
        if lane == "formulation_or_route":
            sources.update(facts.get("equivalent_approved_form",set()))
        routes.append({"route":lane,"state":state,"claim_hypothesis":hypothesis,
                       "next_check":action(check),"precedent":row["precedent"],"sources":sorted(sources)})

    priority = {"resolve_conflict":0,"license_before_duplicate_development":1,
                "investigate":2,"refer_for_claim_chart":2}
    actionable = sorted((r for r in routes if r["state"] in priority),
        key=lambda r:(priority[r["state"]],r["next_check"]["relative_effort"],ORDER.index(r["route"])))
    if "controlled_readout_pending" in facts:
        next_action, state = action("monitor_readout"),"monitor_before_spend"
    elif actionable:
        next_action, state = actionable[0]["next_check"],actionable[0]["state"]
    elif bypass == "unchecked":
        next_action, state = action("check_generic_bypass"),"no_defensible_route_verified"
    else:
        next_action, state = action("review_comparative_evidence"),"no_defensible_route_verified"
    return {"version":VERSION,"scope":scope,"state":state,"next_action":next_action,
            "plausible_routes_in_diligence_order":[r["route"] for r in actionable],
            "generic_bypass":bypass,"fto":strategy["fto"],"paths":routes,
            "can_change_eligibility":False}
