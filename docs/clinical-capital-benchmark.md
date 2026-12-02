# CARE clinical capital benchmark
Status: initial research specification, not validated cost model.
## Verified funding precedents
- Cures Within Reach 2026 AI-driven repurposing RFP: up to USD 100,000 including 10% institutional match; investigator-led POC/Phase I/IIA, approved therapies; deadline closed. https://www.cureswithinreach.org/programs/funding-opportunities-rfps/
- CWR describes grants of USD 60,000–250,000 supporting small human POC studies or expansions. https://www.cureswithinreach.org/about-us-repurposing-research-leader/
- 2027 AI Bridge preclinical RFP announced, spring submission window anticipated; monitor official page. No assumption of eligibility or combination acceptance.
- Completed trials registry: https://www.cureswithinreach.org/programs/recently-completed-repurposing-research/ ; link awards, registry IDs and outcomes before treating as cost precedents.
## Negative-control precedent
Naltrexone fibromyalgia: small randomized crossover trial n=31 showed pain improvement (PMID 23359310); later randomized crossover n=58 did not show clinically relevant efficacy (PMID 38226027); 2026 INNOVA n=98 found no clinically meaningful benefit (PMID 42385209). Do not rank as successful asset or infer full expenditures from grant amounts.
## Data contract
One record per trial: intervention, indication, combination flag, registry ID, sponsor, enrollment, duration, arms, endpoint, outcome classification, grant ID, award amount/currency/year, award scope, institutional match, in-kind contributions, actual total cost (nullable), source URLs, extraction date. Keep award ceilings distinct from disbursed funding and full costs. Do not impute missing costs as zero. Include null/negative outcomes.
## Candidate gates
1. Established exposure and clinically feasible doses; assess interactions and combination-specific safety.
2. Disease relevant activity and incremental benefit beyond monotherapies.
3. Regulatory determination, IND or documented exemption where applicable, IRB, supply, IP and clinical partner.
4. Powered controlled study with validated endpoint, recruitment evidence and line-item budget.
5. Classify result against prespecified endpoint; independent confirmation where justified.
Planning scenarios only: experimental $15–50k; preparation $25–75k; exploratory clinical $50–250k incremental cash with academic infrastructure; confirmatory $250k–1.5M. Obtain site/CRO quotes and include internal labor, indirect costs, safety, monitoring, insurance and contingency separately. No automatic assumption of IND exemption, grants or cheap recruitment.
## Integration specification
Join trial records to candidate indication and intervention identifiers; generate comparable trial shortlist; estimate low/base/high costs and uncertainty from enrollment, site count, visits, duration, drug supply, monitoring, regulatory and CMC gaps. Rank by evidence quality and cost to decision, not positive results alone. Reject infeasible safety or underpowered design irrespective of cost. Keep public repo free of proprietary candidate rankings.
Acceptance: five candidate-specific protocols with sourced comparators, explicit funding versus full cost, documented assumptions and independent feasibility review. This document does not implement the ranking or establish successful low-cost trial expenditures.
