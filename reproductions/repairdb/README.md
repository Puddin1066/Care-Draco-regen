# RePairDB reproduction boundary

Upstream: Prokas, Al Mahin and Talukder, RePairDB, version 1, 2026-09-24, DOI 10.17632/8wjx8yb55n.1, https://data.mendeley.com/datasets/8wjx8yb55n/1 (deposit CC BY 4.0). Check individual upstream source terms before redistribution.

Status: deposit description verified; original Python files and user guide not retrieved; no faithful reproduction yet. The public file listing API was inaccessible in the chat environment. No changes to CARE ranking or registry code.

## Boundary
- upstream/ : original unmodified deposit files, local only
- outputs/ : local audit results
- audit.py : independent benchmark checker, not upstream reconstruction
- SPEC.md : reproduction acceptance criteria and known/unknown methodology

Run from this folder: python audit.py --csv upstream/<actual filename> --drug-column <actual header> --disease-column <actual header> --trial-column <actual header> --trial-delimiter <actual delimiter>

Obtain exact column names and trial serialization from the authors' guide first. No guessed column mappings. Do not run unknown upstream code before inspection. No Orange Book or international extensions inside the fidelity benchmark.
