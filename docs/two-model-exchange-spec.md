# Two-model exchange for CARE lead identification

Status: dated 2026-12-07. `exchange.py` resolves a case from cited records. `discussion.py` reads a text turn from each seat and prints the conversation. A sentence with no supporting record is set aside. `python discuss.py` prints the synthetic fixture conversation. A live model endpoint is not connected. Research prioritization only. This is not a treatment recommendation, not an official NIH score, and not an estimate of therapeutic success or challenge success.

## Purpose

CARE needs a way to discuss one drug-drug-condition case until the evidence row is filled well enough for `rank.py` to identify a lead. Two fast models hold that discussion. Both speak from retrieved records. One reads the case as clinical science. The other reads the same records as a ReGen submission and as a CARE lead.

The exchange writes the annotation columns that `rank.py` and `womens_health.py` already understand. It does not invent a second ranking score. The most compelling combinations are the discussion-complete leads that the existing ranker sorts first.

A DRACO score or a RepurposeDrugs score chooses which case is discussed next. It is not a fact about efficacy, safety, or award likelihood.

## The two seats

Both seats are fast text models: short turns, quick synthesis, low enough cost to finish a case in one bounded session. Retrieval is ordinary code. The models do not browse for facts and do not rely on a slow reasoning model in the default path.

They receive the same case card and the same retrieved records. Each seat has a different job and a veto where that job is decisive.

| Seat | Perspective | Decides | Veto |
|---|---|---|---|
| Clinical and sciences | What the trials, labels, and posted results show about people, especially adult women | Female signal, trial gap, safety, dose, reproductive class | A ReGen seat cannot mark a female signal, a trial gap, or safety as favorable after this seat rejects that reading |
| ReGen candidate identification | Whether that scientific reading is an eligible, distinct, competitive CARE lead under the official criteria | Orange Book eligibility, labeled-indication class, criteria coverage, package distinctness | A clinical seat cannot mark a pair patent-free, formulation-ready, or cross-class after this seat rejects that reading |

A material sentence from either seat cites a record id. A sentence with no record id is discarded and does not fill a gate.

## Facts the discussion may use

Three source families are in scope. Each case stores the snapshot date and a content hash. If a later snapshot disagrees, the case is reopened rather than silently rewritten.

### FDA Orange Book

Public Orange Book data files (products, patent, exclusivity), from the FDA Orange Book data-files page: https://www.fda.gov/drugs/drug-approvals-and-databases/orange-book-data-files

Use them for active ingredient, dosage form, application listing, patent numbers, patent expiration, exclusivity codes, and exclusivity expiration. Match ingredients with salt and synonym normalization. A missing row is `unknown`. It is not evidence that the drug is patent-free, generic, or free of exclusivity. A row whose patent array is absent is also `unknown` on that gate. The openFDA Orange Book API is an allowed live call for product, patent, and exclusivity rows. The Orange Book does not establish clinical efficacy.

### Clinical trial registry

ClinicalTrials.gov API v2 is the source of record: https://clinicaltrials.gov/api/v2/studies

