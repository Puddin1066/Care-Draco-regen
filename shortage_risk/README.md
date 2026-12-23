# Generic drug shortage-risk screen

Built 23 December 2026, inside CARE but separate from the combination-generics work.
It scores every old, off-patent, single-ingredient US drug on how fragile its supply is.
It uses supply signals only. Nothing about price, revenue, patient numbers, closed distribution
or therapeutic substitutes is an input, and none of that is computed here.

Rerun: put the five source files listed below in `shortage_risk/data/` (names as in `build.py`), then `python3 -I build.py` (about 75 seconds). Outputs go to `shortage_risk/output/`; keep that folder out of Git.

## Result in one paragraph

Daraprim (pyrimethamine tablets) as it stood on 1 Jan 2015 and on 1 Jul 2015 is flagged, score
5.5 against a threshold of 5, on supply signals alone: one company held the only marketed
product, and only two companies had ever filed an API master file for pyrimethamine. That catch
is cheap, though. The same score flags 494 of the 1,308 old drugs in the 2015 universe, and
Daraprim is tied with 150 others at its score. On the 19 real past shortages used as positive
controls, the score as specified caught 1. A sensitivity run with a stricter maker count caught 6.
It raised no false alarm on 15 widely made generics. Sterile injectables fill the whole top 25 and
49 of the top 50 today, against 32% of all drugs scored. The main limitation: the maker counts come
from Orange Book marketing status, which cannot show who actually ships, and the screen is blind to
the commonest kind of shortage, where many companies hold approvals but one or two plants supply
the market and one of them fails.

## Unit of analysis

One unit is an ingredient base (salt and ester forms stripped, the same 43 suffixes as
the CARE combination screens) crossed with a route family. All injection routes form one family,
INJECTABLE, which is also the sterile-injectable flag. Oral, inhalation, ophthalmic and so on are
their own families. Combination products are excluded. Electrolytes whose salt is the drug
(sodium chloride, potassium chloride, sodium bicarbonate and similar) are kept whole.

Current universe: units with at least one product marketed today (Orange Book type RX or OTC),
no unexpired patent or exclusivity on any marketed product, and a first approval on or before
31 Dec 2011. That leaves **953 units**.

## Signals and weights

Weights were written into `build.py` before the back-test was run and were not changed after.

| Signal | Source | Points |
|---|---|---|
| Distinct companies with a marketed product | Orange Book | 1 → 4, 2 → 3, 3 → 2, 4–5 → 1, 6+ → 0 |
| Distinct holders of an active Type II API master file whose subject starts with the ingredient | FDA DMF list | 0 → 1.5, 1 → 2, 2 → 1.5, 3–4 → 1, 5+ → 0 |
| Sterile injectable | Orange Book dosage form and route | +2 |
| 80% or more of API holders India- or China-named | DMF holder names | +0.5 |
| CGMP warning letter (finished drug or API) to a maker or API holder in the 5 years before the date | FDA warning letters | 1 firm +1, 2+ firms +1.5 |
| Attrition: 3+ companies have left and they are half or more of all that ever held a product | Orange Book | +0.5, current score only |

Flag threshold: **5**. Maximum possible: 10.5.

Zero API master files scores 1.5, not 0, because it usually means the NDA holder makes its own API,
which is a single source too.

Attrition is kept out of the back-test because the Orange Book does not date discontinuations,
so using it at a past date would use knowledge of the future.

## Data sources

| Source | Host | Snapshot |
|---|---|---|
| Orange Book products, patents, exclusivity | www.fda.gov | 11 Dec 2026  |
| List of Drug Master Files, 3rd quarter 2026 | www.fda.gov | file downloaded 23 Dec 2026 |
| Warning letters list export | www.fda.gov | downloaded 23 Dec 2026; partial, see limits |
| CY 2025 Drug Shortages Report to Congress | www.fda.gov | used for context only |
| Drug Shortages Task Force report, 2019 | www.fda.gov | used for context only: 63% of the 163 drugs that went short in 2013–2017 were sterile injectables |

Wanted and blocked in this session: www.accessdata.fda.gov (FDA drug shortage database and the
NDC directory), api.fda.gov (openFDA shortages and NDC endpoints), datadashboard.fda.gov
(inspection classifications), dailymed.nlm.nih.gov.

## How the blocked NDC directory was worked around, and what it costs

The NDC directory is the cleanest way to tell an approval that ships from one that only exists
on paper. Without it, a company counts as a maker today when the Orange Book lists its product as
RX or OTC rather than discontinued. That status is self-reported and lags: a company that has
stopped shipping but not told FDA still counts. So today's maker counts are **upper bounds**, and
the screen will under-flag drugs whose real shippers are fewer than their listed approvals.
Cisplatin is the clearest case: 8 listed makers today, far fewer shipping at the 2023 shortage.

