"""Resolve one CARE case from cited records.

Default seats read records and apply the rating rubric in code. They are
not models and they do not call a network. Pass clinical and regen seats
to plug in model adapters later. A design thread cannot write a row.
docs/two-model-exchange-spec.md
"""
import hashlib,json
from criteria_card import COST_BAR,ITEMS,VERSION,on_priority_list
from rank import GATES,WEIGHTS,annotate
from womens_health import TRIAL_MISS

ALLOW={
    'orange_book':'https://www.fda.gov/drugs/drug-approvals-and-databases/orange-book-data-files',
    'clinicaltrials':'https://clinicaltrials.gov/api/v2/studies',
    'criteria_card':'',
    'lactmed':'https://www.ncbi.nlm.nih.gov/books/NBK501922/',
    'drug_trials_snapshot':'https://www.fda.gov/drugs/drug-approvals-and-databases/drug-trials-snapshots',
    'openfda_label':'https://api.fda.gov/drug/label.json',
    'europepmc':'https://www.ebi.ac.uk/europepmc/webservices/rest/search',
    'gbd':'https://vizhub.healthdata.org/gbd-results/',
    'meps':'https://datatools.ahrq.gov/meps-hc/',
}
CLINICAL_REJECTION={
    'wh_efficacy_in_women':{'no'},
    'wh_safety_in_women':{'no'},
    'safety_acceptable':{'no'},
    'wh_population_ddi':{'no'},
    'wh_reproductive_class':{'contraindicated'},
    'wh_contraception_ddi':{'unmitigated'},
}
REGEN_REJECTION={
    'patent_free_a':{'no'},'patent_free_b':{'no'},
    'generic_a':{'no'},'generic_b':{'no'},
    'no_reformulation':{'no'},
    'cross_class_a':{'no'},'cross_class_b':{'no'},
    'different_indication':{'no'},
    'not_common_offlabel':{'no'},
}
EFFICACY_KINDS=('posted_result','snapshot','paper')
SIGNAL_KINDS=('posted_result','paper')
TOTAL_SEX=('all','both','total')

def make_record(source,kind,fields,url=''):
    if source not in ALLOW:raise ValueError('source not allowlisted')
    body=json.dumps(fields,sort_keys=1,separators=(',',':'))
    digest=hashlib.sha256(body.encode()).hexdigest()
    return {'id':'%s-%s'%(kind,digest[:12]),'source':source,'kind':kind,'fields':dict(fields),'url':url,'digest':digest}

def _norm(value):
    return ' '.join(str(value or '').casefold().split())

def _present(value):
    return value is not None and str(value).strip()!=''

def _money(value):
    text=str(value or '').strip().replace(',','').replace('$','')
    if not text:return None
    try:return float(text)
    except ValueError:return None

def _ids(rows):
    return [r['id'] for r in rows]

def _by_kind(records,kind):
    return [r for r in records if r.get('kind')==kind]

def _stem(name):
    salts=(' hydrochloride',' hcl',' sodium',' calcium',' phosphate',' sulfate',' maleate',' tartrate')
    for salt in salts:
        if name.endswith(salt):name=name[:-len(salt)]
    return name.strip()

def _for_drug(rows,drug):
    want=_stem(_norm(drug))
    found=[]
    for r in rows:
        have=_stem(_norm(r['fields'].get('ingredient')))
        if have and (have==want or have.startswith(want+' ')):found.append(r)
    return found

class Broker:
    """Allowlisted lookups. An empty payload is an absent record, not a negative finding."""

    def __init__(self,transport=None):
        self.transport=transport
        self.cache={}
        self.used={'clinical':0,'regen':0}
        self.records=[]

    def query(self,seat,source,query,line):
        if seat not in self.used:raise ValueError('unknown seat')
        if source not in ALLOW:raise ValueError('source not allowlisted')
        if not line:raise ValueError('query needs a discussion line')
        key=(source,json.dumps(query,sort_keys=1,separators=(',',':')))
        if key in self.cache:return self.cache[key]
        if self.used[seat]>=12:
            return make_record(source,'absent',{'absent':1,'reason':'call budget'})
        self.used[seat]+=1
        payload=self.transport(source,query) if self.transport else None
        rec=_from_payload(source,query,payload)
        self.cache[key]=rec
        self.records.append(rec)
        return rec

