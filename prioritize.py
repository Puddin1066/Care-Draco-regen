"""Order a women's-health review queue from published DRACO triplets.

The published score decides which pair is read next. It does not set
efficacy, safety, generic status, or a women's-health hit. Pregnancy-specific
conditions stay off the queue. python prioritize.py --check N retrieves
public records for the first N rows. Research prioritization only.
"""
import argparse,urllib.request
from pathlib import Path
from ingest import read_predictions
from model_scores import ENCORE_PAGE,attach_model_scores,read_score_table,score_line
from rank import annotate

TABLE=Path('upstream/final_result_tables_mapping/top_3_triplets_per_condition_w_names.csv')
MADRIGAL_TABLE=Path('upstream/madrigal_scores.csv')
TABLE_URL='https://raw.githubusercontent.com/jke20/DRACO-DRug-combinAtion-for-COnditions/main/final_result_tables_mapping/top_3_triplets_per_condition_w_names.csv'
FEMALE_STEMS=(
    'endometriosis','polycystic ovary','breast','ovarian','uterine','uterus','endometr',
    'cervix','cervical','fallopian','vulva','adnex','postmenopausal','menopause',
)
PREGNANCY_STEMS=(
    'pregnancy','postpartum','preeclampsia','pre eclampsia','eclampsia','gestational',
    'abortion','hyperstimulation',
)
NOT_A_DRUG=('ethanol','alcohol','placebo','oxygen','water')
CANCER_STEMS=('cancer','carcinoma','neoplasm','leukemia','lymphoma','melanoma','sarcoma','myeloma')
PRIORITY=(
    (('alzheimer','dementia'),'alzheimers disease and related dementias'),
    (('heart failure','coronary','hypertension','myocardial','arteriosclerosis','atherosclerosis'),'common cardiovascular diseases'),
    (('depress','anxiety','schizophren','bipolar','psychotic'),'common mental health conditions'),
    (('parkinson','epilep','stroke','migraine'),'common neurologic conditions'),
    (('diabetes',),'diabetes'),
    (('osteoarthritis',),'osteoarthritis'),
    (('alcohol use','alcohol related','alcohol induced','opioid'),'substance use disorders including alcohol'),
    (('kidney failure','kidney disease','chronic kidney','renal insufficiency','renal failure'),'chronic kidney disease'),
)

def _norm(value):
    return ' '.join(str(value or '').casefold().replace('-',' ').split())

def classify(disease):
    """Return proposed_sex and the inclusion reason, or None when the condition stays off this queue."""
    name=_norm(disease)
    if any(stem in name for stem in PREGNANCY_STEMS):return None
    female=any(stem in name for stem in FEMALE_STEMS)
    if female and 'cervical' in name and 'migraine' in name:female=0
    priority=''
    for stems,label in PRIORITY:
        if any(stem in name for stem in stems):
            priority=label
            break
    if female:
        why='the condition name denotes a female population'
        if priority:why='%s, and it maps to %s'%(why,priority)
        return 'women',why
    if priority:return 'both',priority
    return None

def _blocked(name):
    return _norm(name) in NOT_A_DRUG

def regen_priority(disease):
    """Named ReGen priority for a condition, or None. Pregnancy-specific names stay off."""
    name=_norm(disease)
    if any(stem in name for stem in PREGNANCY_STEMS):return None
    if any(stem in name for stem in CANCER_STEMS):return 'cancer and cancer related conditions'
    for stems,label in PRIORITY:
        if any(stem in name for stem in stems):return label
    return None

def _population(disease):
    name=_norm(disease)
    female=any(stem in name for stem in FEMALE_STEMS)
    if female and 'cervical' in name and 'migraine' in name:female=0
    return 'women' if female else 'both'

def build_unmet(predictions):
    """Highest published DRACO pair for each ReGen unmet condition. Scores from other models are attached later."""
    chosen={}
    for row in predictions:
        if _blocked(row.get('drug_a')) or _blocked(row.get('drug_b')):continue
        label=regen_priority(row.get('disease'))
        if not label:continue
        item=dict(row,proposed_sex=_population(row.get('disease')),queue_reason=label,wh_adults_only='yes')
        key=(item['disease'].strip().casefold(),*sorted([item['drug_a'].strip().casefold(),item['drug_b'].strip().casefold()]))
        if key not in chosen or float(item['draco_score'])>float(chosen[key]['draco_score']):chosen[key]=item
    out=list(chosen.values())
    out.sort(key=queue_sort_key,reverse=1)
    return out

