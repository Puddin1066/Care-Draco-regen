# Reproducible comparison export

Run the relevant source screens, then join their private outputs. Files are JSON Lines (plain or gzip); every row needs a two-part `candidate_key`. If layers describe exact treatment propositions, assign the same explicit `scope_id` only after validating that the formulation, proposed use and evidence scope match. An indexed association and an exact treatment proposition are different rows. Missing inputs produce null, not a zero score or a clinical failure. The command does not infer eligibility or authorize clinical development.

```sh
python -m regulatory.holistic_report \
    --base /private/index-and-scopes.jsonl \
    --layer regen /private/regen.jsonl.gz \
    --layer clinical /private/clinical.jsonl \
    --layer commercial /private/commercial.jsonl \
    --layer model /private/validated-model-results.jsonl \
    --out /private/comparison-new-run
```

Omit layers for which there is no admissible evidence, or use an empty file to show explicit nulls. Run output contains the comparison as JSONL and CSV plus a manifest of content hashes and row coverage. The export preserves quantitative values and qualitative notes from each assessment; it does not flatten them into a composite score. Always keep private inputs, ranking exports, evidence packages and credentials out of version control.
