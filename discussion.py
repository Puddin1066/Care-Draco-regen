"""Text turns for the two CARE seats.

A turn is JSON lines. A claim with no record id is discarded. A claim whose
records do not support the value is discarded. Research prioritization only.
docs/two-model-exchange-spec.md
"""
import json
from urllib.parse import urlencode
from exchange import derive

SPEAKERS={'clinical':'Clinical and sciences','regen':'ReGen identification'}
REPLIES=('accept','reject','insufficient')
LIVE_SOURCES=('clinicaltrials','openfda_label','europepmc')
LINE_ORDER=('trial_record','female_signal','trial_gap','safety_reproduction','dose_formulation','orange_book','indication_class','burden')
OPEN_LINES={
    'trial_record':'trial record',
    'female_signal':'female signal',
    'trial_gap':'trial gap',
    'safety_reproduction':'safety and reproduction',
    'dose_formulation':'dose and formulation',
    'orange_book':'Orange Book eligibility',
    'indication_class':'indication class',
    'burden':'burden',
}

def live_url(source,query):
    """Public endpoints that need no login. Other allowlisted sources are files."""
    query=query or {}
    if source=='clinicaltrials':
        return 'https://clinicaltrials.gov/api/v2/studies?'+urlencode({'query.term':query.get('term') or '','pageSize':'1','format':'json'})
    if source=='openfda_label':
        return 'https://api.fda.gov/drug/label.json?'+urlencode({'search':query.get('search') or '','limit':'1'})
    if source=='europepmc':
        return 'https://www.ebi.ac.uk/europepmc/webservices/rest/search?'+urlencode({'query':query.get('query') or '','format':'json','pageSize':'5'})
    if source=='orange_book':
        return 'https://api.fda.gov/drug/orangebook.json?'+urlencode({'search':'products.active_ingredients.name:"%s"'%(query.get('ingredient') or ''),'limit':'5'})
    raise ValueError('source is not an open call')

def http_transport(opener):
    """opener(url) returns a status code and a body. Empty or failed calls return no payload."""
    def transport(source,query):
        status,body=opener(live_url(source,query))
        if status!=200 or not body:return None
        try:return json.loads(body)
        except (TypeError,ValueError,json.JSONDecodeError):return None
    return transport

def supported(case,records,claim):
    ids=list(claim.get('record_ids') or [])
    if not ids:return 0
    known={r['id'] for r in records}
    if any(rid not in known for rid in ids):return 0
    item=derive(case,records).get(claim.get('gate'))
    if not item or item[0]!=claim.get('value'):return 0
    if set(ids)!=set(item[1]):return 0
    return 1

def parse_turn(text):
    """Return claims, replies, and discarded prose."""
    claims,replies,asides=[],{},[]
    for raw in str(text or '').splitlines():
        line=raw.strip()
        if not line:continue
        try:item=json.loads(line)
        except (TypeError,ValueError,json.JSONDecodeError):
            asides.append(line)
            continue
        if not isinstance(item,dict):
            asides.append(line)
            continue
        kind=item.get('type')
        if kind=='claim':
            claims.append({
                'gate':str(item.get('gate') or ''),
                'value':'' if item.get('value') is None else str(item.get('value')),
                'record_ids':[str(rid) for rid in (item.get('record_ids') or []) if str(rid).strip()],
                'line':str(item.get('line') or ''),
                'text':str(item.get('text') or ''),
            })
        elif kind=='challenge':
            reply=str(item.get('reply') or '')
            replies[str(item.get('gate') or '')]=reply if reply in REPLIES else 'insufficient'
        else:
            asides.append(str(item.get('text') or line))
    return claims,replies,asides

def _by_id(records):
    return {r['id']:r for r in records}

def _sources(ids,records):
    found=_by_id(records)
    names=[]
    for rid in ids:
        rec=found.get(rid)
        if not rec:continue
        label=rec.get('url') or rid
        if label not in names:names.append(label)
    return ', '.join(names)