def _from_payload(source,query,payload):
    if not payload:return make_record(source,'absent',{'absent':1})
    parser=PARSERS.get(source)
    if parser:
        if source=='orange_book':parsed=parse_orangebook(payload,(query or {}).get('ingredient') or '')
        else:parsed=parser(payload)
        if not parsed:return make_record(source,'absent',{'absent':1})
        fields,kind,url=parsed
        return make_record(source,kind,fields,url)
    if isinstance(payload,dict) and payload.get('kind') and isinstance(payload.get('fields'),dict):
        return make_record(source,payload['kind'],payload['fields'],payload.get('url') or '')
    return make_record(source,'absent',{'absent':1})

def parse_clinicaltrials(payload):
    """Registry facts only. A study listing does not set an outcome in women."""
    study=payload
    studies=payload.get('studies') if isinstance(payload,dict) else None
    if studies is not None:
        if not studies:return None
        study=studies[0]
    proto=study.get('protocolSection') or {}
    nct=((proto.get('identificationModule') or {}).get('nctId')) or ''
    status=(proto.get('statusModule') or {}).get('overallStatus') or ''
    sex=(proto.get('eligibilityModule') or {}).get('sex') or ''
    posted=1 if study.get('hasResults') else 0
    url=('https://clinicaltrials.gov/study/'+nct) if nct else ''
    return {'nct_id':nct,'overall_status':status,'sex_eligibility':sex,'results_posted':posted},'trial',url

def parse_openfda_label(payload):
    """Label text presence only. Prose is not turned into a safety decision."""
    results=(payload or {}).get('results') or []
    if not results:return None
    item=results[0]
    warnings=item.get('warnings') or item.get('warnings_and_cautions') or ''
    interactions=item.get('drug_interactions') or ''
    names=((item.get('openfda') or {}).get('generic_name')) or []
    fields={
        'safety_text':1 if warnings else 0,
        'interaction_section':1 if interactions else 0,
        'warnings':warnings if isinstance(warnings,str) else ' '.join(warnings),
        'interactions':interactions if isinstance(interactions,str) else ' '.join(interactions),
    }
    if names:fields['ingredient']=names[0]
    return fields,'label',''

def _ingredient_matches(ingredient,wanted):
    if not wanted:return 1
    have=_stem(_norm(ingredient))
    want=_stem(_norm(wanted))
    if not have or not want:return 0
    return 1 if have==want or have.startswith(want+' ') or want.startswith(have+' ') else 0

def parse_orangebook(payload,wanted=''):
    """One listed product for the queried ingredient. A missing patent array does not mean the drug is patent-free."""
    results=(payload or {}).get('results') or []
    chosen=None
    for item in results:
        for product in item.get('products') or []:
            names=[a.get('name') for a in product.get('active_ingredients') or [] if a.get('name')]
            if len(names)!=1:continue
            if not _ingredient_matches(names[0],wanted):continue
            if 'PRESCRIPTION' in str(product.get('marketing_status') or ''):
                chosen=(item, product, names[0])
                break
        if chosen:break
    if not chosen and results and not wanted:
        item=results[0]
        product=(item.get('products') or [{}])[0]
        names=[a.get('name') for a in product.get('active_ingredients') or [] if a.get('name')]
        chosen=(item, product, names[0] if names else '')
    if not chosen or not chosen[2]:return None
    item, product, ingredient=chosen
    fields={'ingredient':ingredient,'listed':1,'dosage_form':product.get('dosage_form') or '','application_type':product.get('application_type') or ''}
    patents=item.get('patents')
    if patents is None:patents=product.get('patents')
    exclusivity=item.get('exclusivity')
    if exclusivity is None:exclusivity=product.get('exclusivity')
    if patents is not None:fields['patent_unexpired']=_unexpired(patents)
    if exclusivity is not None:fields['exclusivity_unexpired']=_unexpired(exclusivity)
    number=product.get('application_number') or ''
    url=('https://api.fda.gov/drug/orangebook.json?search=products.application_number:%s&limit=1'%number) if number else ''
    return fields,'orange_book',url

def _unexpired(entries):
    from datetime import date
    today=date.today().strftime('%Y%m%d')
    for entry in entries or []:
        raw=''.join(ch for ch in str(entry.get('expiration_date') or '') if ch.isdigit())
        if len(raw)>=8 and raw[:8]>today:return 1
    return 0