def build_queue(predictions):
    chosen={}
    for row in predictions:
        if _blocked(row.get('drug_a')) or _blocked(row.get('drug_b')):continue
        found=classify(row.get('disease'))
        if not found:continue
        sex,why=found
        item=dict(row,proposed_sex=sex,queue_reason=why,wh_adults_only='yes')
        key=(item['disease'].strip().casefold(),*sorted([item['drug_a'].strip().casefold(),item['drug_b'].strip().casefold()]))
        if key not in chosen or float(item['draco_score'])>float(chosen[key]['draco_score']):chosen[key]=item
    out=list(chosen.values())
    out.sort(key=queue_sort_key,reverse=1)
    return out

def queue_sort_key(row):
    status=row.get('main_status') or ''
    wh=row.get('wh_status') or ''
    rankable=status=='rankable'
    hit=rankable and wh=='hit'
    priority=row.get('wh_priority')
    whn=priority if hit and isinstance(priority,(int,float)) and priority>0 else -1
    regen=row.get('regen_score')
    score=regen if rankable and isinstance(regen,(int,float)) else -1
    return (1 if rankable else 0,1 if hit else 0,whn,score,float(row['draco_score']))

def lookups(case):
    drug_a=str(case['drug_a']).upper()
    drug_b=str(case['drug_b']).upper()
    disease=case['disease']
    return (
        ('clinical','clinicaltrials',{'term':'%s %s women'%(case['drug_a'],disease)},'trial_record'),
        ('clinical','openfda_label',{'search':'openfda.generic_name.exact:"%s"'%drug_a},'safety_reproduction'),
        ('clinical','europepmc',{'query':'%s %s women OPEN_ACCESS:Y'%(case['drug_a'],disease)},'female_signal'),
        ('regen','openfda_label',{'search':'openfda.generic_name.exact:"%s"'%drug_b},'safety_reproduction'),
        ('regen','orange_book',{'ingredient':drug_a},'orange_book'),
        ('regen','orange_book',{'ingredient':drug_b},'orange_book'),
    )

def cite_records(records):
    """Name each retrieved public record. An empty lookup stays unknown and fills no gate."""
    lines=[]
    for record in records:
        fields=record.get('fields') or {}
        kind=record.get('kind')
        url=record.get('url') or ''
        if kind=='absent' or fields.get('absent')==1:
            lines.append('%s: no record returned. That lookup stays unknown.'%record.get('source'))
            continue
        if kind=='trial':
            lines.append('ClinicalTrials.gov %s, status %s, sex %s, results posted %s. %s This registry row has no outcome in women, so female efficacy stays unknown.'%(fields.get('nct_id') or record['id'],fields.get('overall_status') or 'unknown',fields.get('sex_eligibility') or 'unknown',fields.get('results_posted'),url))
        elif kind=='label':
            lines.append('openFDA label %s for %s. Warning text is stored. This label does not classify pregnancy, female safety, or the pair. %s'%(record['id'],fields.get('ingredient') or 'unspecified ingredient',url))
        elif kind=='paper':
            lines.append('Europe PMC %s. %s %s The paper record has no outcome field, so it does not set female efficacy.'%(fields.get('pmid') or record['id'],fields.get('title') or '',url))
        elif kind=='orange_book':
            if 'patent_unexpired' not in fields and 'exclusivity_unexpired' not in fields:
                patent='no patent array was on the row, so patent status stays unknown'
            elif fields.get('patent_unexpired')==1 or fields.get('exclusivity_unexpired')==1:
                patent='an unexpired patent or exclusivity date is listed'
            else:
                patent='the listed dates are not after today'
            lines.append('Orange Book %s, application type %s, dosage form %s. %s. %s'%(fields.get('ingredient') or 'unspecified ingredient',fields.get('application_type') or 'unknown',fields.get('dosage_form') or 'unknown',patent,url))
        else:
            lines.append('%s %s %s'%(record.get('source'),kind,url or record.get('id')))
    return lines

def apply_session(item,session,records):
    item.update(session['row'])
    item['lead']=session['lead']
    item['main_status']=session['status']
    item['wh_status']=session['wh_status']
    item['wh_priority']=session['wh_priority']
    item['regen_score']=session['regen_score']
    item['citations']=cite_records(records)
    parts=['Lead: %s.'%session['lead'],'Women\'s-health status %s.'%session['wh_status']]
    if session['status']=='excluded' and session['reason']:
        parts.append('Eligibility excluded on %s.'%session['reason'])
    elif session['reason']:
        parts.append('Main gates open: %s.'%session['reason'])
    if session['wh_reason']:
        parts.append('Women\'s-health gates open: %s.'%session['wh_reason'])
    item['open_reason']=' '.join(parts)

