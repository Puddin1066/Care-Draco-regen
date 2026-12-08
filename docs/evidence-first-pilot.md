# Evidence-first ReGen pilot

Start where the judges can evaluate the package: systematic human efficacy evidence in a priority condition. Accept both single generic drugs and two-drug triplets. Use the [official priorities](https://regendrugschallenge.org/challenge-priorities/), [FAQ](https://regendrugschallenge.org/faqs/) and [judging rubric](https://regendrugschallenge.org/judging-criteria/) for source review. A candidate passing this conservative internal shortlist is not an official eligibility determination. The inherited category weights are internal, not NIH weights. The comparative-evidence rule is intentionally stricter than the minimum for an evidence package.

`python evidence_triage.py examples/evidence_reconnaissance.json --out /tmp/regen-review.json`

Inputs are curated records. A pair needs documented positive comparative evidence for the exact regimen and indication and an informative incremental comparator. Signals are supplied by a reviewer, not inferred from publication titles. Review every eligibility gate, including separate U.S. generic, patent/exclusivity and indication-class checks for each ingredient. Preserve negative and inconclusive evidence. Missing is not zero, and a foreign label or a prediction does not create a positive clinical result.

The included public literature reconnaissance is a small demonstration, not a systematic review or a ranked nomination. It covers osteoarthritis, Alzheimer disease, and diabetic nephropathy. It deliberately does not assert individual ingredient eligibility or full rubric ratings. A positive pain signal for metformin goes to eligibility review; the other two records illustrate an unsuccessful monotherapy and an unfavorable combination. No treatment advice.

## Matched lane comparison

For the same three indication scopes and search cutoff, independently run systematic human-evidence search, foreign registry labels, and a relevant pair model. Preserve each lane's review time and the first appearance of each mapped pair. Merge duplicates using canonical indication and ingredient identifiers. Review outputs against the same comparison and eligibility rules and log sources, including direction and uncertainty. Record `review_minutes` per lane for qualifying candidates per hour. Novel yield is additional eligible findings over the human baseline, not the number of high scoring predictions. For valid comparison, mark only actually completed lanes in `completed_lanes`. Unrun lanes are marked `not_run`. The included first run does not test foreign registry or model lift.
