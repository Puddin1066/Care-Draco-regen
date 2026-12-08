# DRACO checkpoint intake

Acquired the authors' public [DRACO commit fc3373bc576e3e8c8da24405340783fbb89414d0](https://github.com/jke20/DRACO-Drug-combinAtion-for-COnditions/tree/fc3373bc576e3e8c8da24405340783fbb89414d0). The files were downloaded and inspected, not just found by link. No model score was generated at intake.

| Upstream asset | SHA-256 |
|---|---|
| `final_model/results/*_weights_after_finetuning.pth` | `98161995eab092009fb15d04ee24119fe4dcdc6cd90f1f8d212a244defcc53a6` |
| `final_model/results/*_architecture_after_finetuning.pth` | `8e19fb307d700c180ca6cbd2b04154edbd2d7695ef8d1989f712aacb9adbfb6c` |
| `embedding_training_and_finetuning/finetuned_emb_1.npy` | `44fb7c2039e01fb58a253cc8644969028264885347a6fda6379541f857679053` |
| `embedding_training_and_finetuning/trained_emb.npy` | `be0b41106117a67b8deb66726bd811342f6e4958a60835704aef52146fab94b9` |

The upstream clone also includes the clinical preprocessing tables and the filtered DRKG tables used to reconstruct the notebook's exact node-index order. It includes previously published score tables; these are coverage checks, not fresh inference or independent validation.

Next: install CPU PyTorch in an isolated environment, instantiate `DCP_MLP_avg_effect` from inspected upstream source and load the pinned state dictionary with weights-only loading rather than unpickling the architecture object. Reconstruct the notebook's ordering exactly, then verify several published scores and swapped-drug invariance before scoring fixed CARE inputs. Flag missing mappings and known/training records. The model score is not a probability of clinical benefit or a synergy measurement.