def check_head(queue,count,transport):
    """Retrieve public records for the first count rows. An empty lookup stays unknown."""
    from exchange import Broker,run_session
    checked=0
    for item in list(queue):
        if checked>=count:break
        broker=Broker(transport)
        case={
            'case_id':'queue-%s'%checked,
            'disease':item['disease'],
            'drug_a':item['drug_a'],
            'drug_b':item['drug_b'],
            'source':item.get('source') or '',
            'draco_score':item['draco_score'],
            'proposed_sex':item['proposed_sex'],
            'wh_adults_only':'yes',
        }
        for seat,source,query,line in lookups(case):
            broker.query(seat,source,query,line)
        apply_session(item,run_session(case,broker.records),broker.records)
        checked+=1
    queue.sort(key=queue_sort_key,reverse=1)
    return checked

def format_queue(rows,checked,unmet=0):
    if unmet:
        lines=[
            'ReGen unmet-condition combination queue. The published DRACO score decides which pair is read next. It is not efficacy, safety, or award likelihood.',
            'TxGNN is a separate drug-disease score for drug A, then drug B. Encore and Madrigal are separate pair scores. A blank published score stays unknown.',
            'TxGNN cells stay unknown. Dataverse 10.7910/DVN/IXA7BM publishes the knowledge graph and no prediction-score file, and txgnn.org returned no record on this lookup.',
            'Project Encore has no public score release (%s). A loaded Madrigal value is the highest raw DrugBank-outcome decoder score from the published checkpoint. It is not a normalized rank and it is not efficacy. A drug missing from that embedding stays unknown.'%ENCORE_PAGE,
            'Pregnancy-specific conditions are left off this queue. %s rows. Public records retrieved for %s.'%(len(rows),checked),
            '',
        ]
    else:
        lines=[
            'Women\'s-health review queue. The published DRACO score decides which pair is read next. It is not efficacy, safety, or award likelihood.',
            'TxGNN, Encore, and Madrigal stay in their own columns. A blank published score stays unknown. None of them is a women\'s-health hit.',
            'A discussion-complete lead still needs a cited female signal, a cited trial gap, and a different labeled indication.',
            'Pregnancy-specific conditions are left off this queue. %s rows. Public records retrieved for %s.'%(len(rows),checked),
            '',
        ]
    for index,row in enumerate(rows,1):
        note=row.get('open_reason') or 'Not checked against public records. Status stays review.'
        lines.append('%s. %s + %s for %s'%(index,row['drug_a'],row['drug_b'],row['disease']))
        lines.append('   DRACO %s. Population %s. Women\'s-health status %s. Included because %s.'%(row['draco_score'],row['proposed_sex'],row.get('wh_status') or 'review',row['queue_reason']))
        lines.append('   %s'%score_line(row))
        lines.append('   %s'%note)
        for cite in row.get('citations') or []:
            lines.append('   %s'%cite)
    lines.append('')
    lines.append('Research prioritization only. This is not a treatment recommendation.')
    return '\n'.join(lines)

def ensure_table(path):
    if path.exists():return
    path.parent.mkdir(parents=1,exist_ok=1)
    urllib.request.urlretrieve(TABLE_URL,path)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--input',default=str(TABLE))
    p.add_argument('--check',type=int,default=0)
    p.add_argument('--scores',default='')
    p.add_argument('--unmet',action='store_const',const=1,default=0)
    args=p.parse_args()
    path=Path(args.input)
    if path==TABLE:ensure_table(path)
    predictions=read_predictions(path)
    queue=build_unmet(predictions) if args.unmet else build_queue(predictions)
    score_path=args.scores
    if not score_path and MADRIGAL_TABLE.exists():score_path=str(MADRIGAL_TABLE)
    table=read_score_table(score_path) if score_path else None
    attach_model_scores(queue,table)
    checked=0
    if args.check>0:
        from discussion import http_transport
        def opener(url):
            req=urllib.request.Request(url,headers={'User-Agent':'CARE-Draco-regen research lookup'})
            try:
                with urllib.request.urlopen(req,timeout=40) as resp:
                    return resp.status,resp.read().decode('utf-8','replace')
            except Exception as exc:
                code=getattr(exc,'code',None)
                print('Lookup did not return a record',code or type(exc).__name__,url.split('?')[0])
                return 0,''
        checked=check_head(queue,args.check,http_transport(opener))
    else:
        for row in queue:
            status,score,reason,wh_status,wh_priority,wh_reason=annotate(row)
            row['main_status']=status
            row['wh_status']=wh_status
            row['wh_priority']=wh_priority
            row['regen_score']=score
            row['open_reason']='Not checked against public records. Women\'s-health status %s.'%wh_status
    print(format_queue(queue,checked,args.unmet))

if __name__=='__main__':main()
