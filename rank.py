"""Rank evidence-annotated predictions, not raw associations alone.
Required CSV columns: disease,drug_a,drug_b,source,draco_score,evidence_urls,
the gates (yes/no/unknown) and reviewer ratings (0..5).

Women's-health columns are optional. A missing proposed_sex leaves that lens
in review and leaves regen_score unchanged. Rankable hits, pairs with a cited
female signal that earlier trials and labeled indications did not target, sort
ahead of other rankable pairs. docs/womens-health-perspective.md
"""
import argparse,csv,math
from womens_health import assess_womens_health,integrate
GATES=('generic_a','generic_b','patent_free_a','patent_free_b','no_reformulation','burden_verified','cross_class_a','cross_class_b','clinical_signal','safety_acceptable','not_common_offlabel')
WEIGHTS={'human_efficacy':40,'safety':20,'mechanistic_rationale':15,'nonclinical':10,'regimen':10,'stratification':5}
def assess(r):
    # Conservative internal screening policy, not official NIH scoring.
    failures=[g for g in GATES if r.get(g)=='no']
    unknown=[g for g in GATES if r.get(g)!='yes' and g not in failures]
    if not r.get('evidence_urls') or not r.get('source'): unknown.append('provenance')
    if failures:return 'excluded',None,','.join(failures)
    if unknown:return 'review',None,','.join(unknown)
    try:
        v={k:float(r[k]) for k in WEIGHTS}
        if not all(math.isfinite(x) and 0<=x<=5 for x in v.values()):raise ValueError()
        d=float(r['draco_score'])
        if not math.isfinite(d) or not 0<=d<=1:raise ValueError()
    except (KeyError,ValueError,TypeError):return 'review',None,'missing or invalid ratings'
    return 'rankable',sum(v[k]*w/5 for k,w in WEIGHTS.items()),''
def annotate(r):
    status,score,reason=assess(r)
    wh_status,wh_priority,wh_reason=assess_womens_health(r)
    return integrate(r.get('proposed_sex'),status,score,reason,wh_status,wh_priority,wh_reason)
def sort_key(r):
    rankable=r['status']=='rankable'
    hit=rankable and r.get('wh_status')=='hit'
    score=r['regen_score'] if rankable and isinstance(r['regen_score'],(int,float)) else -1
    priority=r.get('wh_priority')
    wh=priority if hit and isinstance(priority,(int,float)) and priority>0 else -1
    draco=float(r['draco_score']) if rankable else -1
    return (rankable,hit,wh,score,draco)
def ordered(rows):
    seen=set();out=[]
    for r in rows:
        key=(r['disease'].strip().casefold(),*sorted([r['drug_a'].strip().casefold(),r['drug_b'].strip().casefold()]))
        if key in seen:raise ValueError('Duplicate pair: '+str(key))
        seen.add(key)
        status,score,reason,wh_status,wh_priority,wh_reason=annotate(r)
        out.append(dict(r,status=status,regen_score=score,reason=reason,wh_status=wh_status,wh_priority=wh_priority,wh_reason=wh_reason))
    out.sort(key=sort_key,reverse=1)
    return out
def main():
    p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('--out',default='ranked.csv');a=p.parse_args()
    with open(a.input,newline='') as f:
        reader=csv.DictReader(f); fields=reader.fieldnames or [];rows=list(reader)
    out=ordered(rows)
    extra=['status','regen_score','reason','wh_status','wh_priority','wh_reason']
    names=list(fields)
    for col in extra:
        if col not in names:names.append(col)
    with open(a.out,'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=names,extrasaction='ignore');w.writeheader();w.writerows(out)
if __name__=='__main__':main()