def parse_europepmc(payload):
    """Open-access citation only. The abstract is not scored as efficacy."""
    hits=((payload or {}).get('resultList') or {}).get('result') or []
    for hit in hits:
        if str(hit.get('isOpenAccess') or '') not in ('Y','1'):continue
        pmid=str(hit.get('pmid') or hit.get('id') or '')
        return {
            'pmid':pmid,
            'title':hit.get('title') or '',
            'abstract':hit.get('abstractText') or '',
        },'paper',('https://europepmc.org/article/MED/'+pmid) if pmid else ''
    return None

PARSERS={'clinicaltrials':parse_clinicaltrials,'openfda_label':parse_openfda_label,'europepmc':parse_europepmc,'orange_book':parse_orangebook}

def _orange(records,drug,suffix):
    rows=_for_drug(_by_kind(records,'orange_book'),drug)
    generic,patent='generic_'+suffix,'patent_free_'+suffix
    if not rows:return {generic:('unknown',[],'orange_book','regen'),patent:('unknown',[],'orange_book','regen')}
    ids=_ids(rows)
    unexpired=0
    listed=0
    missing=0
    for r in rows:
        if r['fields'].get('listed')==1:listed=1
        for key in ('patent_unexpired','exclusivity_unexpired'):
            flag=r['fields'].get(key)
            if flag==1:unexpired=1
            elif flag!=0:missing=1
    if unexpired:
        return {generic:('no',ids,'orange_book','regen'),patent:('no',ids,'orange_book','regen')}
    if listed and not missing:
        return {generic:('yes',ids,'orange_book','regen'),patent:('yes',ids,'orange_book','regen')}
    return {generic:('unknown',ids,'orange_book','regen'),patent:('unknown',ids,'orange_book','regen')}

def _reformulation(records,drugs):
    rows=_by_kind(records,'orange_book')
    if any(r['fields'].get('reformulation')==1 for r in rows):
        return 'no',_ids(rows)
    matched=[]
    for drug in drugs:
        mine=_for_drug(rows,drug)
        if not mine or not any(r['fields'].get('dosage_form') for r in mine):return 'unknown',_ids(mine)
        matched.extend(mine)
    return 'yes',_ids(matched)

def _efficacy(records,kinds):
    rows=[r for r in records if r.get('kind') in kinds and r['fields'].get('outcome_in_women')]
    if not rows:return 'unknown',[]
    outcomes={r['fields']['outcome_in_women'] for r in rows}
    ids=_ids(rows)
    if outcomes<={'null','unfavorable'}:return 'no',ids
    if outcomes=={'favorable'}:return 'yes',ids
    return 'unknown',ids

def _gap(records):
    found=[]
    none_ids=[]
    for r in records:
        if r.get('kind') not in ('trial','posted_result','snapshot','paper'):continue
        token=r['fields'].get('miss_type') or ''
        if token in TRIAL_MISS:found.append(r)
        elif token=='none':none_ids.append(r['id'])
    if found:return found[0]['fields']['miss_type'],_ids(found)
    if none_ids:return 'none',none_ids
    return 'unknown',[]

def _safety(records):
    labels=_by_kind(records,'label')
    ids=_ids(labels)
    if any(r['fields'].get('contraindicated_adults')==1 for r in labels):return 'no',ids
    addressed=[r for r in labels if r['fields'].get('female_safety_addressed')==1 and r['fields'].get('safety_text')==1]
    posted=[r for r in records if r.get('kind')=='posted_result' and r['fields'].get('safety_result')==1]
    if addressed and posted:return 'yes',_ids(addressed+posted)
    return 'unknown',ids

def _reproduction(records):
    labels=_by_kind(records,'label')
    lact=_by_kind(records,'lactmed')
    preg=[r['fields'].get('pregnancy') for r in labels if r['fields'].get('pregnancy')]
    if 'contraindicated' in preg:cls='contraindicated'
    elif 'excluded' in preg:cls='pregnancy_excluded'
    elif preg and set(preg)<={'acceptable'}:cls='acceptable'
    else:cls='unknown'
    ids=_ids(labels+lact)
    if any(r['fields'].get('hormonal_unmitigated')==1 for r in labels):contra='unmitigated'
    elif any(r['fields'].get('classifies_hormonal')==1 for r in labels):contra='yes'
    elif cls=='pregnancy_excluded':contra='na'
    else:contra='unknown'
    note=''
    if cls in ('acceptable','pregnancy_excluded'):
        note='Classification from records %s. No dose is stated.'%','.join(ids)
    return cls,contra,note,ids

