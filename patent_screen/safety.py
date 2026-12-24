#!/usr/bin/env python3
"""Pharmacodynamic safety gate: additive toxicity, not potentiation.

Why it exists. The screen's own top candidate was duloxetine + fluvoxamine, an SNRI
with an SSRI. Two serotonin reuptake inhibitors together is additive serotonergic
toxicity, not one drug amplifying the other. A screen that produced that once will
produce it again, so the class gets caught before anything is called a shortlist.

WHAT THIS IS NOT. It is NOT built from FDA label warnings or contraindications. This
project does not parse labels and cannot: accessdata.fda.gov and dailymed are both
blocked from this environment, and the two FDA files it does hold
(interaction-screen/data/fda_*.html) are the clinical interaction examples table,
which carries no warnings or contraindications sections at all - checked, not assumed.

So the table below is HAND-WRITTEN JUDGEMENT, like duplication.py. It is deliberately
small and certainly incomplete. An unflagged pair is unchecked, never cleared, and this
gate is not a substitute for a pharmacist or a label review.

HOW IT DECIDES. Two drugs in the same risk class are a hit. But some same-class pairs
are deliberate, established therapy: aspirin with clopidogrel is dual antiplatelet
therapy, not an accident. So a hit is dropped, and any dropped pair that has real human
precedent is also written to an exceptions list for review, so legitimate dual therapy
surfaces instead of vanishing.
"""

