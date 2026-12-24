#!/usr/bin/env python3
"""Catching a pair that is not a combination at all.

The pharmacodynamic track threw up paliperidone + risperidone near the top.
Paliperidone IS risperidone's active metabolite, so that is one drug twice, not a
combination. That class of false positive will recur, so it gets an explicit check.

THIS TABLE IS JUDGEMENT, NOT DATA. Nothing in this project carries drug class or
metabolite relationships: not the Orange Book, not Drugs@FDA, not FDA's interaction
table, not ClinicalTrials.gov. The right fix is a real source - ATC codes for class,
and a metabolism database for parent/metabolite. Until one is wired in, this hand
table catches the recurring cases and nothing else. It is deliberately small, and it
is certainly incomplete: treat an unflagged pair as unchecked, not as cleared.

Two different verdicts, on purpose:
  * parent/active metabolite  -> DROPPED. Giving a drug with its own active
    metabolite is not a combination product.
  * same pharmacological class -> FLAGGED, not dropped. Two drugs of one class can
    occasionally be a real combination, and dropping them silently would hide a
    candidate. The flag is for a human.
"""

# One is the other's active metabolite, or they share the same active moiety.
PARENT_METABOLITE = [
    ("RISPERIDONE", "PALIPERIDONE"),
    ("VENLAFAXINE", "DESVENLAFAXINE"),
    ("AMITRIPTYLINE", "NORTRIPTYLINE"),
    ("IMIPRAMINE", "DESIPRAMINE"),
    ("CLOMIPRAMINE", "DESMETHYLCLOMIPRAMINE"),
    ("DOXEPIN", "NORDOXEPIN"),
    ("CODEINE", "MORPHINE"),
    ("TRAMADOL", "O-DESMETHYLTRAMADOL"),
    ("OXYCODONE", "OXYMORPHONE"),
    ("HYDROCODONE", "HYDROMORPHONE"),
    ("LORATADINE", "DESLORATADINE"),
    ("HYDROXYZINE", "CETIRIZINE"),
    ("TERFENADINE", "FEXOFENADINE"),
    ("PREDNISONE", "PREDNISOLONE"),
    ("AZATHIOPRINE", "MERCAPTOPURINE"),
    ("PRIMIDONE", "PHENOBARBITAL"),
    ("SPIRONOLACTONE", "CANRENONE"),
    ("NABUMETONE", "6-METHOXY-2-NAPHTHYLACETIC ACID"),
    ("LISDEXAMFETAMINE", "DEXTROAMPHETAMINE"),
    ("FOSPHENYTOIN", "PHENYTOIN"),
    ("TAMOXIFEN", "ENDOXIFEN"),
    ("DIAZEPAM", "OXAZEPAM"),
    ("DIAZEPAM", "TEMAZEPAM"),
    ("DIAZEPAM", "NORDAZEPAM"),
    ("CLORAZEPATE", "NORDAZEPAM"),
    ("SERTINDOLE", "DEHYDROSERTINDOLE"),
    ("QUETIAPINE", "NORQUETIAPINE"),
    ("CARBAMAZEPINE", "OXCARBAZEPINE"),
    ("SULINDAC", "SULINDAC SULFIDE"),
    ("PROGUANIL", "CYCLOGUANIL"),
    ("MYCOPHENOLATE MOFETIL", "MYCOPHENOLIC ACID"),
    ("BUSPIRONE", "1-PYRIMIDINYLPIPERAZINE"),
]

# Same pharmacological class. Small on purpose; only the classes that recur in the
# screen's own output are listed.
SAME_CLASS = {
    "ssri": {"FLUOXETINE", "PAROXETINE", "SERTRALINE", "CITALOPRAM", "ESCITALOPRAM",
             "FLUVOXAMINE"},
    "snri": {"VENLAFAXINE", "DESVENLAFAXINE", "DULOXETINE", "MILNACIPRAN",
             "LEVOMILNACIPRAN"},
    "tricyclic": {"AMITRIPTYLINE", "NORTRIPTYLINE", "IMIPRAMINE", "DESIPRAMINE",
                  "CLOMIPRAMINE", "DOXEPIN", "TRIMIPRAMINE", "PROTRIPTYLINE",
                  "AMOXAPINE"},
    "atypical antipsychotic": {"OLANZAPINE", "RISPERIDONE", "PALIPERIDONE",
                               "QUETIAPINE", "ARIPIPRAZOLE", "ZIPRASIDONE",
                               "LURASIDONE", "ASENAPINE", "CLOZAPINE", "ILOPERIDONE",
                               "BREXPIPRAZOLE", "CARIPRAZINE"},
    "antimuscarinic for bladder": {"OXYBUTYNIN", "TOLTERODINE", "SOLIFENACIN",
                                   "DARIFENACIN", "TROSPIUM", "FESOTERODINE"},
    "statin": {"ATORVASTATIN", "SIMVASTATIN", "LOVASTATIN", "PRAVASTATIN",
               "ROSUVASTATIN", "FLUVASTATIN", "PITAVASTATIN"},
    "proton pump inhibitor": {"OMEPRAZOLE", "ESOMEPRAZOLE", "LANSOPRAZOLE",
                              "DEXLANSOPRAZOLE", "PANTOPRAZOLE", "RABEPRAZOLE"},
    "beta blocker": {"METOPROLOL", "PROPRANOLOL", "ATENOLOL", "CARVEDILOL",
                     "BISOPROLOL", "NEBIVOLOL", "LABETALOL", "NADOLOL", "TIMOLOL"},
    "systemic corticosteroid": {"PREDNISONE", "PREDNISOLONE", "METHYLPREDNISOLONE",
                                "DEXAMETHASONE", "HYDROCORTISONE", "BETAMETHASONE",
                                "TRIAMCINOLONE"},
    "ace inhibitor": {"LISINOPRIL", "ENALAPRIL", "RAMIPRIL", "PERINDOPRIL",
                      "CAPTOPRIL", "QUINAPRIL", "BENAZEPRIL", "FOSINOPRIL",
                      "TRANDOLAPRIL", "MOEXIPRIL"},
    "azole antifungal": {"FLUCONAZOLE", "ITRACONAZOLE", "KETOCONAZOLE",
                         "VORICONAZOLE", "POSACONAZOLE", "ISAVUCONAZONIUM"},
    "calcineurin inhibitor": {"TACROLIMUS", "CYCLOSPORINE"},
}

