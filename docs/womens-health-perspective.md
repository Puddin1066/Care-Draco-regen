# Women's health perspective for ReGen combination prioritization

Status: internal CARE review lens, dated 2026-12-07. Research prioritization only. This is not a treatment recommendation, not an official NCATS or NIH score, and not an estimate of therapeutic success or challenge success.

## Objective

Identify repurposing combinations with a cited therapeutic signal in adult women that earlier trials did not target and that the labeled indications did not target.

A row is a `hit` only when all three are cited in `wh_evidence_urls`:

1. A favorable human signal in women on a relevant endpoint (`wh_efficacy_in_women=yes`). A DRACO score or a RepurposeDrugs score is not that signal.
2. Earlier trials missed that effect. `wh_miss_type` includes at least one of `sex_not_reported`, `women_excluded`, `male_predominant`, `endpoint_mismatch`, or `subgroup_not_pursued`.
3. The labeled indications targeted a different use (`different_indication` is also in `wh_miss_type`).

Separate the tokens with `|`. `wh_unappreciated=yes` is the reviewer's conclusion that both the trials and the labels missed this female use. `wh_unappreciated=no` means the female use was already the point of the earlier trials or the label. That row is a `miss`: it can stay rankable on the ordinary ReGen score, and it does not enter the objective shortlist.

`rank.py` keeps `regen_score` unchanged. It sorts rankable hits ahead of other rankable pairs.

## What the perspective is

ReGen evidence packages are judged holistically for a stated new population: mechanism and risk-benefit, nonclinical evidence at the proposed dose and duration, safety, clinical or real-world efficacy, stratification and drug interactions, and whether that population can use the existing formulation. Those questions are incomplete for a combination if the package pools sexes, ignores reproductive status, or treats a named priority disease as if its burden in women were already shown.

NIH expects sex to be part of study design, analysis, and reporting in vertebrate and human research, and expects a strong justification when evidence comes from one sex (NOT-OD-15-102). Inclusion of women in clinical research is a separate, longer-standing NIH policy. This lens uses those rules on repurposing combinations:

- Biological sex is the variable for efficacy, exposure, and safety. Gender-related diagnosis, access, and adherence belong in the regimen item. One does not stand in for the other.
- The population is adult women, age 18 and older. The lens holds any row whose proposed use includes minors. It does not produce pediatric doses.
- Pregnancy, lactation, and hormonal therapy are classification items. A drug that is contraindicated in pregnancy can still be reviewed for a population that excludes pregnancy, once that restriction is written down. The lens does not produce pregnancy or lactation regimens.
- Female-specific conditions and female-predominant conditions are in scope when they meet the challenge's own priority list or the cited annual healthcare-cost bar. The priority label is not itself evidence of burden in women.
- A sex stratum is package content. It is a second submission only when the regimen, evidence, and risk-benefit are scientifically distinct. The challenge caps each person at six scientifically distinct submissions and aims to spread awards across diseases.

## Map onto the official criteria

Official source: ReGen judging criteria, challenge priorities, FAQ, and submission details, as publicly posted when this file was written. Gaps in an evidence package are acceptable when the data do not exist. A gap is an unknown. It is not a negative result, and it is not a zero.

| Item | Official hook | Rule for `yes` or a passing class |
|---|---|---|
| `proposed_sex` | New population versus the USPI population | `women`, `both`, or `men`. Any other value, including blank, stays in women's health review. `men` records `not_applicable` and does not change the regen score. |
| `wh_adults_only` | Dose, duration, and population | `yes` means the proposed use is age 18 and older. `no` holds the row in review. |
| `wh_burden` | Priority disease, or a cited cost for any other condition | A cited source reports nontrivial prevalence, incidence, severity, mortality, or healthcare cost in women. `no` means cited evidence that women are not a meaningful population for this indication. The named priority list does not satisfy this item. |
| `wh_efficacy_in_women` | Clinical or real-world signal in the new population | A cited favorable therapeutic signal in women, from a women-only cohort or a sex-disaggregated analysis. A pooled result that does not report women stays `unknown`. A null or unfavorable result in women is `no`. A model score does not satisfy this item. |
| `wh_unappreciated` | New indication versus the labeled population and the earlier trials | `yes` only when the female use was not the aim of the earlier trials and not the targeted labeled indication. `no` when either one already aimed at this use in women. |
| `wh_miss_type` | Same contrast, recorded as tokens | With `wh_unappreciated=yes`, include `different_indication` and at least one trial token: `sex_not_reported`, `women_excluded`, `male_predominant`, `endpoint_mismatch`, `subgroup_not_pursued`. |
| `wh_safety_in_women` | Safety at the proposed dose and duration | The label plus clinical or real-world evidence addresses female safety for the combination at the proposed regimen. Absence of a warning stays `unknown`. |
| `wh_reproductive_class` | Contraindications, warnings, and the new population | `acceptable`, `pregnancy_excluded`, `contraindicated`, or `unknown`. Passing classes require `wh_reproductive_note`. |
| `wh_contraception_ddi` | Interactions with drugs the new population may use | Hormonal contraception and menopausal hormone therapy. `na` is valid only with `pregnancy_excluded`. |
| `wh_population_ddi` | The same interaction question, plus the pair itself | Cited review of the two-drug interaction and of other medicines expected in the proposed adult female population. Menopausal hormone therapy stays here when contraception is `na`. |
| `wh_regimen_fit` | Existing formulation, tolerability, adherence | `yes` means the current dosage forms were assessed for this population. `no` holds the row in review. It does not repeat the official exclusion of a new formulation. |
| Ratings `0..5` | Strength of the same evidence | Reviewer judgments after the gates pass. Provisional internal weights below. |

