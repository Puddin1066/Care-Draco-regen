# CARE Dev Program

The program uses the four-pool ReGen evidence audit and a separately reviewed
commercial overlay. One exact product, regimen, indication and population scope
can have separate decisions. A failed ReGen rule does not imply a failed
licensing opportunity. Failure on exact-regimen safety or futility cannot be
overridden by commercial protection.

1. Run the [four-pool ReGen program](../regulatory/README.md#regen-program-decisions)
   on curated trials, generics, indications and enhancer data. Clinical results
   establish the strength of the signal; mechanisms alone do not establish synergy.
2. Write a private JSONL overlay, one row per program. Include `program_id`,
   the exact serialized `scope` from the audit when applicable,
   `commercial_route` (`repurposing`, `licensing`, or `co_development`),
   and `facts`. Commercial-only rows may be absent from the ReGen audit.
3. Run the overlay locally, with private inputs and a fresh private output directory:

```sh
umask 077
python -m regulatory.care_dev_program \
  --programs /private/path/programs.jsonl \
  --regen-audit /private/path/regen/audit.json \
  --as-of YYYY-MM-DD --out /private/path/new-dev-run
```

Each fact has `scope`, `gate`, `state` (pass, fail, or potential),
`verified`, `available_on` (ISO date), and a nonempty HTTPS `sources` list.
A reviewer adjudicates the evidence; the script checks provenance and scope,
not whether a source supports its interpretation. Inconsistent evidence stays
unresolved. A product database miss is not a marketed-status determination.
The output keeps the original ReGen decision, commercial gate evidence,
input digests and separate counts.

Common commercial gates: advantage against current care, U.S. market
review, regulatory path, development feasibility, safety/exposure and FTO
review. Licensing additionally requires U.S. rights, dossier access and supply;
co-development additionally requires a qualified partner and dossier access.
A documented protection path is also required: five-year NCE, seven-year orphan,
three-year new investigations, defensible patent, or an exclusive product
license. A designation alone, pending license, patent keyword match, or
505(b)(2) filing route cannot count as protection.

Even an all-pass commercial row is only eligible for human investment review.
Nothing here submits a challenge application, initiates research, sends
outreach, commits funds, or gives regulatory or FTO clearance. Never commit
candidate identities, dossiers, registry decisions, deal terms, or private outputs
to this repository. The CLI rejects output within a Git checkout.

## Approval asset book

Optionally include `approval_assets` on the private program row. Each record
contains `scope`, `asset`, `status` (draft, reviewed, or blocked), `verified`,
`available_on`, and `sources`. The same command returns a route-specific
asset book. Missing, drafted, reviewed and blocked assets are distinct; a
reviewed asset is still a document, not an agency decision. If visible records
disagree, resolve them explicitly rather than silently preferring the favorable entry.

Build the target product profile, clinical and safety evidence,
recruitment-tested synopsis, quality and supply gap analysis, and agency
questions first. A licensing row additionally tracks U.S. rights and foreign
product bridging; a co-development row explicitly tracks sponsor and data
access. Independently track protection/FTO, payer adoption and agency feedback.
These checklist states do not upgrade ReGen or commercial decisions.