The public AACT database (https://aact.ctti-clinicaltrials.org/) may be used as a bulk mirror of the same registry. When the mirror and the registry disagree, the registry record wins.

For each ingredient and for the pair, retrieve NCT id, overall status, phase, enrollment, sex eligibility, eligibility text, interventions, primary and secondary outcomes, whether results are posted, baseline counts by sex, and outcome analyses by sex when those fields exist. A registry entry proves that a study was registered. It does not prove efficacy. Sex-specific benefit counts when a posted result, a Drug Trials Snapshot subgroup statement, or an open-access paper reports women. LactMed does not supply that benefit.

### ReGen judging criteria

A local criteria card, versioned in the repo, quotes the public challenge pages and records the date it was copied:

- Judging criteria: https://regendrugschallenge.org/judging-criteria/
- Challenge priorities: https://regendrugschallenge.org/challenge-priorities/
- FAQ: https://regendrugschallenge.org/faqs/
- Submission details: https://regendrugschallenge.org/submission-details/

The card is the only criteria text the models may cite. Each item on the card has a stable id. Models cite that id. They do not invent judge preferences, weights, or award odds. A human replaces the card when the public pages change.

Either seat may request more records during the discussion. A broker runs the call against the allowlist below, stores the response as an immutable `record`, and shows that same response to both seats. The models do not hold credentials, do not call hosts outside the allowlist, and do not treat a failed or empty call as a negative finding. Each request names the discussion line it serves. Cap the session at 12 calls per seat, reuse a cached response for the same query, and honor the source's rate limit.

### Women's health sources

No open database lists sex-specific efficacy for generic drug combinations. These public sources cover narrower women's health facts. A missing record stays `unknown`.

| Source | What it can support | Access | What it does not do |
|---|---|---|---|
| LactMed, Drugs and Lactation Database | Lactation section of `wh_reproductive_class`: milk levels, infant effects, and cited alternatives | Free search on NCBI Bookshelf, plus the NLM LitArch open-access bulk download. The old TOXNET API is retired | Efficacy in adult women, pregnancy risk, patents |
| FDA Drug Trials Snapshots | Sex composition of pivotal trials, and any stated subgroup difference in benefit or side effects, for novel drugs and original biologics approved from 2015 onward | Public FDA pages and annual summary reports. No query API | Generics approved before the program, and a missing snapshot is not evidence of no sex difference |
| openFDA drug-label API | Pregnancy, lactation, and reproductive-potential text, plus labeled indication, dose, and warnings | https://open.fda.gov/apis/drug/label/ and https://api.fda.gov/drug/label.json | A women's health registry. The text is the product label |
| Europe PMC REST API | Open-access papers and abstracts that report outcomes in women | https://www.ebi.ac.uk/europepmc/webservices/rest/search | Paywalled full text. An abstract that does not report women does not fill `wh_efficacy_in_women` |
| PubMed DART filter | A literature query for developmental and reproductive toxicology | The filter strategy is public, and the standalone DART database is closed. NLM marks the strategy as not updated | A curated drug record |

LactMed and a label can close the lactation and pregnancy classification. They cannot by themselves mark `wh_efficacy_in_women=yes`. That gate still needs a posted trial result, a Drug Trials Snapshot subgroup statement, or an open-access paper that reports the outcome in women.

### Burden sources

Female burden and US healthcare cost come from two public sources. Neither one is a substitute for the other. A download is stored as a `record` with the year, condition label, sex, measure, and figure that the table actually shows.

| Source | What it can support | Access |
|---|---|---|
| IHME Global Burden of Disease, GBD 2023 results | `wh_burden`: prevalence, incidence, deaths, or years lived with disability for females in the United States | GBD Results tool, https://vizhub.healthdata.org/gbd-results/, after free registration, or a GHDx public file when one is posted for that cause. Use is under the IHME non-commercial user agreement. The organization Portal API is not anonymously open |
| AHRQ MEPS Household Component | `burden_verified` when the downloaded table states US healthcare expenditures for the condition, and the female share of that spending when the table is split by sex | Medical Conditions dashboard, https://datatools.ahrq.gov/meps-hc/?tab=medical-conditions&dash=17, Excel download, plus the public-use Medical Conditions file for the same year |

`wh_burden=yes` requires a female-specific figure from GBD or from a sex-split MEPS table. A total-population cost does not fill it. `burden_verified=yes` when the condition is on the named ReGen priority list in the criteria card, or when a total-population MEPS expenditure is at least the published annual bar. The seats store that expenditure as printed. They do not round it up to the bar. A total-population figure below the bar sets `burden_verified` to `no`. A figure that does not parse stays `unknown`. A female-only expenditure is stored and does not answer the cost gate. If the download is missing, the gate stays `unknown`.

## What each seat must cover

A case is not ready for synthesis until every line below is either accepted by both seats or closed as `unknown` with a record that shows the data are absent. Skipping a line is not closure.

Clinical and sciences lines:

| Line | Question | Gate it may fill |
|---|---|---|
| Trial record | Which NCT ids match each drug and the pair, for the proposed condition and for the labeled uses? | `clinical_signal` stays `unknown` when no posted human result exists |
| Female signal | Is there a favorable result in women from a posted trial, a Drug Trials Snapshot, or an open-access paper, a null or unfavorable result, or no sex-specific result? | `wh_efficacy_in_women` |
| Trial gap | Did those earlier trials exclude women, enroll a male-majority sample, omit sex-specific results, use an endpoint that misses the female presentation, or leave a female subgroup unpursued? | Trial tokens inside `wh_miss_type` |
| Safety and reproduction | What do the openFDA label text, LactMed, and posted results say about safety, pregnancy, lactation, and hormonal therapy for this adult population? | `safety_acceptable`, `wh_safety_in_women`, `wh_reproductive_class`, `wh_contraception_ddi` |
| Dose and formulation experience | What dose, duration, and existing dosage form were actually studied or labeled? | `wh_regimen_fit`, and input to `no_reformulation` |

ReGen candidate-identification lines:

| Line | Question | Gate it may fill |
|---|---|---|
| Orange Book eligibility | Is each ingredient listed, in an existing dosage form, with no unexpired patent and no unexpired exclusivity? | `generic_a`, `generic_b`, `patent_free_a`, `patent_free_b`, `no_reformulation` |
| Indication class | Is the proposed use a different class from each drug's labeled indication, and is it already a common off-label use? | `cross_class_a`, `cross_class_b`, `not_common_offlabel`, `different_indication` |
| Criteria map | Which official criteria does the cited evidence address, and which official criteria have no retrieved support? | No numeric score. A coverage note only |
| Unappreciated female use | Do the accepted clinical lines plus `different_indication` meet the hit rule in `docs/womens-health-perspective.md`? | `wh_unappreciated`, `wh_miss_type`, `proposed_sex` |
| Distinct package | Is this pair scientifically distinct from leads already accepted in this run, given the six-submission cap? | A queue note. It does not delete the other lead |
| Burden | Is the condition on the named priority list, or does a MEPS table state its US expenditures? Does a female-specific GBD or MEPS figure exist? | `burden_verified`, `wh_burden` |

### Ratings

The ranker reaches `hit` only when the five women's health ratings are numbers from 0 through 5. The seats write a rating only by applying this rubric to accepted records. Both seats must accept the same number. A rating is not a clinical judgment beyond the rubric, and it is not an official NIH weight.

| Rating | 1 | 3 | 5 |
|---|---|---|---|
| `wh_efficacy` | One accepted source reports a favorable outcome in women | A second accepted source agrees | The favorable result is a women-only trial or a prespecified female analysis, and a second source agrees |
| `wh_safety` | Label safety text was retrieved | Label text plus LactMed or a posted safety result were retrieved and no contraindication for the proposed adult population is named | Those sources classify pregnancy, lactation, and the pair interaction |
| `wh_burden_rating` | One female-specific burden figure was retrieved | A GBD female measure and a sex-split MEPS figure were both retrieved | In one of those tables the female figure is at least half the both-sex figure for the same year and condition |
| `wh_ddi` | Both label interaction sections were retrieved | Neither label names an unmitigated interaction between the two drugs | A retrieved source classifies the pair and the hormonal-therapy interaction |
| `wh_stratification` | Proposed use is adult women | Sex and reproductive class are both specified | Sex, reproductive class, and the trial-gap token are all specified |

Values 0, 2, and 4 are unused. If the seats cannot agree on a cell, that rating stays blank and the row stays in review.

## How a session runs

One session is one unordered pair plus one condition. Design discussions about CARE itself use a separate thread type and cannot write a candidate row.

```mermaid
sequenceDiagram
  participant Queue
  participant Retrieval
  participant CS as Clinical and sciences
  participant RI as ReGen identification
  participant Rank as rank.py
  Queue->>Retrieval: next case, highest DRACO score among open rows
  Retrieval->>CS: Orange Book rows, trial records, criteria card
  Retrieval->>RI: the same packet
  par Opening
    CS->>RI: claims for the five clinical lines
    RI->>CS: claims for the five ReGen lines
  end
  CS->>RI: accept, reject, or insufficient on each ReGen claim
  RI->>CS: accept, reject, or insufficient on each clinical claim
  Note over CS,RI: Allowlisted API calls during the exchange, then one revision
  RI->>CS: synthesis of accepted values and remaining unknowns
  CS->>Rank: agreed row, or the row stays unknown where they differ
```

Turn budget for the default path:

- Retrieval runs before either model speaks. During the discussion each seat may request up to 12 allowlisted API or bulk-file lookups, including one revision pass.
- Opening claims are parallel.
- One challenge pass each way.
- One revision each, limited to claims the other seat marked insufficient.
- One synthesis, drafted by the ReGen seat and accepted or split by the clinical seat.
- Each turn is a short structured note: line id, proposed value, record ids, criterion ids, and a few sentences. The session stops at the budget even if a model wants to continue. Unfinished lines stay `unknown`.

Message types are `query`, `record`, `claim`, `challenge`, and `synthesis`. `record` messages are written by retrieval code and are immutable. Models do not edit each other's claims. A challenge is `accept`, `reject`, or `insufficient`.

Resolution:

- Both seats accept the same value and the same record ids: write that value.
- Either seat rejects, or either seat says insufficient after the revision: write `unknown` and keep both record ids in the reason.
- The veto table overrides a crossed acceptance. A safety rejection from the clinical seat stays a rejection.
- `wh_unappreciated=yes` is written only when the clinical seat has an accepted favorable female signal, an accepted trial-gap token, and the ReGen seat has an accepted `different_indication`.
- Agreed `no` on female efficacy, safety, or an Orange Book eligibility gate is an affirmative finding. `rank.py` already turns those into exclusion or review.

The synthesis restates accepted values and lists open lines. It does not add a new conclusion.

## Compelling combinations

After the session, `rank.py` scores the row as it does today.

| Result | Meaning |
|---|---|
| Discussion-complete lead | Every required line is closed, `status` is rankable, and `wh_status` is `hit` |
| Partial | At least one required line is still `unknown` because the models did not finish or the records were insufficient |
| Not a lead | `wh_status` is `miss` or `excluded`, or `status` is `excluded` |

Discussion-complete leads are the compelling set. Within that set the existing sort applies: higher female-signal priority first, then higher provisional regen score, then DRACO score. Pairs that one seat finds exciting and the other cannot support with a record stay out of that set.

The six-submission cap is applied by a person after the compelling set is sorted. The exchange flags near-duplicate science. It does not drop a lead by itself.

## Design thread

The same two seats may discuss a change to CARE: a new gate, a new source, a ranking rule. The clinical seat says whether the change preserves a scientific reading. The ReGen seat says whether the change still identifies eligible leads under the criteria card. Design messages are labeled `design`. They cannot update a candidate row. A design conclusion becomes a doc edit only after a person accepts it.

## Stored case file

Each session stores:

- Case id, drug names, drug ids, condition, DRACO score, and the queue source
- Snapshot ids and hashes for the Orange Book files, the trial extract, and the criteria card
- The full transcript
- The annotation row using the current `GATES`, `WEIGHTS` inputs, and `WH_INPUT_COLUMNS`
- Perspective coverage: closed or open for each required line
- Lead result: discussion-complete lead, partial, or not a lead

Proprietary rankings stay outside public git, consistent with the repository rule.

## Out of scope

`exchange.py` implements the broker, the resolution rules, and the rubric. `discussion.py` implements the text turn. Paywalled papers and controlled-access cohorts such as the Women's Health Initiative, All of Us, or dbGaP stay out of scope. The rubric writes the 0–5 ratings. A live model endpoint is not connected. The session does not generate doses for pregnancy, lactation, or patients under 18.

## Checks

Covered by `test_exchange.py` with synthetic records and mocked API payloads. Those fixtures are not candidate drugs.

- No Orange Book row for an ingredient leaves `patent_free_*` and `generic_*` as `unknown`.
- An unexpired patent that both seats accept sets `patent_free_*` to `no`.
- A registered trial with no posted results, and no open-access paper or Drug Trials Snapshot that reports women, leaves `wh_efficacy_in_women` as `unknown`.
- A LactMed record may support the lactation half of `wh_reproductive_class` and may not set `wh_efficacy_in_women`.
- A generic with no Drug Trials Snapshot stays eligible for review. The absence is not a negative sex finding.
- A GBD female prevalence figure can set `wh_burden` to `yes` and cannot set `burden_verified`.
- A total-population MEPS expenditure is stored as printed. It sets `burden_verified` to `yes` only when that printed figure meets the published bar. A female-only figure does not.
- Two seats applying the rating rubric to the same accepted records can fill the five ratings. A blank rating leaves the row in review.
- A posted null result in women that the clinical seat accepts sets `wh_efficacy_in_women` to `no` even if the ReGen seat wants a hit.
- A female signal with no trial-gap token, or with no `different_indication`, does not set `wh_unappreciated` to `yes`.
- Disagreement after the revision round leaves the disputed gate `unknown`.
- A discussion-complete hit sorts ahead of a partial row with a higher DRACO score when `rank.py` is run on the emitted rows.
