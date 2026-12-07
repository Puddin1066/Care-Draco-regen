"""Synthetic fixtures only. These rows are not drug recommendations or API data."""
import csv,sys,tempfile,unittest
from pathlib import Path
import rank
from rank import GATES,WEIGHTS,annotate,ordered
from womens_health import WH_WEIGHTS,assess_womens_health,blank_annotation

def ready(**overrides):
    row={
        **{g:'yes' for g in GATES},
        **{k:'5' for k in WEIGHTS},
        'disease':'Example condition',
        'drug_a':'Drug A',
        'drug_b':'Drug B',
        'source':'synthetic fixture',
        'evidence_urls':'fixture',
        'draco_score':'0.9',
        'proposed_sex':'women',
        'wh_adults_only':'yes',
        'wh_burden':'yes',
        'wh_efficacy_in_women':'yes',
        'wh_unappreciated':'yes',
        'wh_miss_type':'different_indication|sex_not_reported',
        'wh_safety_in_women':'yes',
        'wh_population_ddi':'yes',
        'wh_regimen_fit':'yes',
        'wh_reproductive_class':'pregnancy_excluded',
        'wh_reproductive_note':'synthetic fixture: adults; pregnancy and lactation excluded; hormone therapy out of scope',
        'wh_contraception_ddi':'na',
        'wh_evidence_urls':'fixture',
        'wh_efficacy':'5','wh_safety':'5','wh_burden_rating':'5','wh_ddi':'5','wh_stratification':'5',
    }
    row.update(overrides)
    return row