def gate_sentence(claim,records):
    if claim.get('text'):return claim['text']
    gate,value=claim.get('gate'),claim.get('value')
    sources=_sources(claim.get('record_ids') or [],records)
    if gate=='wh_efficacy_in_women' and value=='yes':
        return 'The cited records report a favorable outcome in women. Female efficacy is yes. Sources: %s.'%sources
    if gate=='wh_efficacy_in_women' and value=='no':
        return 'The cited records report a null or unfavorable outcome in women. Female efficacy is no. Sources: %s.'%sources
    if gate=='wh_miss_token':
        return 'The earlier trials show the gap %s. Sources: %s.'%(value,sources)
    if gate=='clinical_signal' and value=='yes':
        return 'A posted human result supports a clinical signal. Sources: %s.'%sources
    if gate=='wh_safety_in_women' and value=='yes':
        return 'The label and a posted safety result address adult women. Sources: %s.'%sources
    if gate=='wh_safety_in_women' and value=='no':
        return 'The cited label contraindicates this adult population. Sources: %s.'%sources
    if gate=='wh_reproductive_class':
        return 'Reproductive class is %s. Sources: %s.'%(value,sources)
    if gate=='wh_population_ddi' and value=='yes':
        return 'Both labels classify the pair interaction. Sources: %s.'%sources
    if gate=='wh_regimen_fit' and value=='yes':
        return 'A cited label gives the studied dose, duration, and current dosage form. Sources: %s.'%sources
    if gate in ('patent_free_a','patent_free_b') and value=='yes':
        return '%s is yes. The cited Orange Book rows show no unexpired patent or exclusivity. Sources: %s.'%(gate,sources)
    if gate in ('patent_free_a','patent_free_b') and value=='no':
        return '%s is no. An Orange Book row shows an unexpired patent or exclusivity. Sources: %s.'%(gate,sources)
    if gate in ('generic_a','generic_b') and value=='yes':
        return '%s is yes from the cited Orange Book listing. Sources: %s.'%(gate,sources)
    if gate=='no_reformulation' and value=='yes':
        return 'Both ingredients already have a dosage form, so no new formulation is required. Sources: %s.'%sources
    if gate in ('cross_class_a','cross_class_b') and value=='yes':
        return '%s is yes. The labeled class differs from the proposed use. Sources: %s.'%(gate,sources)
    if gate=='different_indication' and value=='yes':
        return 'The proposed use is a different indication from both labels. Sources: %s.'%sources
    if gate=='not_common_offlabel' and value=='yes':
        return 'The cited labels do not show this as a common off-label use. Sources: %s.'%sources
    if gate=='wh_burden' and value=='yes':
        return 'A female-specific burden figure is cited. Sources: %s.'%sources
    if gate=='burden_verified' and value=='yes':
        return 'The printed total-population expenditure meets the published bar, or the condition is on the named priority list. Sources: %s.'%sources
    if gate=='burden_verified' and value=='no':
        return 'The printed total-population expenditure is below the published bar. The figure is stored as printed. Sources: %s.'%sources
    return '%s is %s. Sources: %s.'%(gate,value,sources or 'none')

def script_from(name,case,records,aside=''):
    """A saved turn that says only what the records support, plus an optional unsourced aside."""
    from exchange import _pack
    lines=[]
    for claim in _pack(derive(case,records)):
        if claim['value'] in ('unknown',''):continue
        if claim['owner']==name:
            lines.append(json.dumps({
                'type':'claim','gate':claim['gate'],'value':claim['value'],
                'record_ids':claim['record_ids'],'line':claim['line'],
                'text':gate_sentence(claim,records),
            },separators=(',',':')))
        else:
            lines.append(json.dumps({'type':'challenge','gate':claim['gate'],'reply':'accept'},separators=(',',':')))
    if aside:lines.append(aside)
    return '\n'.join(lines)

class PromptSeat:
    """Reads one text turn. Unsupported or unsourced lines are discarded."""

    def __init__(self,name,text):
        self.name=name
        claims,replies,asides=parse_turn(text)
        self._claims=claims
        self._replies=replies
        self._pending=list(asides)
        self._dropped=[]

    def propose(self,case,records):
        kept=[]
        for claim in self._claims:
            claim=dict(claim,owner=self.name)
            if supported(case,records,claim):kept.append(claim)
            else:self._dropped.append(claim.get('text') or claim.get('gate') or 'unsourced claim')
        self._dropped.extend(self._pending)
        self._pending=[]
        return kept

    def challenge(self,claim,case,records):
        reply=self._replies.get(claim['gate'],'insufficient')
        if reply=='accept' and not supported(case,records,claim):return 'insufficient'
        return reply if reply in REPLIES else 'insufficient'

    def discards(self):
        return list(self._dropped)

QUIET={'safety_acceptable','wh_reproductive_note','wh_contraception_ddi','generic_a','generic_b'}