`wh_evidence_urls` must cite the sources for every passing item. A passing token without a URL stays in review. The ranker checks that the URL cell is filled in. It does not verify the cited source. Synthetic fixture URLs in tests are not evidence.

## Combination questions the safety and interaction items cover

These are review questions, not a drug list. Mark the safety or interaction item `yes` only after the relevant question has a citation. State in the note when a question is irrelevant to the pair.

- Exposure in women at the proposed dose and duration of both drugs, including known sex differences in clearance. A labeled monotherapy dose does not automatically transfer to women or to the combination. FDA's 10 January 2013 zolpidem safety communication is the labeling precedent for a lower recommended dose in women because of next-morning exposure. Naming that precedent does not nominate zolpidem, or any other drug, as a ReGen candidate.
- Additive QT liability. ICH E14, the FDA guidance on clinical evaluation of QT/QTc prolongation, is the prompt to check proarrhythmia for the pair and to cite sex-specific QT evidence where it exists.
- Interactions that change exposure to either drug, to hormonal contraception, or to menopausal hormone therapy, including contraceptive failure and excess hormone exposure.
- Overlapping organ toxicity at the proposed doses, including hepatic, muscle, marrow, bleeding, and blood-pressure effects when they are relevant.
- Thrombotic risk when either drug or the population baseline makes it relevant.
- Bone, metabolic, or weight effects when the indication and duration make them relevant.
- Pregnancy, lactation, and females of reproductive potential as already presented in prescription labeling (21 CFR 201.57(c)(9); FDA Pregnancy and Lactation Labeling Rule resources). Classify the proposed population against those labeled subsections.

`wh_reproductive_class` uses these tokens:

- `acceptable` — cited basis that pregnancy, lactation, and hormonal therapy are compatible with the proposed adult use.
- `pregnancy_excluded` — the proposed population excludes pregnant patients. The note also classifies lactation and states whether menopausal hormone therapy is in scope.
- `contraindicated` — the combination is unsuitable for the proposed female population.
- `unknown` — not yet classified.

`wh_contraception_ddi` uses `yes`, `na`, `unmitigated`, and `unknown`. `unmitigated` means a cited hormonal interaction with no stated mitigation. `na` is allowed only when the class is `pregnancy_excluded` and the note says why contraception and, where relevant, menopausal hormone therapy are outside the proposed use.

## Ratings and sort order

When the gates support a hit, reviewers score five judgments from 0 through 5. The internal weights sum to 100 and are provisional. They order the hit shortlist. They are not added to `regen_score`:

| Rating | Weight | What a higher score means |
|---|---|---|
| `wh_efficacy` | 40 | The unappreciated therapeutic signal in women is stronger and closer to the proposed regimen |
| `wh_safety` | 25 | Female safety, including the reproductive class, is better characterized and more acceptable |
| `wh_burden_rating` | 15 | Cited burden in women is larger or more clearly unmet |
| `wh_ddi` | 10 | Pair and population interactions are more completely classified |
| `wh_stratification` | 10 | Sex, menopause, or reproductive stratum is defined where it would change benefit-risk, or cited data support pooling |

A rating of 0 is allowed. The row can still be a hit. Among hits, a priority of 0 sorts after hits with a positive priority.

Sort order:

1. Rankable rows precede review and excluded rows.
2. Rankable hits precede other rankable rows. A hit with a lower regen score still sorts ahead of a non-hit with a higher regen score.
3. Among hits, higher `wh_priority` comes first, then higher `regen_score`.
4. Among other rankable rows, higher `regen_score` comes first. Men-only rows, misses, and unfinished women's health rows compete here.
5. DRACO score is the last tie-break among rankable rows. It does not measure synergy, efficacy, or the chance of an award.

## How an affirmative finding changes the queue

