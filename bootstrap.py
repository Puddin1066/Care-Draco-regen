"""Retrieve and fingerprint upstream prediction assets; no model retraining."""
import hashlib, json, subprocess
from pathlib import Path
root=Path('upstream')
url='https://github.com/jke20/DRACO-DRug-combinAtion-for-COnditions.git'
if not root.exists(): subprocess.run(['git','clone',url,str(root)],check=True)
commit=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
names=['clinical_trials_with_proposed_second_drugs_w_names.csv','top_3_triplets_per_condition_w_names.csv','triplets_pass_threshold_w_names.csv']
files={}
for name in names:
 p=root/'final_result_tables_mapping'/name
 files[name]=hashlib.sha256(p.read_bytes()).hexdigest()
Path('manifest.json').write_text(json.dumps({'upstream':url,'commit':commit,'sha256':files},indent=2))