class WomensHealth(unittest.TestCase):
    def test_weights_are_separate(self):
        self.assertEqual(sum(WH_WEIGHTS.values()),100)
        self.assertEqual(len(set(WH_WEIGHTS)&set(WEIGHTS)),0)

    def test_applied_does_not_change_regen_score(self):
        status,score,reason,wh_status,wh_priority,wh_reason=annotate(ready(wh_stratification='0'))
        self.assertEqual((status,score,reason),( 'rankable',100.0,''))
        self.assertEqual(wh_status,'hit')
        self.assertEqual(wh_priority,90.0)
        self.assertEqual(wh_reason,'')

    def test_legacy_row_stays_rankable(self):
        row=ready()
        for key in blank_annotation():row.pop(key)
        status,score,_,wh_status,wh_priority,wh_reason=annotate(row)
        self.assertEqual((status,score,wh_status,wh_priority,wh_reason),('rankable',100.0,'review',None,'proposed_sex'))

    def test_men_ignores_female_safety_failure(self):
        status,score,_,wh_status,wh_priority,_=annotate(ready(proposed_sex=' men ',wh_safety_in_women='no'))
        self.assertEqual((status,score,wh_status,wh_priority),('rankable',100.0,'not_applicable',None))

    def test_unknown_gap_does_not_exclude(self):
        status,score,_,wh_status,wh_priority,wh_reason=annotate(ready(wh_efficacy_in_women='unknown'))
        self.assertEqual((status,score,wh_status,wh_priority),('rankable',100.0,'review',None))
        self.assertIn('wh_efficacy_in_women',wh_reason)

    def test_women_safety_failure_excludes(self):
        status,score,reason,wh_status,priority,wh_reason=annotate(ready(wh_safety_in_women='no',wh_burden='unknown'))
        self.assertEqual((status,score,wh_status,priority),('excluded',None,'excluded',None))
        self.assertEqual(reason,wh_reason)
        self.assertEqual(reason,'wh_safety_in_women')

    def test_both_failure_returns_to_review(self):
        status,score,reason,wh_status,_,_=annotate(ready(proposed_sex='both',wh_efficacy_in_women='no'))
        self.assertEqual((status,score,wh_status,reason),('review',None,'excluded','wh_efficacy_in_women'))

    def test_eligibility_failure_stays_excluded(self):
        status,score,reason,wh_status,wh_priority,_=annotate(ready(patent_free_a='no',wh_safety_in_women='no'))
        self.assertEqual(status,'excluded')
        self.assertIsNone(score)
        self.assertEqual(wh_status,'excluded')
        self.assertIsNone(wh_priority)
        self.assertEqual(reason,'patent_free_a,wh_safety_in_women')

    def test_completed_lens_does_not_repair_eligibility(self):
        status,_,_,wh_status,wh_priority,_=annotate(ready(generic_a='no'))
        self.assertEqual(status,'excluded')
        self.assertEqual(wh_status,'hit')
        self.assertEqual(wh_priority,100.0)

    def test_regimen_and_minors_hold_without_exclusion(self):
        for field in ('wh_regimen_fit','wh_adults_only'):
            status,score,_,wh_status,wh_priority,wh_reason=annotate(ready(**{field:'no'}))
            self.assertEqual((status,score,wh_status,wh_priority),('rankable',100.0,'review',None),field)
            self.assertEqual(wh_reason,field)

    def test_reproductive_paths(self):
        self.assertEqual(assess_womens_health(ready(wh_reproductive_class='acceptable',wh_contraception_ddi='na'))[:3],('review',None,'invalid:wh_contraception_ddi'))
        self.assertEqual(assess_womens_health(ready(wh_reproductive_note='  '))[0],'review')
        self.assertIn('wh_reproductive_note',assess_womens_health(ready(wh_reproductive_note='  '))[2])
        status,_,_,wh_status,_,_=annotate(ready(wh_reproductive_class='contraindicated'))
        self.assertEqual((status,wh_status),('excluded','excluded'))
        hit=assess_womens_health(ready(wh_reproductive_class='acceptable',wh_contraception_ddi='yes'))
        self.assertEqual(hit[0],'hit')

    def test_invalid_and_ratings(self):
        self.assertEqual(assess_womens_health(ready(wh_burden='na'))[2],'invalid:wh_burden')
        self.assertEqual(assess_womens_health(ready(wh_evidence_urls=''))[2],'wh_evidence_urls')
        self.assertEqual(assess_womens_health(ready(wh_efficacy='nan'))[2],'missing or invalid ratings')
        self.assertEqual(assess_womens_health(ready(wh_ddi='6'))[0],'review')

    def test_hits_sort_ahead_of_other_rankable_pairs(self):
        men=ready(proposed_sex='men',drug_a='Drug M',drug_b='Drug N')
        appreciated=ready(wh_unappreciated='no',drug_a='Drug Q',drug_b='Drug R')
        zero=ready(**{k:'0' for k in WH_WEIGHTS},drug_a='Drug Y',drug_b='Drug Z')
        mid=ready(wh_efficacy='1',drug_a='Drug C',drug_b='Drug D')
        strongest=ready(human_efficacy='4',drug_a='Drug E',drug_b='Drug F')
        out=ordered([men,zero,appreciated,strongest,mid])
        self.assertEqual([r['drug_a'] for r in out],['Drug E','Drug C','Drug Y','Drug M','Drug Q'])
        self.assertEqual([r['wh_status'] for r in out],['hit','hit','hit','not_applicable','miss'])
        self.assertEqual(out[0]['wh_priority'],100.0)
        self.assertEqual(out[0]['regen_score'],92.0)
        self.assertEqual(out[1]['wh_priority'],68.0)
        self.assertEqual(out[1]['regen_score'],100.0)
        self.assertEqual(out[4]['status'],'rankable')

    def test_objective_requires_trial_gap_and_different_indication(self):
        self.assertEqual(assess_womens_health(ready(wh_miss_type='different_indication'))[0],'review')
        self.assertEqual(assess_womens_health(ready(wh_miss_type='different_indication,male_predominant'))[0],'hit')
        self.assertEqual(assess_womens_health(ready(wh_miss_type='sex_not_reported'))[2],'invalid:wh_miss_type')
        self.assertEqual(assess_womens_health(ready(wh_unappreciated='unknown'))[0],'review')
        status,score,reason,wh_status,priority,wh_reason=annotate(ready(wh_unappreciated='no'))
        self.assertEqual((status,score,wh_status,priority,reason,wh_reason),('rankable',100.0,'miss',None,'','wh_unappreciated'))

    def test_duplicate_pair(self):
        with self.assertRaises(ValueError):
            ordered([ready(),ready(drug_b='Drug A',drug_a='Drug B')])

    def test_main_writes_columns(self):
        women=ready()
        men=ready(proposed_sex='men',drug_a='Drug C',drug_b='Drug D',wh_safety_in_women='no')
        fields=list(women)
        with tempfile.TemporaryDirectory() as d:
            src,dst=Path(d)/'evidence.csv',Path(d)/'ranked.csv'
            with src.open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerow(men);w.writerow(women)
            old=sys.argv
            try:
                sys.argv=['rank.py',str(src),'--out',str(dst)]
                rank.main()
            finally:
                sys.argv=old
            with dst.open(newline='') as f:out=list(csv.DictReader(f))
        self.assertEqual(out[0]['drug_a'],'Drug A')
        self.assertEqual(out[1]['drug_a'],'Drug C')
        self.assertEqual(out[0]['status'],'rankable')
        self.assertEqual(out[0]['wh_status'],'hit')
        self.assertEqual(out[0]['regen_score'],'100.0')
        self.assertEqual(out[0]['wh_priority'],'100.0')
        self.assertEqual(out[1]['wh_status'],'not_applicable')
        self.assertEqual(out[1]['wh_priority'],'')
        self.assertEqual(out[1]['status'],'rankable')

    def test_unreviewed_blank_stays_in_review(self):
        row={**blank_annotation(),'proposed_sex':'women'}
        status,priority,reason=assess_womens_health(row)
        self.assertEqual((status,priority),('review',None))
        self.assertIn('wh_burden',reason)
        self.assertNotIn('invalid:',reason)

if __name__=='__main__':unittest.main()
