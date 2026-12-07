"""Keep TxGNN, Encore, and Madrigal scores in their own columns.

A missing published score stays blank. TxGNN scores one drug against one
disease. Madrigal scores a drug pair on a clinical outcome. Project Encore
has no public score release. None of these scores is efficacy, safety, or a
women's-health hit. https://www.neallab.org/encore
"""
import csv

TXGNN='txgnn'
ENCORE='encore'
MADRIGAL='madrigal'
ENCORE_PAGE='https://www.neallab.org/encore'

def _norm(value):
    return ' '.join(str(value or '').casefold().replace('-',' ').split())

def _pair_key(left,right):
    return tuple(sorted([_norm(left),_norm(right)]))

def read_score_table(path):
    """Rows need model, drug, and score. TxGNN also needs disease. Madrigal also needs drug_b."""
    rows=[]
    with open(path,newline='',encoding='utf-8-sig') as handle:
        reader=csv.DictReader(handle)
        fields=set(reader.fieldnames or [])
        if not {'model','drug','score'}<=fields:raise ValueError('Score table needs model, drug, and score')
        for row in reader:
            rows.append({
                'model':_norm(row.get('model')),
                'drug':_norm(row.get('drug')),
                'drug_b':_norm(row.get('drug_b')),
                'disease':_norm(row.get('disease')),
                'score':str(row.get('score') or '').strip(),
            })
    return rows

def _index(table):
    txgnn={}
    madrigal={}
    encore={}
    for row in table or []:
        if not row.get('score'):continue
        if row['model']==TXGNN and row['drug'] and row['disease']:
            txgnn[(row['drug'],row['disease'])]=row['score']
        elif row['model']==MADRIGAL and row['drug'] and row['drug_b']:
            madrigal[( _pair_key(row['drug'],row['drug_b']), row['disease'] )]=row['score']
        elif row['model']==ENCORE and row['drug'] and row['drug_b']:
            encore[( _pair_key(row['drug'],row['drug_b']), row['disease'] )]=row['score']
    return txgnn,madrigal,encore

def _madrigal_score(index,drug_a,drug_b,disease):
    pair=_pair_key(drug_a,drug_b)
    name=_norm(disease)
    if (pair,name) in index:return index[(pair,name)]
    if (pair,'') in index:return index[(pair,'')]
    return ''

def attach_model_scores(rows,table=None):
    """Write the three model columns. An unmatched row stays blank."""
    txgnn,madrigal,encore=_index(table)
    for row in rows:
        disease=_norm(row.get('disease'))
        drug_a=_norm(row.get('drug_a'))
        drug_b=_norm(row.get('drug_b'))
        row['txgnn_a']=txgnn.get((drug_a,disease),'')
        row['txgnn_b']=txgnn.get((drug_b,disease),'')
        row['madrigal_score']=_madrigal_score(madrigal,drug_a,drug_b,disease)
        row['encore_score']=_madrigal_score(encore,drug_a,drug_b,disease)
    return rows

def score_line(row):
    tx_a=row.get('txgnn_a') or 'unknown'
    tx_b=row.get('txgnn_b') or 'unknown'
    encore=row.get('encore_score') or 'unknown'
    madrigal=row.get('madrigal_score') or 'unknown'
    return 'TxGNN %s / %s. Encore %s. Madrigal %s.'%(tx_a,tx_b,encore,madrigal)
