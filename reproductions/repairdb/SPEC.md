# Reproduction specification

Published reference counts: 168742 drug-disease pairs; 8310 drugs; 4772 disease terms; 156388 source trials; 56 columns. These are reported, not independently measured.

Confirmed source families: AACT, Open Targets, MONDO, MeSH. Published outputs include trial identifiers, phases, trial counts, approval provenance, dates, rare-disease and experimental-treatment flags, safety/efficacy termination signals, chemical and disease identifiers. A pair is one drug and one disease, not a two-drug regimen.

Unknown until original code and guide are acquired: source snapshot versions, extraction SQL, joins, normalization, arm role logic, failure classification, approval rules, missing data policy, exact schema and dependencies. Do not infer these from the abstract.

Acceptance sequence:
1. Acquire original deposit assets; record filenames, byte hashes and release provenance; inspect source code and guide.
2. Pin exact source snapshots and environment, record dependency versions and any unavailable inputs.
3. Audit original release counts and duplicate keys using documented identity columns and trial ID serialization.
4. Execute unchanged upstream code in isolated environment after review. Record commands, exceptions, runtime, counts and input/output hashes.
5. Compare rebuilt and reference rows by documented keys, field-level differences and coverage. Distinguish exact reproduction, version drift and unresolved differences.
6. Only after acceptance, propose separate CARE adapters for Orange Book generic eligibility and international registry coverage; no model or ranking changes in this folder.

No claims of positive efficacy from registration, completion or phase alone. Negative trial flags are not equivalent to proof of inactivity.
