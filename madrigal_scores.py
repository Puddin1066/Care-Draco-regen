"""Score drug pairs with the published Madrigal DrugBank decoder.

The score is the highest raw decoder value across the 158 DrugBank
outcomes in checkpoint_700, seed 42. It is not a normalized rank, not a
probability, and not efficacy. A drug missing from the published embedding
stays blank. Files are the public Dataverse deposit 10.7910/DVN/ZFTW3J.
"""
import argparse,csv
from pathlib import Path

def symmetric_weight(original):
    """Match Madrigal's Symmetric parametrization of the bilinear weight."""
    import torch
    return torch.triu(original)+torch.triu(original,diagonal=1).transpose(-1,-2)

def pair_scores(z1,z2,weight):
    """Raw scores for every outcome. weight is (outcomes, dim, dim)."""
    import torch
    mid=torch.matmul(weight,z2)
    return torch.matmul(mid,z1)

def write_scores(pairs,names,embeddings,weight,outcomes,out_path):
    """pairs are (drug_a, drug_b) display names. names maps a normalized name to a row index."""
    import torch
    seen=set()
    rows=[]
    with torch.no_grad():
        for drug_a,drug_b in pairs:
            key=tuple(sorted([drug_a.casefold(),drug_b.casefold()]))
            if key in seen:continue
            seen.add(key)
            ia=names.get(' '.join(drug_a.casefold().split()))
            ib=names.get(' '.join(drug_b.casefold().split()))
            if ia is None or ib is None:continue
            scores=pair_scores(embeddings[ia],embeddings[ib],weight)
            top=int(torch.argmax(scores).item())
            value='%.4f raw max (%s)'%(float(scores[top]),outcomes[top])
            rows.append({'model':'madrigal','drug':drug_a,'drug_b':drug_b,'disease':'','score':value})
    path=Path(out_path)
    path.parent.mkdir(parents=1,exist_ok=1)
    with path.open('w',newline='',encoding='utf-8') as handle:
        writer=csv.DictWriter(handle,fieldnames=['model','drug','drug_b','disease','score'])
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)

def allow_checkpoint_import():
    """The published checkpoint names geometric classes it does not execute here."""
    import importlib.machinery,sys,types
    class Lazy(types.ModuleType):
        def __getattr__(self,name):
            if name.startswith('__'):raise AttributeError(name)
            cls=type(name,(),{'__init__':lambda self,*a,**k:None,'__setstate__':lambda self,state:setattr(self,'state',state)})
            setattr(self,name,cls)
            return cls
    class Finder:
        def find_spec(self,fullname,path,target=None):
            if fullname.startswith(('torch_geometric','torch_scatter','torch_sparse','torch_cluster','torch_spline_conv')):
                return importlib.machinery.ModuleSpec(fullname,self)
            return None
        def create_module(self,spec):
            mod=Lazy(spec.name)
            mod.__path__=[]
            return mod
        def exec_module(self,module):return None
    sys.meta_path.insert(0,Finder())

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--checkpoint',required=1)
    parser.add_argument('--embeddings',required=1)
    parser.add_argument('--metadata',required=1)
    parser.add_argument('--labels',required=1)
    parser.add_argument('--queue',required=1)
    parser.add_argument('--out',required=1)
    args=parser.parse_args()
    import pickle,torch
    allow_checkpoint_import()
    from ingest import read_predictions
    from prioritize import build_unmet
    checkpoint=torch.load(args.checkpoint,map_location='cpu',weights_only=0)
    original=checkpoint['state_dict']['decoder.parametrizations.weight.original']
    weight=symmetric_weight(original)
    embeddings=torch.load(args.embeddings,map_location='cpu',weights_only=0)
    metadata=pickle.load(open(args.metadata,'rb'))
    outcomes=list(pickle.load(open(args.labels,'rb')))
    names={}
    for idx,name in metadata['node_name'].items():
        key=' '.join(str(name).casefold().split())
        if key and key not in names:names[key]=int(idx)
    pairs=[(row['drug_a'],row['drug_b']) for row in build_unmet(read_predictions(args.queue))]
    written=write_scores(pairs,names,embeddings,weight,outcomes,args.out)
    print('%s Madrigal pair scores written. A missing drug stays unknown.'%written)

if __name__=='__main__':main()
