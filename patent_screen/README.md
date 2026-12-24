# Benchmark-anchored patent and formulation screen

**Scope:** finds generic pairs whose combination could be protectable, anchored
on three reference products that reached the market from that shape. Five
stages in series, each writing its own output so one can be rerun alone. No
candidate list belongs in this repository; outputs go to private storage, as
`regulatory/README.md` requires.

```sh
export CARE_DATA_ROOT=/private/path     # where the source extracts live
export CARE_SCREEN5_OUT=/private/path/out
python -m patent_screen.screen5                 # full run
python -m patent_screen.screen5 --stage 3       # rerun one stage
python -m patent_screen.screen5 --validate      # benchmark rediscovery
python -m unittest test_screen5
```

## Stages

Cheapest kill first, which is why the clinical read is late rather than early:
in this programme unmet need runs opposite to the evidence, so a clinical gate
placed early deletes the candidates being hunted. Stage 4 therefore scores and
does not filter.

1. **Regulatory availability** — both components generic and free of live IP,
   both available as oral solids, the pair not already an approved US
   combination, and the pair not studied only in oncology. That last matches
   the trial screen's exclusion and is applied by trial condition rather than
   by a list of drugs, because a drug list would wrongly exclude one used in
   both settings.
2. **Biological** — potentiation by any mechanism, on three tracks kept
   separate because they rest on different evidence: enzyme interactions graded
   by the regulator, transporter interactions which it does not grade, and
   pharmacodynamic candidates for which no mechanism source exists at all.
   Includes a same-risk-class safety gate, a parent/metabolite duplication
   check, and a therapeutic-coherence score.
3. **IP and formulation** — Orange Book metadata only. **No patent claim is
   read at any stage**, so a pass means no listed blocker was found, not clear.
4. **Clinical evidence** — scored, never gated, for the reason above.
5. **Commercial** — a documented stub. Its data host is unreachable from the
   environment this was built in and no figure was substituted from memory or a
   secondary source.

## Validation

`--validate` rolls the Orange Book back so a reference product's own
applications and patents are invisible, which is the only honest way to ask
whether the screen would have found it before it existed. Hiding one
application is not enough: every application for the whole ingredient set is
hidden, because a combination may also have generic filings.

The restore after validation reruns **every** stage. It used to rerun only the
first, which left the later stage files holding the last benchmark's
rolled-back universe; anything reading them afterwards silently inherited a
universe with that product's own approval hidden, and one downstream analysis
did exactly that and reported a false result.

A screen that only finds the benchmarks is useless, so rediscovery is a floor
and not the goal.

## Known limits

- Patent **metadata** for the combination sets, patent **claims** for none.
- The safety gate reads class membership, never dose, and has no list for
  seizure threshold, hepatotoxicity or hypoglycaemia, so passing it means
  unchecked rather than safe.
- The pharmacodynamic track has no mechanism source and cannot rank; its only
  ordering signal is trial volume, which measures how much a pair has been
  studied rather than how good a product it would make.
- Glucuronidation and plasma protein-binding displacement are **unscreened**
  rather than absent: the interaction table has no rows for them.
- Several source hosts are blocked from the environment this was built in, and
  each is named in the run output rather than worked around.
