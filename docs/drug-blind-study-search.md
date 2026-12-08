# Drug-blind human study discovery

`python study_search.py "amyotrophic lateral sclerosis" --limit 20 --out /tmp/als-discovery.json`

This bounded first-pass search uses [NCBI E-utilities](https://www.ncbi.nlm.nih.gov/sites/books/NBK25499/) and the [ClinicalTrials.gov API](https://clinicaltrials.gov/data-api/api). It uses the disease and combination/trial terminology rather than a candidate drug seed. It records total provider hits separately from returned records; this is not an exhaustive search. Repeat with disease synonyms and inspect relevant linked publications before excluding a pair.

PubMed records are links to review; registry records map arm labels to named interventions and preserve the results-posted flag. Do not turn a listing, abstract title, or the presence of two intervention names into a positive evidence row. Abstract the study population, exact arm assignments, comparator, result direction and uncertainty into `evidence_triage.py`'s input after human verification. Treat suspected combinations of background care, placebos, or multicomponent regimens accordingly. Source failures are in the JSON and return a nonzero exit status rather than making an empty search look definitive.

A known positive-discovery benchmark is the [lithium/valproate ALS paper (PMID 36049647)](https://pubmed.ncbi.nlm.nih.gov/36049647/). Retrieving it means the search found a relevant study, not that the pair meets eligibility or incremental benefit.
