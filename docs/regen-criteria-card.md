# ReGen criteria card

Version 2026-12-07. Short labels for the public challenge pages. This file is not a reproduction of those pages and not an official score.

- https://regendrugschallenge.org/judging-criteria/
- https://regendrugschallenge.org/challenge-priorities/
- https://regendrugschallenge.org/faqs/
- https://regendrugschallenge.org/submission-details/

The annual healthcare-cost bar on the priorities page is one billion dollars. A cited figure is stored as printed. It is not rounded up to that bar.

Named priority conditions:

- Alzheimers disease and related dementias
- Cancer and cancer related conditions
- Chronic kidney disease
- Common cardiovascular diseases
- Common mental health conditions
- Common neurologic conditions
- Diabetes
- Osteoarthritis
- Substance use disorders including alcohol

| Id | Label |
|---|---|
| E1 | Priority condition, or a cited annual US healthcare cost at the published bar |
| E2 | Proposed use is a different class from the labeled indication |
| E3 | Not a common off-label use for the proposed indication |
| E4 | No unexpired patent and no unexpired exclusivity |
| E5 | Existing formulation, with no new formulation required |
| E6 | A clinical or real-world efficacy signal |
| C3 | Safety, dose, and duration for the proposed population |
| C4 | Clinical or real-world evidence, with enough detail to re-find the source |
| C5 | Stratification and drug interactions in the new population |
| C6 | Current dosage form and regimen |

The canonical ids and the priority phrases live in `criteria_card.py`. Replace both when the public pages change.
