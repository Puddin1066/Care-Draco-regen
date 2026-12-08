# Standing instruction: TxGNN women's-health retrain and score

Paste this whole file to a future agent. Do the work it describes. Do not execute TxGNN training on this machine. This workspace has no GPU.

## What is already decided

1. Train TxGNN from scratch on the full PrimeKG graph. Use split `full_graph`. Do not use `complex_disease` or any other random disease holdout. Every disease in `scripts/txgnn/womens_health_disease_nodes.tsv` must remain in the training graph. That file has 742 disease nodes (714 `MONDO` and 28 `MONDO_grouped`). An earlier hand count of 725 is not the list to score.
2. Training runs in Google Colab on an NVIDIA T4 GPU. Do not attempt to train here.
3. PrimeKG is public on Harvard Dataverse. The paper's dataset page is https://doi.org/10.7910/DVN/IXA7BM. The three files the trainer downloads are on dataset `doi:10.7910/DVN/CNQV69`:
   - `kg.csv`: https://dataverse.harvard.edu/api/access/datafile/7144484
   - `node.csv`: https://dataverse.harvard.edu/api/access/datafile/7144482 (Dataverse serves this as tab-separated `nodes.tab`)
   - `edges.csv`: https://dataverse.harvard.edu/api/access/datafile/7144483
   The notebook downloads these automatically. They were checked on 8 December 2026 and are public: each file URL returns 303 and then 206 for a one-byte read. No login page.