def _ddi(records):
    labels=_by_kind(records,'label')
    ids=_ids(labels)
    if len(labels)<2 or not all(r['fields'].get('interaction_section')==1 for r in labels):
        return 'unknown',ids
    if any(r['fields'].get('names_partner_unmitigated')==1 for r in labels):return 'no',ids
    if all(r['fields'].get('classifies_pair')==1 for r in labels):return 'yes',ids
    return 'unknown',ids

def _regimen(records):
    if any(r['fields'].get('regimen_infeasible')==1 for r in records if r.get('kind') in ('label','trial','posted_result')):
        rows=[r for r in records if r['fields'].get('regimen_infeasible')==1]
        return 'no',_ids(rows)
    for r in records:
        if r.get('kind') not in ('label','trial','posted_result'):continue
        f=r['fields']
        if f.get('dose') and f.get('duration') and f.get('dosage_form'):return 'yes',[r['id']]
    return 'unknown',[]

def _class_gate(records,drug,suffix):
    rows=_for_drug(_by_kind(records,'indication'),drug)
    gate='cross_class_'+suffix
    if not rows:return {gate:('unknown',[],'indication_class','regen')}
    ids=_ids(rows)
    if any(r['fields'].get('different_class')==0 for r in rows):
        return {gate:('no',ids,'indication_class','regen')}
    if all(r['fields'].get('different_class')==1 for r in rows):
        return {gate:('yes',ids,'indication_class','regen')}
    return {gate:('unknown',ids,'indication_class','regen')}

def _offlabel(records,drugs):
    rows=[]
    for drug in drugs:rows.extend(_for_drug(_by_kind(records,'indication'),drug))
    if len(rows)<2:return 'unknown',_ids(rows)
    if any(r['fields'].get('common_offlabel')==1 for r in rows):return 'no',_ids(rows)
    if all(r['fields'].get('common_offlabel')==0 for r in rows):return 'yes',_ids(rows)
    return 'unknown',_ids(rows)

def _burden(records):
    rows=[]
    for r in records:
        female=r.get('kind')=='gbd' and r['fields'].get('sex')=='female' and _present(r['fields'].get('figure'))
        spend=r.get('kind')=='meps' and r['fields'].get('sex')=='female' and _present(r['fields'].get('expenditure'))
        if female or spend:rows.append(r)
    if rows:return 'yes',_ids(rows)
    return 'unknown',[]

def _cost(case,records):
    meps=[r for r in _by_kind(records,'meps') if _present(r['fields'].get('expenditure'))]
    totals=[r for r in meps if r['fields'].get('sex') in TOTAL_SEX]
    if totals:printed=str(totals[0]['fields']['expenditure'])
    elif meps:printed=str(meps[0]['fields']['expenditure'])
    else:printed=''
    if on_priority_list(case.get('disease')):return 'yes',_ids(totals),printed
    if not totals:return 'unknown',[],printed
    amount=_money(printed)
    if amount is None:return 'unknown',_ids(totals),printed
    if amount>=COST_BAR:return 'yes',_ids(totals),printed
    return 'no',_ids(totals),printed

