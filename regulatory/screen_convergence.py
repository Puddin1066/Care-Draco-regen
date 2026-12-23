"""Tell genuine agreement between screens from agreement that is double counting.

Several screens here reach candidate pairings by different routes, and a pairing that
more than one of them reaches looks better for it. That inference only holds when the
screens read different inputs. Two screens built on the same table agree whenever the
table says so, which carries no information about the pairing at all; a registry trial
and a foreign marketing authorisation are two observations and do.

So a screen is registered with the source it reads, and a pairing's support is counted
in distinct sources rather than in screens. A pairing matched by the free-component list
and the US combination list has been looked at once, by the Orange Book, however many
screens were involved.

The free-component list is registered as a per-component screen rather than a per-pair
one: it answers whether each active is available, not whether the pair was ever reached,
so it is reported separately and never counted as support.

Candidate identities are deliberately absent from this module. It takes screen outputs
and a component list as inputs and returns support counts; the inputs and the outputs
stay out of this repository, per docs/CARE_DEV_PROGRAM.md and regulatory/README.md.
"""

# A screen that is not registered here cannot be scored: an unregistered source would
# otherwise default to counting as independent, which is the error this module exists
# to prevent.
SOURCES = {
    "free_components": "orange_book",
    "us_combination": "orange_book",
    "trial_any": "trial_registry",
    "trial_qualified": "trial_registry",
    "foreign_approved": "foreign_register",
    "interaction": "interaction_table",
}

# Screens that answer a question about the pair. The rest answer one about components.
PAIR_SCREENS = frozenset(SOURCES) - {"free_components"}


def pair_key(components):
    """A stable key for an unordered set of normalised component names."""
    names = sorted({c.strip().upper() for c in components if c and c.strip()})
    if len(names) < 2:
        raise ValueError("a pairing needs at least two distinct components")
    return "+".join(names)


def source_of(screen):
    """The input a screen reads, or ValueError if the screen is not registered."""
    try:
        return SOURCES[screen]
    except KeyError:
        raise ValueError("unregistered screen: %r" % (screen,))


def support(components, hits, available=None):
    """Report how many independent sources reached one pairing.

    ``hits`` maps a screen name to the set of pair keys it reached. A screen whose
    output was not collected is left out rather than passed as an empty set, and comes
    back under ``not_run``, because a screen that did not run is not a screen that
    looked and found nothing.

    ``available`` is the free-component list, if it was collected. Components missing
    from it are reported, and never counted as support either way.
    """
    key = pair_key(components)
    names = key.split("+")

    reached, not_run = {}, []
    for screen in SOURCES:
        if screen == "free_components":
            continue
        if screen not in hits:
            not_run.append(screen)
        else:
            reached[screen] = key in hits[screen]

    sources = sorted({source_of(s) for s, hit in reached.items() if hit})

    if available is None:
        not_run.append("free_components")
        missing = None
    else:
        missing = [n for n in names if n not in available]

    return {
        "pair": key,
        "reached_by": {s: hit for s, hit in sorted(reached.items())},
        "independent_sources": sources,
        "support": len(sources),
        "convergent": len(sources) >= 2,
        "components_not_available": missing,
        "screens_not_run": sorted(not_run),
    }


def report(candidates, hits, available=None):
    """Support for each pairing, plus how far convergence separated them at all.

    ``candidates`` is an iterable of component sequences. The summary carries the
    share of pairings with two or more independent sources, because a screen set whose
    convergent share is near zero or near one has not ranked anything: in the first
    case nothing agrees, in the second everything does, and either way the signal does
    no work.
    """
    rows = [support(c, hits, available) for c in candidates]
    convergent = sum(1 for r in rows if r["convergent"])
    by_support = {}
    for row in rows:
        by_support[row["support"]] = by_support.get(row["support"], 0) + 1
    return {
        "rows": rows,
        "summary": {
            "candidates": len(rows),
            "convergent": convergent,
            "convergent_share": round(convergent / len(rows), 3) if rows else None,
            "by_support": dict(sorted(by_support.items())),
            "sources_collected": sorted(
                {source_of(s) for s in hits if s in PAIR_SCREENS}
            ),
        },
    }
