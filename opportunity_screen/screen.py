"""Evidence-first screening of normalized, reviewed CSV exports; no model training."""
import argparse,csv,itertools
from collections import defaultdict
from pathlib import Path

def read(path, columns):
    with path.open(newline='',encoding='utf-8-sig') as f:
        r=csv.DictReader(f)
        if not set(columns.split()).issubset(r.fieldnames or []):
            raise ValueError(f'{path}: required columns {columns}')
        return list(r)

def screen(root):
    def load(name,cols): return read(root/(name+'.csv'),cols)
    # Stable, curated ingredient and disease IDs only; do not guess aliases.
    generic={r['drug_id'].strip() for r in load('generics','drug_id anda_evidence') if r['anda_evidence'].strip() and r['drug_id'].strip()}
    diseases={r['disease_id'].strip():r for r in load('unmet','disease_id unmet_score source') if r['source'].strip() and 0<float(r['unmet_score'])<=100}
    mono=defaultdict(lambda:defaultdict(set))
    pair=defaultdict(set)
    for r in load('clinical','disease_id drug_a drug_b trial_id outcome experimental_regimen foreign_only'):
        d,a,b=(r[k].strip() for k in ('disease_id','drug_a','drug_b'))
        if d not in diseases or a not in generic or not r['trial_id'].strip() or r['experimental_regimen']!='yes': continue
        if b and (b not in generic or b==a): continue
        if r['outcome'] not in ('positive','negative','unknown'): raise ValueError('Invalid outcome')
        t=(r['trial_id'].strip(),r['outcome'],r['foreign_only'])
        if b: pair[(d,*sorted((a,b)))].add(t)
        else: mono[d][a].add(t)
    def negative(ts): return {t[0] for t in ts if t[1]=='negative'}
    def positive(ts): return {t[0] for t in ts if t[1]=='positive'}-negative(ts)
    predictions=defaultdict(set)
    if (root/'predictions.csv').exists():
        for r in load('predictions','disease_id drug_a drug_b model score source'):
            d,a,b=(r[k].strip() for k in ('disease_id','drug_a','drug_b'))
            if d not in diseases or a not in generic or b not in generic or a==b or not r['source'].strip() or not r['model'].strip(): continue
            if positive(mono[d][a]) or positive(mono[d][b]):
                predictions[(d,*sorted((a,b)))].add((r['model'],r['score'],r['source']))
    reviews={}
    if (root/'us_review.csv').exists():
        for r in load('us_review','disease_id drug_a drug_b approval_status source'):
            k=(r['disease_id'].strip(),*sorted((r['drug_a'].strip(),r['drug_b'].strip())))
            if k in reviews: raise ValueError(f'Duplicate review {k}')
            if r['source'].strip(): reviews[k]=r
    candidates=set(pair)|set(predictions)
    for d,drugs in mono.items():
        for a,b in itertools.combinations(sorted(a for a in drugs if positive(drugs[a])),2):
            candidates.add((d,a,b))
    rows=[]
    for d,a,b in candidates:
        p=pair[(d,a,b)]; ma=mono[d][a]; mb=mono[d][b]
        pp=positive(p); ap=positive(ma); bp=positive(mb)
        foreign={t[0] for t in p if t[2]=='yes' and t[0] in pp}
        pred=predictions[(d,a,b)]
        if foreign: tier=1
        elif pp: tier=2
        elif ap and bp and len(ap|bp)>1: tier=3
        elif pred and (ap or bp): tier=4
        else: continue
        review=reviews.get((d,a,b),{})
        status=review.get('approval_status','unreviewed')
        if status=='approved': continue
        if status not in ('not_approved_reviewed','unreviewed'): status='unreviewed'
        rows.append(dict(disease_id=d,drug_a=a,drug_b=b,tier=tier,unmet_score=float(diseases[d]['unmet_score']),pair_positive_ids=';'.join(sorted(pp)),foreign_pair_positive_ids=';'.join(sorted(foreign)),a_positive_ids=';'.join(sorted(ap)),b_positive_ids=';'.join(sorted(bp)),negative_ids=';'.join(sorted(negative(p|ma|mb))),prediction_evidence=';'.join('|'.join(x) for x in sorted(pred)),us_status=status,us_source=review.get('source',''),commercial_status='requires_prior_art_exclusivity_and_feasibility_review'))
    return sorted(rows,key=lambda r:(r['us_status']!='not_approved_reviewed',bool(r['negative_ids']),r['tier'],-r['unmet_score'],r['disease_id'],r['drug_a'],r['drug_b']))

FIELDS='disease_id drug_a drug_b tier unmet_score pair_positive_ids foreign_pair_positive_ids a_positive_ids b_positive_ids negative_ids prediction_evidence us_status us_source commercial_status'.split()
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    rows=screen(a.input)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    print(f'{len(rows)} candidate hypotheses; not validated commercial assets')