def narrate(case, records):
    """Say what the public records contain, including the gates that stay unknown."""
    from criteria_card import on_priority_list
    lines=['Clinical and sciences:']
    trials=[r for r in records if r.get('kind')=='trial']
    papers=[r for r in records if r.get('kind')=='paper']
    labels=[r for r in records if r.get('kind')=='label']
    if not trials:
        lines.append('No ClinicalTrials.gov study was retrieved. Female efficacy stays unknown.')
    for rec in trials:
        fields=rec['fields']
        lines.append('Retrieved %s, status %s, sex eligibility %s, results posted %s. %s This registry record has no outcome in women, so female efficacy stays unknown.'%(
            fields.get('nct_id') or rec['id'], fields.get('overall_status') or 'unspecified', fields.get('sex_eligibility') or 'unspecified',
            fields.get('results_posted'), rec.get('url') or ''))
    if not papers:
        lines.append('No open-access paper was retrieved.')
    for rec in papers:
        fields=rec['fields']
        title=str(fields.get('title') or '').strip()
        lines.append('Retrieved Europe PMC %s. %s %s The paper record has no outcome field, so it does not set female efficacy.'%(
            fields.get('pmid') or rec['id'], title, rec.get('url') or ''))
    if not labels:
        lines.append('No label was retrieved. Safety stays unknown.')
    else:
        named=', '.join(str(r['fields'].get('ingredient') or 'unspecified ingredient') for r in labels)
        lines.append('Retrieved %d label(s): %s. Warning text is stored. None of these records classifies pregnancy, female safety for a proposed use, or an interaction between the two drugs. Safety, reproduction, and regimen fit stay unknown.'%(len(labels), named))
    lines.append('')
    lines.append('ReGen identification:')
    books=[r for r in records if r.get('kind')=='orange_book']
    if not books:
        lines.append('No Orange Book row was retrieved. A missing row is not evidence that either drug is generic or patent-free. Those gates stay unknown.')
    for rec in books:
        fields=rec['fields']
        patent='an unexpired patent is listed' if fields.get('patent_unexpired')==1 else 'no patent array was on the row' if 'patent_unexpired' not in fields else 'the listed patent dates are not after today'
        lines.append('Orange Book lists %s, application type %s, dosage form %s. %s. %s'%(
            fields.get('ingredient'), fields.get('application_type') or 'unspecified', fields.get('dosage_form') or 'unspecified', patent, rec.get('url') or ''))
    if on_priority_list(case.get('disease')):
        lines.append('The condition is on the named priority list, so the cost gate can close. No female-specific burden figure was retrieved, so female burden stays unknown.')
    else:
        lines.append('No female burden figure and no total-population expenditure were retrieved, and the condition is not on the named priority list. Both burden gates stay unknown.')
    return '\n'.join(lines)

def render_discussion(session):
    """Readable two-seat conversation and the shortlist line for one case."""
    row=session['row']
    packet=[{'id':item['id'],'url':item.get('url') or ''} for item in session['transcript'] if item.get('type')=='record']
    lines=[]
    lines.append('Case %s: %s + %s for %s.'%(session.get('case_id') or 'unspecified',row.get('drug_a'),row.get('drug_b'),row.get('disease')))
    lines.append('DRACO score %s is the queue position only.'%row.get('draco_score'))
    challenges={}
    for msg in session['transcript']:
        if msg.get('type')=='challenge' and msg.get('gate') and msg['gate'] not in challenges:
            challenges[msg['gate']]=msg
    by_line={}
    for msg in session['transcript']:
        if msg.get('type')!='claim' or msg.get('revision'):continue
        if msg.get('value') in ('unknown','') or msg.get('gate') in QUIET:continue
        by_line.setdefault(msg.get('line') or 'other',[]).append(msg)
    for line in list(LINE_ORDER)+[name for name in by_line if name not in LINE_ORDER]:
        claims=by_line.get(line) or []
        if not claims:continue
        groups=[]
        for claim in claims:
            if not groups or groups[-1][0]!=claim['seat']:groups.append((claim['seat'],[]))
            groups[-1][1].append(claim)
        for seat,group in groups:
            lines.append('')
            lines.append('%s, %s:'%(SPEAKERS.get(seat,seat),OPEN_LINES.get(line,line)))
            for claim in group:
                lines.append(claim.get('text') or gate_sentence(claim,packet))
            replies=[challenges[c['gate']]['reply'] for c in group if c['gate'] in challenges]
            if not replies:continue
            other=SPEAKERS.get(challenges[group[0]['gate']]['seat'],'')
            if all(reply=='accept' for reply in replies):word='I accept those cited records.'
            elif 'reject' in replies:word='I reject that reading.'
            else:word='The records are not sufficient.'
            lines.append('%s: %s'%(other,word))
    discarded=[msg for msg in session['transcript'] if msg.get('type')=='discard']
    if discarded:
        lines.append('')
        lines.append('Set aside, no usable record:')
        for msg in discarded:
            lines.append('%s: %s'%(SPEAKERS.get(msg['seat'],msg['seat']),msg['text']))
    open_lines=[OPEN_LINES[name] for name in LINE_ORDER if name not in by_line]
    lines.append('')
    if open_lines:lines.append('Still open: %s.'%', '.join(open_lines))
    else:lines.append('Required lines are closed.')
    lines.append('Shortlist: %s.'%session.get('lead'))
    if session.get('wh_status')=='hit':
        lines.append('Women\'s health priority %s. Provisional regen score %s.'%(session.get('wh_priority'),session.get('regen_score')))
    lines.append('Research prioritization only. This is not a treatment recommendation.')
    return '\n'.join(lines)
