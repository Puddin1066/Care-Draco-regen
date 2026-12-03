# CARE Capital
Existing CRM foundation: Twenty (https://github.com/twentyhq/twenty). Use upstream self-hosting instructions; do not fork the UI. Configure fundraising opportunities, companies and people via native CRM objects. Keep CRM bound to trusted private access; no custom login UI. Never expose Gmail or CRM credentials to public website.
## Operations
1. Import SEC Form D quarterly bulk TSV files using ingest.py.
2. Enrich fund records with ADV private fund data, SBA directory, portfolio evidence and verified professional contacts.
3. Qualify on documented life sciences interest, fund size, check size and follow-on capacity; unknown reserves stay unknown.
4. Publish qualified companies to Twenty through its REST API after checking workspace schema and deduplication.
5. Generate individualized introductions and approved nonconfidential CARE materials. Gmail sender john@bioticabio.com; OAuth authorization required.
6. Daily discovery and draft preparation; hourly reply sync; follow-up at days 7, 21 and 45 only with relevant new information; stop on reply, decline, opt-out or bounce.
## Initial executable
python capital/ingest.py /path/to/FORMDSUBMISSION.tsv /path/to/ISSUERS.tsv --out /private/path/funds.jsonl
This is a staging importer, not a qualified investor list. No CRM writes or email sends yet. Validate current SEC headers before production use. No real data committed.
Sources: https://www.sec.gov/data-research/sec-markets-data/form-d-data-sets ; https://adviserinfo.sec.gov/adv ; https://docs.twenty.com/