def derive(case,records):
    drugs=(case.get('drug_a'),case.get('drug_b'))
    out={}
    out.update(_orange(records,drugs[0],'a'))
    out.update(_orange(records,drugs[1],'b'))
    reform,ids=_reformulation(records,drugs)
    out['no_reformulation']=(reform,ids,'dose_formulation','regen')
    efficacy,ids=_efficacy(records,EFFICACY_KINDS)
    out['wh_efficacy_in_women']=(efficacy,ids,'female_signal','clinical')
    signal,ids=_efficacy(records,SIGNAL_KINDS)
    out['clinical_signal']=(signal,ids,'trial_record','clinical')
    token,ids=_gap(records)
    out['wh_miss_token']=(token,ids,'trial_gap','clinical')
    safety,ids=_safety(records)
    out['wh_safety_in_women']=(safety,ids,'safety_reproduction','clinical')
    out['safety_acceptable']=(safety,ids,'safety_reproduction','clinical')
    cls,contra,note,ids=_reproduction(records)
    out['wh_reproductive_class']=(cls,ids,'safety_reproduction','clinical')
    out['wh_contraception_ddi']=(contra,ids,'safety_reproduction','clinical')
    out['wh_reproductive_note']=(note or 'unknown',ids,'safety_reproduction','clinical')
    ddi,ids=_ddi(records)
    out['wh_population_ddi']=(ddi,ids,'safety_reproduction','clinical')
    fit,ids=_regimen(records)
    out['wh_regimen_fit']=(fit,ids,'dose_formulation','clinical')
    out.update(_class_gate(records,drugs[0],'a'))
    out.update(_class_gate(records,drugs[1],'b'))
    off,ids=_offlabel(records,drugs)
    out['not_common_offlabel']=(off,ids,'indication_class','regen')
    cross=(out['cross_class_a'][0],out['cross_class_b'][0])
    if cross==('yes','yes'):diff='yes'
    elif 'no' in cross:diff='no'
    else:diff='unknown'
    out['different_indication']=(diff,_ids(_by_kind(records,'indication')),'indication_class','regen')
    burden,ids=_burden(records)
    out['wh_burden']=(burden,ids,'burden','regen')
    cost,ids,printed=_cost(case,records)
    out['burden_verified']=(cost,ids,'burden','regen')
    out['_expenditure']=(printed,ids,'burden','regen')
    return out

def _pack(derived):
    claims=[]
    for gate,item in derived.items():
        if gate.startswith('_'):continue
        value,ids,line,owner=item
        claims.append({'gate':gate,'value':value,'record_ids':list(ids),'line':line,'owner':owner})
    claims.sort(key=lambda c:(c['owner'],c['line'],c['gate']))
    return claims

class FactSeat:
    def __init__(self,name):
        self.name=name

    def propose(self,case,records):
        return [c for c in _pack(derive(case,records)) if c['owner']==self.name]

    def challenge(self,claim,case,records):
        item=derive(case,records).get(claim['gate'])
        if item and item[0]==claim['value']:return 'accept'
        return 'insufficient'

class OverrideSeat(FactSeat):
    """Test double. Replies replace the record-derived challenge for named gates."""

    def __init__(self,name,replies):
        self.name=name
        self.replies=dict(replies)

    def challenge(self,claim,case,records):
        if claim['gate'] in self.replies:return self.replies[claim['gate']]
        return FactSeat.challenge(self,claim,case,records)

def _sticks(owner,gate,value):
    table=CLINICAL_REJECTION if owner=='clinical' else REGEN_REJECTION
    return value in table.get(gate,())

def _write(claim,reply):
    if reply=='accept':return claim['value']
    if reply in ('reject','insufficient') and _sticks(claim['owner'],claim['gate'],claim['value']):
        return claim['value']
    return 'unknown'

def _cited(agreed_claims):
    ids=[]
    for claim in agreed_claims:
        for rid in claim['record_ids']:
            if rid not in ids:ids.append(rid)
    return ids

def _favorable(records):
    return [r for r in records if r.get('kind') in EFFICACY_KINDS and r['fields'].get('outcome_in_women')=='favorable']

def _female_rows(records):
    rows=[]
    for r in records:
        if r.get('kind')=='gbd' and r['fields'].get('sex')=='female' and _present(r['fields'].get('figure')):rows.append(r)
        if r.get('kind')=='meps' and r['fields'].get('sex')=='female' and _present(r['fields'].get('expenditure')):rows.append(r)
    return rows

def _half(record):
    fields=record['fields']
    female=fields.get('female_figure')
    if not _present(female) and fields.get('sex')=='female':female=fields.get('figure')
    both=fields.get('both_sex_figure')
    left,right=_money(female),_money(both)
    if left is None or right is None or right<=0:return 0
    return 1 if left*2>=right else 0