# Each class: drugs that push the same physiological risk in the same direction.
RISK_CLASSES = {
    "serotonergic": {
        "risk": "serotonin syndrome",
        "members": {"FLUOXETINE", "PAROXETINE", "SERTRALINE", "CITALOPRAM",
                    "ESCITALOPRAM", "FLUVOXAMINE", "VENLAFAXINE", "DESVENLAFAXINE",
                    "DULOXETINE", "MILNACIPRAN", "LEVOMILNACIPRAN", "VORTIOXETINE",
                    "VILAZODONE", "TRAZODONE", "NEFAZODONE", "MIRTAZAPINE",
                    "AMITRIPTYLINE", "NORTRIPTYLINE", "IMIPRAMINE", "DESIPRAMINE",
                    "CLOMIPRAMINE", "DOXEPIN", "TRIMIPRAMINE", "PROTRIPTYLINE",
                    "AMOXAPINE", "TRAMADOL", "TAPENTADOL", "METHADONE", "FENTANYL",
                    "MEPERIDINE", "DEXTROMETHORPHAN", "LINEZOLID", "PHENELZINE",
                    "TRANYLCYPROMINE", "ISOCARBOXAZID", "SELEGILINE", "RASAGILINE",
                    "SUMATRIPTAN", "RIZATRIPTAN", "ZOLMITRIPTAN", "ELETRIPTAN",
                    "NARATRIPTAN", "FROVATRIPTAN", "ALMOTRIPTAN", "BUSPIRONE",
                    "ONDANSETRON", "LITHIUM CARBONATE", "LITHIUM"},
    },
    "qt prolonging": {
        "risk": "additive QT prolongation and torsades",
        "members": {"AMIODARONE", "SOTALOL", "DOFETILIDE", "DRONEDARONE", "QUINIDINE",
                    "PROCAINAMIDE", "DISOPYRAMIDE", "FLECAINIDE", "IBUTILIDE",
                    "HALOPERIDOL", "DROPERIDOL", "THIORIDAZINE", "CHLORPROMAZINE",
                    "PIMOZIDE", "ZIPRASIDONE", "QUETIAPINE", "RISPERIDONE",
                    "PALIPERIDONE", "ILOPERIDONE", "CLOZAPINE", "OLANZAPINE",
                    "CITALOPRAM", "ESCITALOPRAM", "AZITHROMYCIN", "CLARITHROMYCIN",
                    "ERYTHROMYCIN", "LEVOFLOXACIN", "MOXIFLOXACIN", "CIPROFLOXACIN",
                    "FLUCONAZOLE", "ITRACONAZOLE", "VORICONAZOLE", "POSACONAZOLE",
                    "KETOCONAZOLE", "ONDANSETRON", "DOLASETRON", "METHADONE",
                    "HYDROXYCHLOROQUINE", "CHLOROQUINE", "PENTAMIDINE", "ARSENIC",
                    "SUNITINIB", "VANDETANIB", "NILOTINIB", "RIBOCICLIB",
                    "DONEPEZIL", "ANAGRELIDE", "CILOSTAZOL", "TACROLIMUS"},
    },
    "cns depressant": {
        "risk": "additive sedation and respiratory depression",
        "members": {"DIAZEPAM", "LORAZEPAM", "ALPRAZOLAM", "CLONAZEPAM", "TEMAZEPAM",
                    "OXAZEPAM", "TRIAZOLAM", "MIDAZOLAM", "CHLORDIAZEPOXIDE",
                    "ZOLPIDEM", "ZALEPLON", "ESZOPICLONE", "PHENOBARBITAL",
                    "BUTALBITAL", "MORPHINE", "OXYCODONE", "HYDROCODONE",
                    "HYDROMORPHONE", "CODEINE", "TRAMADOL", "FENTANYL", "METHADONE",
                    "TAPENTADOL", "BUPRENORPHINE", "OXYMORPHONE", "MEPERIDINE",
                    "BACLOFEN", "CYCLOBENZAPRINE", "CARISOPRODOL", "TIZANIDINE",
                    "METHOCARBAMOL", "GABAPENTIN", "PREGABALIN", "SODIUM OXYBATE",
                    "PROMETHAZINE", "DIPHENHYDRAMINE", "HYDROXYZINE", "DOXYLAMINE",
                    "CHLORPHENIRAMINE", "MIRTAZAPINE", "TRAZODONE", "QUETIAPINE",
                    "OLANZAPINE", "CLOZAPINE", "CHLORPROMAZINE"},
    },
    "anticholinergic": {
        "risk": "additive anticholinergic burden: delirium, retention, falls",
        "members": {"OXYBUTYNIN", "TOLTERODINE", "SOLIFENACIN", "DARIFENACIN",
                    "TROSPIUM", "FESOTERODINE", "BENZTROPINE", "TRIHEXYPHENIDYL",
                    "SCOPOLAMINE", "GLYCOPYRROLATE", "ATROPINE", "DICYCLOMINE",
                    "HYOSCYAMINE", "DIPHENHYDRAMINE", "HYDROXYZINE", "PROMETHAZINE",
                    "CHLORPHENIRAMINE", "DOXYLAMINE", "MECLIZINE", "AMITRIPTYLINE",
                    "NORTRIPTYLINE", "IMIPRAMINE", "DESIPRAMINE", "CLOMIPRAMINE",
                    "DOXEPIN", "PAROXETINE", "OLANZAPINE", "CLOZAPINE",
                    "CHLORPROMAZINE", "THIORIDAZINE", "CYCLOBENZAPRINE",
                    "ORPHENADRINE", "DISOPYRAMIDE"},
    },
    "bleeding risk": {
        "risk": "additive bleeding",
        "members": {"WARFARIN", "APIXABAN", "RIVAROXABAN", "EDOXABAN",
                    "DABIGATRAN ETEXILATE", "DABIGATRAN", "CLOPIDOGREL", "PRASUGREL",
                    "TICAGRELOR", "ASPIRIN", "DIPYRIDAMOLE", "CILOSTAZOL",
                    "IBUPROFEN", "NAPROXEN", "DICLOFENAC", "MELOXICAM", "CELECOXIB",
                    "INDOMETHACIN", "KETOROLAC", "PIROXICAM", "ETODOLAC",
                    "NABUMETONE", "SULINDAC", "KETOPROFEN", "FLURBIPROFEN",
                    "PENTOSAN POLYSULFATE", "ENOXAPARIN", "FONDAPARINUX"},
    },
    "nephrotoxic": {
        "risk": "additive kidney injury",
        "members": {"IBUPROFEN", "NAPROXEN", "DICLOFENAC", "MELOXICAM", "CELECOXIB",
                    "INDOMETHACIN", "KETOROLAC", "PIROXICAM", "ETODOLAC",
                    "TACROLIMUS", "CYCLOSPORINE", "GENTAMICIN", "TOBRAMYCIN",
                    "AMIKACIN", "VANCOMYCIN", "AMPHOTERICIN B", "CIDOFOVIR",
                    "FOSCARNET", "TENOFOVIR DISOPROXIL", "CISPLATIN", "METHOTREXATE",
                    "PENTAMIDINE", "COLISTIMETHATE", "POLYMYXIN B"},
    },
    "hyperkalemia": {
        "risk": "additive hyperkalemia",
        "members": {"LISINOPRIL", "ENALAPRIL", "RAMIPRIL", "PERINDOPRIL", "CAPTOPRIL",
                    "QUINAPRIL", "BENAZEPRIL", "FOSINOPRIL", "TRANDOLAPRIL",
                    "MOEXIPRIL", "LOSARTAN", "VALSARTAN", "IRBESARTAN", "CANDESARTAN",
                    "OLMESARTAN", "TELMISARTAN", "AZILSARTAN", "EPROSARTAN",
                    "SPIRONOLACTONE", "EPLERENONE", "AMILORIDE", "TRIAMTERENE",
                    "POTASSIUM CHLORIDE", "DRO SPIRENONE", "DROSPIRENONE",
                    "TRIMETHOPRIM", "TACROLIMUS", "CYCLOSPORINE"},
    },
    "myelosuppressive": {
        "risk": "additive bone-marrow suppression",
        "members": {"AZATHIOPRINE", "MERCAPTOPURINE", "METHOTREXATE",
                    "MYCOPHENOLATE MOFETIL", "MYCOPHENOLIC ACID",
                    "CYCLOPHOSPHAMIDE", "HYDROXYUREA", "GANCICLOVIR",
                    "VALGANCICLOVIR", "ZIDOVUDINE", "LINEZOLID", "CLOZAPINE",
                    "SULFASALAZINE", "LEFLUNOMIDE", "CARBAMAZEPINE",
                    "TRIMETHOPRIM", "DAPSONE", "FLUCYTOSINE"},
    },
}


