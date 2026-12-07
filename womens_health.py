"""Adult women's health lens for ReGen combination review.

Internal CARE screen. It does not change official NIH criteria or regen_score.
Unreviewed sex-specific items stay in review. An affirmative failure is the
only women's health path to exclusion. docs/womens-health-perspective.md
"""
import math

WH_FAIL_GATES=('wh_burden','wh_efficacy_in_women','wh_safety_in_women','wh_population_ddi')
TRIAL_MISS=('sex_not_reported','women_excluded','male_predominant','endpoint_mismatch','subgroup_not_pursued')
INDICATION_MISS=('different_indication',)
MISS_TYPES=TRIAL_MISS+INDICATION_MISS
WH_RATINGS=('wh_efficacy','wh_safety','wh_burden_rating','wh_ddi','wh_stratification')
WH_WEIGHTS={'wh_efficacy':40,'wh_safety':25,'wh_burden_rating':15,'wh_ddi':10,'wh_stratification':10}
WH_INPUT_COLUMNS=('proposed_sex','wh_adults_only',*WH_FAIL_GATES,'wh_unappreciated','wh_miss_type','wh_regimen_fit','wh_reproductive_class','wh_reproductive_note','wh_contraception_ddi','wh_evidence_urls',*WH_RATINGS)
_BLANKS=set(WH_RATINGS)|{'wh_reproductive_note','wh_evidence_urls','wh_miss_type'}
if sum(WH_WEIGHTS.values())!=100 or set(WH_WEIGHTS)!=set(WH_RATINGS):
    raise RuntimeError('WH_WEIGHTS must match WH_RATINGS and sum to 100')

def blank_annotation():
    return {c:'' if c in _BLANKS else 'unknown' for c in WH_INPUT_COLUMNS}

def _token(r,key):
    return str(r.get(key) or '').strip().casefold()

def _miss_types(r):
    raw=str(r.get('wh_miss_type') or '').strip().casefold().replace('|',',')
    return [part.strip() for part in raw.split(',') if part.strip()]

def _miss_covers_objective(types):
    found=set(types)
    return found<=set(MISS_TYPES) and bool(found&set(TRIAL_MISS)) and bool(found&set(INDICATION_MISS))

def _join(*parts):
    items=[]
    for part in parts:
        for piece in (part or '').split(','):
            piece=piece.strip()
            if piece and piece not in items:items.append(piece)
    return ','.join(items)

def assess_womens_health(r):
    """Return wh_status, wh_priority, wh_reason.

    wh_status is not_applicable, review, excluded, miss, or hit.
    hit means a cited female therapeutic signal that earlier trials and the
    labeled indications did not target. wh_priority is set only for hits.
    """
    sex=_token(r,'proposed_sex')
    if sex=='men':return 'not_applicable',None,''
    if sex not in ('women','both'):return 'review',None,'proposed_sex'
    failures,invalid,unknown,holds=[],[],[],[]
    for gate in WH_FAIL_GATES:
        value=_token(r,gate)
        if value=='no':failures.append(gate)
        elif value in ('','unknown'):unknown.append(gate)
        elif value!='yes':invalid.append('invalid:'+gate)
    adults=_token(r,'wh_adults_only')
    if adults=='no':holds.append('wh_adults_only')
    elif adults in ('','unknown'):unknown.append('wh_adults_only')
    elif adults!='yes':invalid.append('invalid:wh_adults_only')
    regimen=_token(r,'wh_regimen_fit')
    if regimen=='no':holds.append('wh_regimen_fit')
    elif regimen in ('','unknown'):unknown.append('wh_regimen_fit')
    elif regimen!='yes':invalid.append('invalid:wh_regimen_fit')
    repro=_token(r,'wh_reproductive_class')
    if repro=='contraindicated':failures.append('wh_reproductive_class')
    elif repro in ('','unknown'):unknown.append('wh_reproductive_class')
    elif repro not in ('acceptable','pregnancy_excluded'):invalid.append('invalid:wh_reproductive_class')
    contra=_token(r,'wh_contraception_ddi')
    if contra=='unmitigated':failures.append('wh_contraception_ddi')
    elif contra in ('','unknown'):unknown.append('wh_contraception_ddi')
    elif contra=='na':
        if repro!='pregnancy_excluded':invalid.append('invalid:wh_contraception_ddi')
    elif contra!='yes':invalid.append('invalid:wh_contraception_ddi')
    unapp=_token(r,'wh_unappreciated')
    if unapp in ('','unknown'):unknown.append('wh_unappreciated')
    elif unapp=='yes' and not _miss_covers_objective(_miss_types(r)):invalid.append('invalid:wh_miss_type')
    elif unapp not in ('yes','no'):invalid.append('invalid:wh_unappreciated')
    if failures:return 'excluded',None,','.join(failures)
    if repro in ('acceptable','pregnancy_excluded') and not str(r.get('wh_reproductive_note') or '').strip():
        unknown.append('wh_reproductive_note')
    if not str(r.get('wh_evidence_urls') or '').strip():unknown.append('wh_evidence_urls')
    if invalid or unknown or holds:
        return 'review',None,_join(','.join(invalid),','.join(unknown),','.join(holds))
    if unapp=='no':return 'miss',None,'wh_unappreciated'
    try:
        values={k:float(r[k]) for k in WH_RATINGS}
        if not all(math.isfinite(v) and 0<=v<=5 for v in values.values()):raise ValueError
    except (KeyError,ValueError,TypeError):
        return 'review',None,'missing or invalid ratings'
    return 'hit',sum(values[k]*w/5 for k,w in WH_WEIGHTS.items()),''

def integrate(proposed_sex,main_status,main_score,main_reason,wh_status,wh_priority,wh_reason):
    """Apply the lens without folding it into regen_score.

    A women-only affirmative failure becomes a main exclusion. A both-sex
    affirmative failure leaves the row in review so the population can be
    narrowed. Unknown women's health items leave the main status as it was.
    """
    sex=(proposed_sex or '').strip().casefold()
    if main_status=='excluded':
        reason=_join(main_reason,wh_reason if wh_status=='excluded' else '')
        return 'excluded',None,reason,wh_status,wh_priority,wh_reason
    if sex=='women' and wh_status=='excluded':
        return 'excluded',None,_join(main_reason,wh_reason),wh_status,None,wh_reason
    if sex=='both' and wh_status=='excluded':
        return 'review',None,_join(main_reason,wh_reason),wh_status,None,wh_reason
    return main_status,main_score,main_reason,wh_status,wh_priority,wh_reason
