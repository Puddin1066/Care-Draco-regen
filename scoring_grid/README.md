# Unified scoring grid

**Scope:** reconciles the project's separate screens into one grid, so that
weights can be changed after the fact instead of being fixed in advance. No
candidate list, ranking or screening output belongs in this repository; those
stay in private storage, as `regulatory/README.md` requires.

## Design

One candidate universe, the **union** of the screens' candidate sets. The
union matters: if the universe were pre-filtered on trial evidence, the
trial-evidence column would have no variance and re-weighting it could not
change the order, which is the one thing the grid exists to show.

Every screen then **scores** every candidate it can reach, as its own column
with its own provenance, rather than filtering. Nine columns: trial evidence,
mechanism, patent and formulation position, substitution resistance,
regulatory classification, safety, therapeutic coherence, unmet need and
commercial.

`None` is never `0`. A column no source reached leaves both sides of the
weighted average, so a candidate is neither punished nor credited for it.

Only candidates with every **core** column scored are ranked against each
other; the rest are a lead list. Renormalising across whatever happens to be
scored lets a candidate measured on two columns outrank one measured on six,
which fills the top of the list with thin records.

**Agreement between screens earns no points.** Convergent candidates in this
project were all excluded on a gate, and the screens share inputs, so
agreement can mean two screens read the same table. A test asserts that no
weighting contains an agreement term.

## The unmet-need column

Computed, not judged. Neither `products.txt` nor Drugs@FDA carries an
indication field, and the patent use codes carry a code with no text, so no
count of approved products per condition can be derived from the Orange Book.

Instead: a phase 4 trial runs after approval, so for a condition the number of
distinct approved active ingredients appearing in its phase 4 studies measures
how much approved therapy it already has. Phase 4 studies come from
ClinicalTrials.gov; the ingredient vocabulary is the Orange Book ingredient
column with salts stripped. An indication with late-phase work and nothing
approved is scored apart from an untouched one, because failure and absence
are different things.

Limits, which the output repeats: off-label phase 4 use inflates the count, a
drug approved long ago and never studied again does not appear, a condition
absent from the phase 4 corpus may appear there under another name, and the
measure is approved therapy in active clinical use rather than an approval.

## Running it

```sh
export CARE_DATA_ROOT=/private/path          # defaults to /mnt/project-files
python -m scoring_grid.pull_phase4           # refresh the phase 4 corpus
python -m scoring_grid.unmet_need            # rebuild the unmet-need column
python -m scoring_grid.substitution          # rebuild the substitution column
python -m scoring_grid.grid                  # rebuild the grid and rankings
python -m unittest test_grid test_unmet_need test_substitution
```

Each stage writes its own output, so one column can be refilled without
redoing the rest. `grid.py` reads the unmet-need column from
`unmet_need.json` and falls back to the judged scores when that file is
absent. Write outputs to a directory in authorized private storage outside the
checkout.

## The substitution column

Also computed, and a score rather than a pass-fail gate: an earlier
dose-separability version was tested as a gate and removed, because it
explained a fifth of the real surviving products and excluded one of the
reference products itself. Four additive factors read off what is actually
marketed: release headroom from dosage forms, dispensing channel from routes,
whether the loose pair already appears in post-approval co-administration, and
strength granularity. No factor can exclude a candidate, and a test enforces
that.

Salt and complex forms must be stripped consistently or the join to the
product file silently fails; one ion-exchange complex form missing from the
list cost the column two of its three reference products until it was added.

Limits: it reads what is marketed rather than what could be formulated, phase 4
co-administration under-counts co-prescription that was never studied, a
component not marketed as a single-ingredient product cannot be scored, and it
says nothing about whether a formulation claim is actually available, which
needs patent claims rather than metadata.

## Status

The commercial column scores nothing: its CMS hosts are unreachable from the
environment this was built in, and no figure was substituted from memory or a
secondary source. Benchmark validation reaches one of the three reference products on
inherited data; the other two are absent from the universe because every
upstream screen drops already-approved combinations, so their ranks depend on
a trial score supplied by hand and are not a test. A real validation needs the
upstream screen rerun once per benchmark with that product's application
hidden.

One upstream filter is missing and was deliberately not patched from here: the
trial-pool screen applies a non-oncology exclusion and the patent screen does
not, so out-of-scope pairs reach the grid. The grid marks them and keeps them
out of its actionable set rather than deleting them, because deleting would
hide the gap, and because another analysis's validated counts rest on that
screen's current outputs.