4. The code package is `TxGNN` on PyPI, version 0.0.3 (`pip install TxGNN`). It is not installed in this workspace. The Colab notebook installs Python 3.8, PyTorch 1.9.1+cu102, and `dgl-cuda10.2==0.5.2` itself. DGL 0.5.2 supports T4 and V100. It does not support TPU, L4, or A100.
5. After training, score every node in `scripts/txgnn/womens_health_disease_nodes.tsv`. Call `TxEval.eval_disease_centric` with `disease_idxs` set to those `node_index` values as floats, `relation="indication"`, and `return_raw` set to the affirmative Python boolean. The argument is the PrimeKG `node_index` (TxGNN's `x_idx`), not a text name and not a padded `MONDO:0000000` string. With a relation selected, `prediction` is already the `rev_indication` map. Its keys are the disease `node_id` strings, and each value is a map of DrugBank id to score.
6. For each condition, rank drugs by that score. Cross-reference each DrugBank id with the 739 distinct DrugBank ids in the DRACO table. Flag a drug that appears in that set. That flag is the generic/off-patent cross-reference requested on this call. It is membership in the DRACO table, not a new Orange Book lookup.
7. Map the 25 DRACO women's conditions listed below onto PrimeKG MONDO nodes where the names match. Record the PrimeKG `node_index`, the bare MONDO local id from `node_id`, and `node_source` (`MONDO` or `MONDO_grouped`). Leave a condition unmatched when no node name matches, and say so.
8. Save `config.pkl` and `model.pt` to Google Drive at `/content/drive/MyDrive/txgnn_retrain`. The notebook also writes them under `checkpoints/` inside that folder and zips them for browser download. The real filenames are `config.pkl` and `model.pt`.
9. The authors' published checkpoints are not public. These Drive files redirect to Google sign-in and must not be treated as downloadable:
   - Example checkpoint: file id `1fxTFkjo2jvmz9k6vesDbCeucQjGRojLj`
   - Reproduction checkpoint: file id `1BPHKejmUpERhLTY4negB4e6ZLmoE7dwq`
   Do not fine-tune those weights. Retrain from scratch.
10. No TxGNN training has been executed. The notebook has 7 code cells and 7 markdown cells, zero outputs, and was last saved 2 December 2026 at 5:13 PM Eastern. There is no `model.pt`, no `config.pkl`, no epoch log, and no TxGNN install on this machine. Do not report that a run already happened.

## Notebook

Store copy: `/cursor/stores/user/txgnn/train_txgnn_colab.ipynb`

Workspace copy to upload: `notebooks/train_txgnn_colab.ipynb`

`SPLIT` is `full_graph`, including the argparse default inside the training script. `full_graph` trains on the whole graph, uses 95% of edges for training and 5% for early stopping, and does not hold out a disease set. The dropdown still lists `complex_disease`. Do not switch back to it.

Section 6 of the notebook runs only after `config.pkl` and `model.pt` exist. It does not train. It writes the same logic as `scripts/txgnn/score_womens_health.py` and must:

- Load the checkpoint with `TxGNN.load_pretrained` on the same `full_graph` split and seed 42.
- Build the disease list from `node.csv` with the filter below. The committed list is `scripts/txgnn/womens_health_disease_nodes.tsv` (742 rows).
- Score those node indices with `relation="indication"` and `return_raw` set to the affirmative Python boolean. Batch the indices and write a partial CSV after each batch so a Colab disconnect does not drop finished diseases.
- Rank drugs per condition.
- Mark DrugBank ids that are among the 739 DRACO ids.
- Write the 25-condition MONDO map. The committed map is `scripts/txgnn/draco_25_mondo_map.tsv`.

On `full_graph`, TxGNN sets `only_prediction` and the raw result is `{'prediction': preds, 'label': labels, 'result': metrics}` where `preds` is keyed by disease node id, then DrugBank id.

## The disease nodes

PrimeKG has 17,080 disease nodes. The list to score is `scripts/txgnn/womens_health_disease_nodes.tsv`: 742 rows, 714 `MONDO` and 28 `MONDO_grouped`. Rebuild it with `scripts/txgnn/womens_health_nodes.py` from `node.csv` columns `node_index`, `node_id`, `node_type`, `node_name`, `node_source`. Keep `node_type == disease` whose name matches a gynecological, obstetric, breast, or menopause pattern, including endometriosis, ovary, uterus, cervix, fallopian tube, vulva, vagina, preeclampsia, eclampsia, pregnancy, postpartum, fibroid, polycystic ovary, amenorrhea, adnexa, mastitis, lactation, Turner syndrome, breast, mammary, and cervical incompetence.

Drop these false matches: Wilson-Turner syndrome, cervical esophagus, cervical vertebral, spine, or rib, invagination, testicular or testis choriocarcinoma, male breast, eustachian salpingitis, and leiomyomas that are not of the uterus, cervix, vagina, vulva, fallopian tube, or ovary. Also drop the gastrointestinal "inflammatory fibroid" polyp. Lymphangioleiomyomatosis stays, because the leiomyoma exclusion is a whole word.

Examples already confirmed in the file:

| node_index | node_source | node_id | node_name |
|---|---|---|---|
| 29061 | MONDO | 10888 | endometriosis of uterus |
| 33680 | MONDO | 5133 | endometriosis (disease) |
| 31477 | MONDO | 8170 | ovarian cancer |
| 36824 | MONDO | 5140 | ovarian carcinoma |
| 31107 | MONDO | 2974 | cervical cancer |
| 33512 | MONDO | 5081 | preeclampsia |
| 95682 | MONDO | 1754 | eclampsia |
| 31596 | MONDO | 7886 | uterine corpus leiomyoma |
| 95635 | MONDO | 1664 | submucous uterine fibroid |
| 84094 | MONDO | 1119 | premature menopause |
| 37334 | MONDO | 4989 | breast carcinoma |

`node_id` is the bare MONDO local number. Scoring still uses `node_index`.

## The 739 DRACO drugs and the 25 conditions

DRACO table, local path:

`upstream/final_result_tables_mapping/top_3_triplets_per_condition_w_names.csv`

Public copy:

https://raw.githubusercontent.com/jke20/DRACO-DRug-combinAtion-for-COnditions/main/final_result_tables_mapping/top_3_triplets_per_condition_w_names.csv

The table has 2,654 rows and columns `condition_id`, `condition_name`, `drug1_id`, `drug1_name`, `drug2_id`, `drug2_name`, `scores`. The distinct `drug1_id` and `drug2_id` values are 739 DrugBank ids, all starting with `DB`.

The 25 women's conditions are the distinct `condition_name` values for which `prioritize.classify` returns `women`. Stems are in `prioritize.py` (`FEMALE_STEMS`). Pregnancy-specific names stay off that list. The 25 names are:

- malignant neoplasm of breast
- osteoporosis, postmenopausal
- endometrial neoplasms
- uterine neoplasms
- neoplasm, ovarian
- triple negative breast neoplasms
- carcinoma, endometrioid
- endometrial hyperplasia
- vulvar neoplasms
- polycystic ovary syndrome
- uterine cervical neoplasm
- endometriosis
- fallopian tube neoplasms
- endometritis
- adnexitis
- ovarian diseases
- uterine diseases
- breast diseases
- hemorrhage, uterine
- vulvar diseases
- uterine cervical incompetence
- dysplasia, cervical
- carcinoma, ovarian epithelial
- cervix diseases
- adnexal diseases

These are DRACO condition strings. `scripts/txgnn/draco_25_mondo_map.tsv` maps them by name onto the 742 nodes. One DRACO string may match more than one MONDO node. Three names have no PrimeKG name match and stay unmatched: adnexitis, hemorrhage, uterine, and adnexal diseases. Do not invent an id for them. `node_index` 97125 (`node_id` 5698, cervical incompetence) is the match for uterine cervical incompetence.

## What the caller must do in Colab

After the notebook is modified and saved in the workspace:

1. Upload the modified notebook to Google Colab.
2. Runtime, Change runtime type, T4 GPU. High-RAM if Colab Pro is available. Do not select TPU, L4, or A100.
3. Run the cells from top to bottom. The Drive mount cell asks for Google authorization. Approve it. The notebook stops if Drive is not mounted.
4. Leave `SPLIT` at `full_graph` and seed 42.
5. When the run finishes, `config.pkl` and `model.pt` are in Google Drive at `My Drive/txgnn_retrain/checkpoints/`, in the directory whose name contains `full_graph` and `flr0.0005_final`. A zip `txgnn_model_ckpt_full_graph_seed42.zip` is also written under `My Drive/txgnn_retrain/` and offered as a browser download.
6. The scoring cells write the per-disease DrugBank scores, the ranked top drugs, the DRACO-membership flag, and the 25-condition MONDO map into that same Drive folder.

The notebook's own unverified T4 estimate is about 1.5 to 2.5 hours per pretrain epoch plus about 10 to 30 minutes for the 500-epoch fine-tune. The default pretrain length in the notebook is 1 epoch, matching `reproduce/train.py`. The paper used 2 pretrain epochs and hidden size 512 on one V100. Keep hidden size 100 on a 16 GB T4. The paper did not publish a wall-clock time.

## Do not

- Do not start training inside this workspace.
- Do not tell the caller that TxGNN was already retrained or that weights were saved.
- Do not download the two author Drive checkpoints. They require Google login.
- Do not score a plain text name such as `endometriosis`. Resolve it to `node_index` first.
- Do not use a random disease holdout.