| Proposed sex | Women's health result | Main queue |
|---|---|---|
| `men` | `not_applicable`; women's health cells are ignored | Unchanged |
| Blank or unrecognized | `review` (`proposed_sex`) | Unchanged |
| `women` or `both` | Unknown, invalid, missing URL or note, bad ratings, regimen `no`, or minors included | `review` on the women's health column; main status unchanged |
| `women` | Affirmative failure | Main status becomes `excluded` |
| `both` | Affirmative failure | A rankable row returns to `review` so the population can be narrowed or the finding reconciled. It is not left as a pooled success. An already excluded row stays excluded. |
| `women` or `both` | `hit` | Main status unchanged. The row leads the rankable queue, ordered by `wh_priority`. |
| `women` or `both` | `miss` (`wh_unappreciated=no`) | Main status unchanged. The female use was already appreciated. The row stays with the other non-hits. |

Affirmative failures are: `wh_burden=no`, `wh_efficacy_in_women=no`, `wh_safety_in_women=no`, `wh_population_ddi=no`, `wh_reproductive_class=contraindicated`, and `wh_contraception_ddi=unmitigated`.

Official eligibility gates in `rank.GATES` still exclude a row on their own. A completed women's health file does not repair a patent, generic, formulation, or other eligibility failure. The women's health priority remains visible on that excluded row so the scientific review can be reused if eligibility changes.

Component ratings stay on the row when a both-sex failure clears `regen_score` from the ranking output. The cleared score is withheld so a non-rankable row is not mistaken for a ranked one.

## Disease triage, before a pair is scored

`python prioritize.py` builds that queue from the published DRACO top-three table. A condition is included when its name denotes a female population, or when the name maps to a named ReGen priority other than the broad cancer bucket. Female-organ cancers stay in the queue through the female-population name. Other cancers remain on the ordinary ingest queue. The published score orders which pair is read next. Pregnancy-specific conditions are left off, because this screen does not generate pregnancy regimens. `python prioritize.py --check N` retrieves public records for the first N rows. An empty lookup stays unknown, and the score still does not fill a gate.

When a condition is added to the ReGen target list, record `proposed_sex` and leave `wh_burden` as `unknown` until a female-burden source is attached. Do not copy a total-population cost figure into the female-burden cell. For a named priority such as dementia, cardiovascular disease, depression, or osteoarthritis, cite a current female-specific source. Acceptable source types are the ones the challenge already names for the cost bar: peer-reviewed economic or epidemiologic studies, and reports from NIH, CDC, AHRQ, or comparable organizations.

A male-specific indication uses `proposed_sex=men`. The women's health lens then stands down instead of assigning a penalty.

## Boundaries

This file and `womens_health.py` identify follow-up candidates: a cited therapeutic signal in adult women, a cited reason the earlier trials missed it, and a labeled indication aimed at a different use. Missing sex-specific data stays visible as review. An unfinished row is not treated as a hidden benefit.

They do not invent prevalence, cost, interaction, or outcome facts. They do not turn a model score into a female effect. They do not certify generic status, patents, exclusivity, or the $1 billion burden threshold. They do not average DRACO, RepurposeDrugs, and this priority. They do not treat reproductive medicine as the whole of women's health. They do not generate doses for pregnancy, lactation, or patients under 18.

## Sources

Checked as public pages on 2026-12-07 unless noted as a standing regulation or guidance:

- ReGen judging criteria: https://regendrugschallenge.org/judging-criteria/
- ReGen challenge priorities: https://regendrugschallenge.org/challenge-priorities/
- ReGen FAQ, including combination packages, evidence gaps, and the six-submission limit: https://regendrugschallenge.org/faqs/
- ReGen submission details: https://regendrugschallenge.org/submission-details/
- NIH NOT-OD-15-102, Consideration of Sex as a Biological Variable: https://grants.nih.gov/grants/guide/notice-files/NOT-OD-15-102.html
- NIH Office of Research on Women's Health, Sex as a Biological Variable: https://orwh.od.nih.gov/sex-as-biological-variable
- NIH inclusion of women in clinical research: https://grants.nih.gov/policy-and-compliance/policy-topics/inclusion/women-and-minorities
- FDA, Study and Evaluation of Gender Differences in the Clinical Evaluation of Drugs (July 1993): https://www.fda.gov/regulatory-information/search-fda-guidance-documents/study-and-evaluation-gender-differences-clinical-evaluation-drugs
- FDA Drug Safety Communication on zolpidem next-morning impairment (10 January 2013), exposure precedent only: https://www.fda.gov/drugs/drug-safety-and-availability/fda-drug-safety-communication-risk-next-morning-impairment-after-use-insomnia-drugs-fda-requires-lower
- FDA / ICH E14, clinical evaluation of QT/QTc interval prolongation: https://www.fda.gov/regulatory-information/search-fda-guidance-documents/e14-clinical-evaluation-qtqtc-interval-prolongation-and-proarrhythmic-potential-non-antiarrhythmic
- FDA Pregnancy and Lactation Labeling resources, implementing 21 CFR 201.57(c)(9): https://www.fda.gov/drugs/labeling-information-drug-products/pregnancy-and-lactation-labeling-resources