def rubric(case,cited,agreed):
    """Provisional 1, 3, or 5. Blank when the cited records do not meet a step."""
    out={key:'' for key in ('wh_efficacy','wh_safety','wh_burden_rating','wh_ddi','wh_stratification')}
    if agreed.get('wh_efficacy_in_women')=='yes':
        fav=_favorable(cited)
        second=len({r['id'] for r in fav})>=2
        strong=second and any(r['fields'].get('women_only')==1 or r['fields'].get('prespecified_female')==1 for r in fav)
        if strong:out['wh_efficacy']='5'
        elif second:out['wh_efficacy']='3'
        elif fav:out['wh_efficacy']='1'
    labels=[r for r in cited if r.get('kind')=='label']
    if any(r['fields'].get('safety_text')==1 for r in labels):
        extra=_by_kind(cited,'lactmed') or [r for r in cited if r.get('kind')=='posted_result' and r['fields'].get('safety_result')==1]
        clear=extra and not any(r['fields'].get('contraindicated_adults')==1 for r in labels)
        classified=clear and any(r['fields'].get('pregnancy') for r in labels) and (_by_kind(cited,'lactmed') or any(r['fields'].get('lactation') for r in labels)) and any(r['fields'].get('classifies_pair')==1 for r in labels)
        if classified:out['wh_safety']='5'
        elif clear:out['wh_safety']='3'
        else:out['wh_safety']='1'
    female=_female_rows(cited)
    gbd=any(r.get('kind')=='gbd' for r in female)
    meps=any(r.get('kind')=='meps' for r in female)
    if female and any(_half(r) for r in female):out['wh_burden_rating']='5'
    elif gbd and meps:out['wh_burden_rating']='3'
    elif female:out['wh_burden_rating']='1'
    sections=[r for r in labels if r['fields'].get('interaction_section')==1]
    if len(sections)>=2:
        quiet=not any(r['fields'].get('names_partner_unmitigated')==1 for r in sections)
        full=quiet and any(r['fields'].get('classifies_pair')==1 and r['fields'].get('classifies_hormonal')==1 for r in sections)
        if full:out['wh_ddi']='5'
        elif quiet:out['wh_ddi']='3'
        else:out['wh_ddi']='1'
    sex=_norm(case.get('proposed_sex'))
    adults=_norm(case.get('wh_adults_only'))
    if sex=='women' and adults=='yes':
        cls=agreed.get('wh_reproductive_class')
        token=agreed.get('wh_miss_token')
        if cls in ('acceptable','pregnancy_excluded') and token in TRIAL_MISS:out['wh_stratification']='5'
        elif cls in ('acceptable','pregnancy_excluded'):out['wh_stratification']='3'
        else:out['wh_stratification']='1'
    return out

def _coverage(agreed):
    hit=[]
    if agreed.get('burden_verified')=='yes':hit.append('E1')
    if agreed.get('cross_class_a')=='yes' and agreed.get('cross_class_b')=='yes':hit.append('E2')
    if agreed.get('not_common_offlabel')=='yes':hit.append('E3')
    if agreed.get('patent_free_a')=='yes' and agreed.get('patent_free_b')=='yes':hit.append('E4')
    if agreed.get('no_reformulation')=='yes':hit.append('E5')
    if agreed.get('clinical_signal')=='yes':hit.append('E6')
    if agreed.get('wh_safety_in_women')=='yes':hit.append('C3')
    if agreed.get('wh_efficacy_in_women')=='yes':hit.append('C4')
    if agreed.get('wh_population_ddi')=='yes':hit.append('C5')
    if agreed.get('wh_regimen_fit')=='yes':hit.append('C6')
    return ','.join(hit)

def _queue_note(case):
    pair=tuple(sorted([_norm(case.get('drug_a')),_norm(case.get('drug_b'))]))
    for item in case.get('accepted_pairs') or []:
        other=tuple(sorted([_norm(item[0]),_norm(item[1])]))
        if pair==other:return 'near-duplicate science with an accepted pair'
    return ''

def _lactation(records):
    rows=_by_kind(records,'lactmed')
    if not rows:return ''
    return rows[0]['fields'].get('lactation') or ''

def _compose(agreed):
    efficacy=agreed.get('wh_efficacy_in_women')
    token=agreed.get('wh_miss_token')
    diff=agreed.get('different_indication')
    if efficacy=='yes' and token in TRIAL_MISS and diff=='yes':
        return 'yes',token+'|different_indication'
    if diff=='no' or token=='none':return 'no',''
    return 'unknown',''