For past dates it is worse, because the Orange Book does not date a discontinuation. At a past date
the screen can only bracket the count:

- **upper bound** (pre-specified for scoring): every company with a product approved by that date,
  including ones that may already have left;
- **lower bound** (sensitivity run, added after the first back-test): companies with a product
  approved by that date that are still marketed today.

## Back-test

### Daraprim 2015

| As of | Makers (upper / lower) | API holders by then | Score | Flagged |
|---|---|---|---|---|
| 1 Jan 2015 | 1 / 1 | 2 (one India-named) | 5.5 | yes |
| 1 Jul 2015 | 1 / 1 | 2 | 5.5 | yes |

Points: single maker 4, two API holders 1.5. The warning-letter signal was not available for 2015.
Both maker bounds agree, so the catch does not depend on the counting choice. The first generic
(Pharmazone) was approved 28 Feb 2020.

In the 2015 universe (1,308 units whose first approval was before 1995, as a proxy for off-patent
in 2015), 494 are flagged and Daraprim ranks 264th, tied with 150 others. So the screen catches
Daraprim, but as one of many single-source old drugs, and it carries no information that would
have singled it out.

### Controls

Positive controls are documented US shortages, picked from the record before any scoring and dated
1 January of the year each began. The list is mine, from the public record, and was not checked
against the FDA shortage database because that is blocked. Negative controls are widely made oral
generics with no major shortage, scored as of 1 Jan 2015.

| Set | n | Flagged, as specified (upper-bound makers) | Flagged, sensitivity (lower-bound makers) |
|---|---|---|---|
| Past shortages | 19 scored, 1 not found | **1** (sodium bicarbonate injection 2017) | **6** (vincristine 2019, leucovorin 2011, sodium bicarbonate 2017, penicillin G benzathine 2016, atropine 2017, fluorouracil 2011) |
| Widely made generics | 15 | **0** | **0** |

Not found: amphetamine mixed salts (2022), a combination product and so outside the unit
definition. It is also a DEA quota shortage, which no supply-structure score would catch.

Missed even on the stricter count: cisplatin and carboplatin 2023, methotrexate and cytarabine
2011, lidocaine, bupivacaine, dextrose, sodium chloride and potassium chloride injections 2017,
morphine and epinephrine injections 2018, amoxicillin 2022, albuterol 2023. These are mostly
shortages where several companies held approvals and one large plant failed (Intas for the
platinum drugs, Ben Venue in 2011, Baxter in Puerto Rico in 2017, Akorn for albuterol). The screen
cannot see plant-level concentration, so it misses them.

Scored on today's data, 2 of the 19 are flagged now: vincristine (7.5) and penicillin G benzathine
(7.0), both single-maker today.

## Ranked output

The ranked list is not committed. This repository is public, and `regulatory/README.md` asks that
drug identities and screening outputs stay out of it. `build.py` writes the list to `output/`,
which should live in private storage outside the checkout. In the 23 Dec 2026 run, 953 drugs were
scored and 242 flagged; sterile injectables were all of the top 25, 49 of the top 50 and 87 of the
top 100, against 32% of all drugs scored.

## Limits

1. Maker counts are Orange Book marketing status, not shipments (NDC directory blocked). Upper
   bounds today, brackets in the past.
2. An Orange Book applicant is not a plant. Many applicants buy finished product from the same
   contract maker, so true concentration is often worse than the count shows.
3. FDA shortage history is not an input, because the shortage database and openFDA are blocked.
   This was asked for and is the single most useful missing signal.
4. API sourcing uses master-file holders, which shows who has filed to supply an API, not who
   supplies it now. Country is guessed from holder names (China provinces and cities, Indian
   company names); unrecognised names count as other.
5. The warning-letter export returned only 1,796 letters dated Jan 2021 to Apr 2026 (240 drug CGMP
   letters), and its paging repeats, so the list is incomplete. Letters are matched to companies by
   the first two words of the name, which over-matches: a letter to one plant counts against every
   product of that company. The signal is unavailable before 2022, so no pre-2022 back-test uses it.
6. Off-patent status in the 2015 universe is a proxy (first approval before 1995).
7. Controls were chosen by me from the public record and number 34 in all; the hit rates are
   indicative, not a validation.

## What would fix most of this

Allowing www.accessdata.fda.gov and api.fda.gov in network access gives the NDC directory (real
shippers), FDA's shortage and discontinuation history (an input and a much larger control set with
real dates), and import alerts. datadashboard.fda.gov adds plant inspection outcomes.

## Files

- `build.py`: the whole screen and back-test, including the control lists.
