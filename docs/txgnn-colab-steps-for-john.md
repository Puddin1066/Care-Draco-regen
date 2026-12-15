# Run the women's-health TxGNN training in Google Colab

Do this in the browser. This workspace has no GPU.

If you would rather paste the full standing instruction into the Colab chat, or hand it to an agent that can open Colab, use this raw file:

https://raw.githubusercontent.com/Puddin1066/Care-Draco-regen/cursor/txgnn-standing-instruction-5fd6/docs/txgnn-womens-health-standing-instruction.md

1. Open the notebook from branch `cursor/txgnn-standing-instruction-5fd6`: https://colab.research.google.com/github/Puddin1066/Care-Draco-regen/blob/cursor/txgnn-standing-instruction-5fd6/notebooks/train_txgnn_colab.ipynb
2. In the configuration cell, leave `SPLIT` on `full_graph` and the seed at 42. That trains on the whole PrimeKG graph and does not hold any disease out. Do not switch it to `complex_disease`.
3. Choose Runtime, Change runtime type, T4 GPU. Use High-RAM if Colab offers it. Do not pick TPU, L4, or A100.
4. Run the cells from the top through section 5. Approve the Google Drive mount when asked. Leave the tab open. `config.pkl` and `model.pt` land in My Drive/txgnn_retrain/checkpoints/, in the folder whose name contains `full_graph` and `flr0.0005_final`.
5. After those two files exist, run section 6. It scores the women's-health disease nodes (the 725-node job) and writes a partial results file after each batch.
6. In Google Drive, open My Drive/txgnn_retrain and download `indication_top_drugs.tsv` and `indication_draco_drug_ranks.tsv`. Those are the ranked drug tables. The weights zip `txgnn_model_ckpt_full_graph_seed42.zip` is in the same folder.