def classes_for(drug):
    return [name for name, spec in RISK_CLASSES.items() if drug in spec["members"]]


def check(a, b):
    """Returns (verdict, classes, reason). verdict is 'drop' or 'ok'."""
    shared = sorted(set(classes_for(a)) & set(classes_for(b)))
    if not shared:
        return "ok", [], ""
    risks = "; ".join(RISK_CLASSES[c]["risk"] for c in shared)
    return "drop", shared, ("both components are %s, so the combination is additive "
                            "toxicity rather than potentiation (%s)"
                            % (" and ".join(shared), risks))


def coverage():
    """What this gate can and cannot detect, with counts."""
    return {
        "source": "hand-written in src/safety.py: JUDGEMENT, NOT DATA",
        "NOT_from_labels": "FDA label warnings and contraindications are NOT parsed. "
                           "accessdata.fda.gov and dailymed are blocked from this "
                           "environment, and the FDA files this project does hold are "
                           "the clinical interaction examples table, which carries no "
                           "warnings or contraindications sections (checked).",
        "detectable": {name: {"risk": spec["risk"], "components_listed": len(spec["members"])}
                       for name, spec in RISK_CLASSES.items()},
        "not_detectable": {
            "hepatotoxicity": "no list. Too many drugs carry some signal for a hand "
                              "table to be meaningful.",
            "seizure threshold": "no list.",
            "orthostatic hypotension": "no list.",
            "hypoglycaemia": "no list.",
            "immunosuppression beyond marrow": "no list.",
            "anything dose-dependent": "this gate reads class membership only, never "
                                       "dose, so a sub-therapeutic booster dose - which "
                                       "is exactly what Nuedexta's quinidine is - looks "
                                       "the same as a full therapeutic dose.",
        },
        "limitation": "An unflagged pair is unchecked, not cleared. This is not a "
                      "substitute for a label review or a pharmacist.",
    }