# Different classes, but the same pharmacological target, so combining them stacks
# one effect rather than adding a second. This is the tier that catches our own top
# candidate, duloxetine + fluvoxamine: an SNRI with an SSRI is two serotonin reuptake
# inhibitors together, which carries a serotonin-syndrome risk rather than being a
# clean potentiation.
SAME_TARGET_FAMILY = {
    "serotonin reuptake inhibition": (SAME_CLASS["ssri"] | SAME_CLASS["snri"]
                                      | SAME_CLASS["tricyclic"]
                                      | {"VILAZODONE", "VORTIOXETINE", "TRAZODONE",
                                         "NEFAZODONE"}),
    "dopamine and noradrenaline reuptake inhibition": {"BUPROPION", "METHYLPHENIDATE",
                                                       "DEXTROAMPHETAMINE",
                                                       "ATOMOXETINE", "MODAFINIL"},
    "muscarinic blockade": (SAME_CLASS["antimuscarinic for bladder"]
                            | {"BENZTROPINE", "TRIHEXYPHENIDYL", "SCOPOLAMINE",
                               "GLYCOPYRROLATE", "ATROPINE", "DICYCLOMINE"}),
    "gaba-a potentiation": {"DIAZEPAM", "LORAZEPAM", "ALPRAZOLAM", "CLONAZEPAM",
                            "TEMAZEPAM", "OXAZEPAM", "TRIAZOLAM", "MIDAZOLAM",
                            "ZOLPIDEM", "ZALEPLON", "ESZOPICLONE", "PHENOBARBITAL"},
    "opioid agonism": {"MORPHINE", "OXYCODONE", "HYDROCODONE", "HYDROMORPHONE",
                       "CODEINE", "TRAMADOL", "FENTANYL", "METHADONE", "TAPENTADOL",
                       "BUPRENORPHINE", "OXYMORPHONE"},
}

_PM = {frozenset(p) for p in PARENT_METABOLITE}


def parent_metabolite(a, b):
    """True when one component is the other's active metabolite."""
    return frozenset((a, b)) in _PM


def shared_class(a, b):
    """The class both components belong to, or None."""
    for name, members in SAME_CLASS.items():
        if a in members and b in members:
            return name
    return None


def shared_target(a, b):
    """The pharmacological target both components act on, or None."""
    for name, members in SAME_TARGET_FAMILY.items():
        if a in members and b in members:
            return name
    return None


def check(a, b):
    """Returns (verdict, reason). verdict is 'drop', 'flag' or 'ok'."""
    if parent_metabolite(a, b):
        return "drop", ("one component is the other's active metabolite, so this is "
                        "one drug twice rather than a combination")
    cls = shared_class(a, b)
    if cls:
        return "flag", ("both components are in the same class (%s), so the pair may "
                        "be duplication rather than potentiation" % cls)
    tgt = shared_target(a, b)
    if tgt:
        return "flag", ("both components act on the same target (%s), so the pair "
                        "stacks one effect rather than adding a second" % tgt)
    return "ok", ""


def coverage():
    return {
        "source": "hand-written in src/duplication.py: JUDGEMENT, NOT DATA",
        "parent_metabolite_pairs_listed": len(PARENT_METABOLITE),
        "classes_listed": len(SAME_CLASS),
        "target_families_listed": len(SAME_TARGET_FAMILY),
        "components_covered_by_a_class": len(set().union(*SAME_CLASS.values())),
        "limitation": "certainly incomplete. An unflagged pair is unchecked, not "
                      "cleared. Replace with ATC codes for class and a metabolism "
                      "database for parent/metabolite.",
    }
