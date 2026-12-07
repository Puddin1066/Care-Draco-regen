"""Convert published DRACO predictions into an evidence-review queue.
No inference of generic status, efficacy or safety from a model score.
"""
import argparse,csv
from pathlib import Path
from rank import GATES,WEIGHTS
from womens_health import WH_INPUT_COLUMNS,blank_annotation
REQUIRED={'condition_id','condition_name','drug1_id','drug1_name','drug2_id','drug2_name','scores'}
QUEUE_FIELDS=['condition_id','disease','drug_a_id','drug_a','drug_b_id','drug_b','source','draco_score','evidence_urls',*GATES,*WEIGHTS,*WH_INPUT_COLUMNS]
def read_predictions(path):
    """Highest published score for each condition and unordered pair. Gates stay unknown."""
    rows={}
    with open(path,newline='',encoding='utf-8-sig') as f:
        rd=csv.DictReader(f)
        if not REQUIRED.issubset(rd.fieldnames or []):raise ValueError('Unexpected upstream schema')
        for x in rd:
            if x['drug1_id']==x['drug2_id']:continue
            key=(x['condition_id'],*sorted([x['drug1_id'],x['drug2_id']]))
            row=dict(condition_id=x['condition_id'],disease=x['condition_name'],drug_a_id=x['drug1_id'],drug_a=x['drug1_name'],drug_b_id=x['drug2_id'],drug_b=x['drug2_name'],source=Path(path).name,draco_score=x['scores'],evidence_urls='',**dict.fromkeys(GATES,'unknown'),**dict.fromkeys(WEIGHTS,''),**blank_annotation())
            if key not in rows or float(row['draco_score'])>float(rows[key]['draco_score']):rows[key]=row
    return list(rows.values())
def main():
 p=argparse.ArgumentParser()
 p.add_argument('--input',default='upstream/final_result_tables_mapping/top_3_triplets_per_condition_w_names.csv')
 p.add_argument('--out',default='evidence.csv')
 a=p.parse_args()
 rows=read_predictions(a.input)
 with open(a.out,'w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=QUEUE_FIELDS,extrasaction='ignore');w.writeheader();w.writerows(rows)
 print(f'{len(rows)} unique predictions queued; eligibility unverified')
if __name__=='__main__':main()
