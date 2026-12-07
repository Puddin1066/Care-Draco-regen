"""Versioned labels for the public ReGen criteria pages.

Short ids for the exchange to cite. This is not a copy of those pages and
not an official NIH score. Copied 2026-12-07 from the challenge priorities
and judging criteria pages.
"""
VERSION='2026-12-07'
PAGES=(
    'https://regendrugschallenge.org/judging-criteria/',
    'https://regendrugschallenge.org/challenge-priorities/',
    'https://regendrugschallenge.org/faqs/',
    'https://regendrugschallenge.org/submission-details/',
)
# Annual US healthcare-cost bar stated on the priorities page. Figures are
# compared with the printed number. They are not rounded up to this bar.
COST_BAR=1000000000
PRIORITIES=(
    'alzheimers disease and related dementias',
    'cancer and cancer related conditions',
    'chronic kidney disease',
    'common cardiovascular diseases',
    'common mental health conditions',
    'common neurologic conditions',
    'diabetes',
    'osteoarthritis',
    'substance use disorders including alcohol',
)
ITEMS=(
    ('E1','Priority condition, or a cited annual US healthcare cost at the published bar'),
    ('E2','Proposed use is a different class from the labeled indication'),
    ('E3','Not a common off-label use for the proposed indication'),
    ('E4','No unexpired patent and no unexpired exclusivity'),
    ('E5','Existing formulation, with no new formulation required'),
    ('E6','A clinical or real-world efficacy signal'),
    ('C3','Safety, dose, and duration for the proposed population'),
    ('C4','Clinical or real-world evidence, with enough detail to re-find the source'),
    ('C5','Stratification and drug interactions in the new population'),
    ('C6','Current dosage form and regimen'),
)

def normalize_name(value):
    chars=[]
    for ch in str(value or '').casefold():
        chars.append(ch if ch.isalnum() else ' ')
    return ' '.join(''.join(chars).split())

def on_priority_list(disease):
    name=normalize_name(disease)
    return 1 if name in PRIORITIES else 0