def run_session(case,records,clinical=None,regen=None,rating_rejects=()):
    if case.get('thread')=='design':raise ValueError('design thread cannot write a candidate row')
    records=list(records)
    clinical=clinical or FactSeat('clinical')
    regen=regen or FactSeat('regen')
    transcript=[{'type':'record','id':r['id'],'source':r['source'],'kind':r['kind'],'url':r.get('url') or ''} for r in records]
    agreed={}
    accepted=[]
    for claim in clinical.propose(case,records)+regen.propose(case,records):
        other=regen if claim['owner']=='clinical' else clinical
        reply=other.challenge(claim,case,records)
        transcript.append({'type':'claim','gate':claim['gate'],'value':claim['value'],'record_ids':claim['record_ids'],'seat':claim['owner'],'line':claim.get('line') or '','text':claim.get('text') or ''})
        transcript.append({'type':'challenge','gate':claim['gate'],'reply':reply,'seat':other.name})
        if reply=='insufficient':
            transcript.append({'type':'claim','gate':claim['gate'],'value':claim['value'],'record_ids':claim['record_ids'],'seat':claim['owner'],'revision':1})
            reply=other.challenge(claim,case,records)
            transcript.append({'type':'challenge','gate':claim['gate'],'reply':reply,'seat':other.name,'revision':1})
        value=_write(claim,reply)
        agreed[claim['gate']]=value
        if value==claim['value'] and reply=='accept':accepted.append(claim)
    for seat in (clinical,regen):
        extra=getattr(seat,'discards',None)
        if not extra:continue
        for text in extra():
            if text:transcript.append({'type':'discard','seat':seat.name,'text':text})
    unapp,miss=_compose(agreed)
    agreed['wh_unappreciated']=unapp
    cited_ids=set(_cited(accepted))
    cited=[r for r in records if r['id'] in cited_ids]
    ratings=rubric(case,cited,agreed)
    for name in rating_rejects:ratings[name]=''
    urls=[]
    for r in cited:
        if r.get('url') and r['url'] not in urls:urls.append(r['url'])
    url_text=' '.join(urls)
    note=agreed.get('wh_reproductive_note')
    row={
        'disease':case.get('disease') or '',
        'drug_a':case.get('drug_a') or '',
        'drug_b':case.get('drug_b') or '',
        'source':case.get('source') or '',
        'draco_score':case.get('draco_score',''),
        'evidence_urls':url_text,
        'proposed_sex':case.get('proposed_sex') or 'unknown',
        'wh_adults_only':case.get('wh_adults_only') or 'unknown',
        'wh_evidence_urls':url_text,
        'wh_unappreciated':unapp,
        'wh_miss_type':miss,
        'wh_reproductive_note':'' if note in (None,'','unknown') else note,
    }
    for gate in GATES:row[gate]=agreed.get(gate,'unknown')
    for key in WEIGHTS:row[key]=case.get(key,'')
    for key in ('wh_burden','wh_efficacy_in_women','wh_safety_in_women','wh_population_ddi','wh_regimen_fit','wh_reproductive_class','wh_contraception_ddi'):
        row[key]=agreed.get(key,'unknown')
    row.update(ratings)
    status,score,reason,wh_status,wh_priority,wh_reason=annotate(row)
    if status=='excluded' or wh_status in ('excluded','miss'):lead='not a lead'
    elif status=='rankable' and wh_status=='hit':lead='discussion-complete lead'
    else:lead='partial'
    transcript.append({'type':'synthesis','lead':lead,'coverage':_coverage(agreed)})
    digest=hashlib.sha256()
    for r in records:digest.update(r['digest'].encode())
    return {
        'case_id':case.get('case_id') or '',
        'criteria_version':VERSION,
        'criteria_ids':[item[0] for item in ITEMS],
        'snapshot':digest.hexdigest()[:16],
        'row':row,
        'lead':lead,
        'status':status,
        'wh_status':wh_status,
        'regen_score':score,
        'wh_priority':wh_priority,
        'reason':reason,
        'wh_reason':wh_reason,
        'burden_expenditure':agreed.get('_expenditure') or derive(case,records)['_expenditure'][0],
        'lactation':_lactation(records),
        'coverage':_coverage(agreed),
        'queue_note':_queue_note(case),
        'transcript':transcript,
    }
