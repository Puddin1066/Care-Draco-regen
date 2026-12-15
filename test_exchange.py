"""Synthetic fixtures and mocked API payloads.

No network calls are made. These rows are not drug recommendations.
Mocked payloads stand in for ClinicalTrials.gov, openFDA, and Europe PMC.
"""
import unittest
from pathlib import Path
from criteria_card import ITEMS,PRIORITIES
from exchange import Broker,OverrideSeat,make_record,parse_clinicaltrials,parse_europepmc,parse_openfda_label,run_session
from rank import WEIGHTS,ordered

def rec(source,kind,url,**fields):
    return make_record(source,kind,fields,url)

def case(**overrides):
    row={
        'case_id':'fixture-case',
        'disease':'Fixture condition',
        'drug_a':'Fixture North',
        'drug_b':'Fixture South',
        'source':'synthetic fixture',
        'draco_score':'0.20',
        'proposed_sex':'women',
        'wh_adults_only':'yes',
        **{k:'5' for k in WEIGHTS},
    }
    row.update(overrides)
    return row

def bundle(drug_a='Fixture North',drug_b='Fixture South',miss='sex_not_reported'):
    posted={
        'outcome_in_women':'favorable','women_only':1,'safety_result':1,
        'dose':'10 mg','duration':'12 weeks','dosage_form':'tablet',
    }
    if miss:posted['miss_type']=miss
    rows=[
        rec('orange_book','orange_book','fixture://orange/a',ingredient=drug_a,listed=1,patent_unexpired=0,exclusivity_unexpired=0,dosage_form='tablet'),
        rec('orange_book','orange_book','fixture://orange/b',ingredient=drug_b,listed=1,patent_unexpired=0,exclusivity_unexpired=0,dosage_form='tablet'),
        rec('openfda_label','label','fixture://label/a',ingredient=drug_a,safety_text=1,female_safety_addressed=1,contraindicated_adults=0,pregnancy='excluded',interaction_section=1,classifies_pair=1,classifies_hormonal=1,names_partner_unmitigated=0,dose='10 mg',duration='12 weeks',dosage_form='tablet'),
        rec('openfda_label','label','fixture://label/b',ingredient=drug_b,safety_text=1,female_safety_addressed=1,contraindicated_adults=0,pregnancy='excluded',interaction_section=1,classifies_pair=1,classifies_hormonal=1,names_partner_unmitigated=0,dose='10 mg',duration='12 weeks',dosage_form='tablet'),
        rec('clinicaltrials','posted_result','fixture://result',**posted),
        rec('europepmc','paper','fixture://paper',outcome_in_women='favorable'),
        rec('lactmed','lactmed','fixture://lactmed',lactation='acceptable'),
        rec('openfda_label','indication','fixture://indication/a',ingredient=drug_a,different_class=1,common_offlabel=0),
        rec('openfda_label','indication','fixture://indication/b',ingredient=drug_b,different_class=1,common_offlabel=0),
        rec('gbd','gbd','fixture://gbd',sex='female',figure='1200',both_sex_figure='2000',measure='prevalence',year='2023'),
        rec('meps','meps','fixture://meps/women',sex='female',expenditure='400000000'),
        rec('meps','meps','fixture://meps/all',sex='all',expenditure='2000000000'),
    ]
    return rows

class Exchange(unittest.TestCase):
    def test_missing_orange_book_stays_unknown(self):
        row=run_session(case(),[])['row']
        self.assertEqual(row['patent_free_a'],'unknown')
        self.assertEqual(row['generic_a'],'unknown')
        self.assertEqual(row['patent_free_b'],'unknown')

    def test_unexpired_patent_is_accepted_as_no(self):
        records=[rec('orange_book','orange_book','fixture://orange/a',ingredient='Fixture North',listed=1,patent_unexpired=1,exclusivity_unexpired=0,dosage_form='tablet')]
        row=run_session(case(),records)['row']
        self.assertEqual(row['patent_free_a'],'no')
        veto=run_session(case(),records,clinical=OverrideSeat('clinical',{'patent_free_a':'reject'}))
        self.assertEqual(veto['row']['patent_free_a'],'no')

    def test_registry_without_a_female_result_stays_unknown(self):
        records=[rec('clinicaltrials','trial','fixture://trial',nct_id='NCT00000000',results_posted=0)]
        session=run_session(case(),records)
        self.assertEqual(session['row']['wh_efficacy_in_women'],'unknown')
        self.assertEqual(session['status'],'review')

    def test_lactmed_does_not_set_efficacy(self):
        session=run_session(case(),[rec('lactmed','lactmed','fixture://lactmed',lactation='acceptable')])
        self.assertEqual(session['row']['wh_efficacy_in_women'],'unknown')
        self.assertEqual(session['lactation'],'acceptable')

    def test_missing_snapshot_is_not_a_negative_finding(self):
        session=run_session(case(),[rec('clinicaltrials','trial','fixture://trial',results_posted=0)])
        self.assertEqual(session['row']['wh_efficacy_in_women'],'unknown')
        self.assertNotEqual(session['status'],'excluded')

    def test_gbd_female_figure_does_not_verify_cost(self):
        session=run_session(case(),[rec('gbd','gbd','fixture://gbd',sex='female',figure='1000',measure='prevalence',year='2023')])
        self.assertEqual(session['row']['wh_burden'],'yes')
        self.assertEqual(session['row']['burden_verified'],'unknown')
        self.assertEqual(session['burden_expenditure'],'')

    def test_meps_keeps_the_printed_expenditure(self):
        under=run_session(case(),[rec('meps','meps','fixture://meps',sex='all',expenditure='500')])
        self.assertEqual(under['burden_expenditure'],'500')
        self.assertEqual(under['row']['burden_verified'],'no')
        over=run_session(case(),[rec('meps','meps','fixture://meps',sex='all',expenditure='2000000000')])
        self.assertEqual(over['burden_expenditure'],'2000000000')
        self.assertEqual(over['row']['burden_verified'],'yes')
        women=run_session(case(),[rec('meps','meps','fixture://meps',sex='female',expenditure='2000000000')])
        self.assertEqual(women['burden_expenditure'],'2000000000')
        self.assertEqual(women['row']['wh_burden'],'yes')
        self.assertEqual(women['row']['burden_verified'],'unknown')

    def test_priority_condition_verifies_burden_without_a_dollar_figure(self):
        session=run_session(case(disease='Osteoarthritis'),[rec('gbd','gbd','fixture://gbd',sex='female',figure='10',measure='prevalence',year='2023')])
        self.assertEqual(session['row']['burden_verified'],'yes')
        self.assertEqual(session['row']['wh_burden'],'yes')
        self.assertEqual(session['burden_expenditure'],'')

    def test_rubric_fills_ratings_and_a_blank_rating_stays_in_review(self):
        done=run_session(case(),bundle())
        for key in ('wh_efficacy','wh_safety','wh_burden_rating','wh_ddi','wh_stratification'):
            self.assertEqual(done['row'][key],'5',key)
        self.assertEqual(done['wh_status'],'hit')
        self.assertEqual(done['lead'],'discussion-complete lead')
        held=run_session(case(),bundle(),rating_rejects=('wh_efficacy',))
        self.assertEqual(held['row']['wh_efficacy'],'')
        self.assertEqual(held['wh_status'],'review')
        self.assertEqual(held['lead'],'partial')

    def test_null_result_stands_when_the_other_seat_rejects_it(self):
        records=[rec('clinicaltrials','posted_result','fixture://result',outcome_in_women='null')]
        session=run_session(case(),records,regen=OverrideSeat('regen',{'wh_efficacy_in_women':'reject'}))
        self.assertEqual(session['row']['wh_efficacy_in_women'],'no')
        self.assertEqual(session['lead'],'not a lead')

    def test_signal_without_a_trial_gap_is_not_a_hit(self):
        session=run_session(case(),bundle(miss=''))
        self.assertEqual(session['row']['wh_unappreciated'],'unknown')
        self.assertNotEqual(session['wh_status'],'hit')

    def test_signal_without_a_different_indication_is_not_a_hit(self):
        records=[
            rec('clinicaltrials','posted_result','fixture://result',outcome_in_women='favorable',miss_type='sex_not_reported'),
            rec('openfda_label','indication','fixture://indication/a',ingredient='Fixture North',different_class=0,common_offlabel=0),
            rec('openfda_label','indication','fixture://indication/b',ingredient='Fixture South',different_class=0,common_offlabel=0),
        ]
        self.assertNotEqual(run_session(case(),records)['row']['wh_unappreciated'],'yes')

    def test_disagreement_leaves_the_gate_unknown(self):
        records=[rec('clinicaltrials','posted_result','fixture://result',outcome_in_women='favorable')]
        session=run_session(case(),records,regen=OverrideSeat('regen',{'wh_efficacy_in_women':'reject'}))
        self.assertEqual(session['row']['wh_efficacy_in_women'],'unknown')
        self.assertEqual(session['lead'],'partial')

    def test_complete_hit_sorts_ahead_of_a_higher_draco_partial(self):
        hit=run_session(case(),bundle())
        partial=run_session(case(drug_a='Fixture East',drug_b='Fixture West',draco_score='0.95'),bundle('Fixture East','Fixture West',miss=''))
        self.assertEqual(hit['lead'],'discussion-complete lead')
        self.assertEqual(partial['lead'],'partial')
        out=ordered([partial['row'],hit['row']])
        self.assertEqual(out[0]['wh_status'],'hit')
        self.assertEqual(out[0]['drug_a'],'Fixture North')
        self.assertGreater(float(out[1]['draco_score']),float(out[0]['draco_score']))
        self.assertEqual(out[1]['wh_status'],'review')

    def test_broker_ignores_an_empty_payload_and_caps_calls(self):
        calls=[]
        def transport(source,query):
            calls.append(query['q'])
            return None
        broker=Broker(transport)
        first=broker.query('clinical','clinicaltrials',{'q':'same'},'trial_record')
        broker.query('clinical','clinicaltrials',{'q':'same'},'trial_record')
        self.assertEqual(first['kind'],'absent')
        self.assertEqual(calls,['same'])
        self.assertEqual(broker.used['clinical'],1)
        for n in range(12):
            broker.query('regen','europepmc',{'q':n},'female_signal')
        self.assertEqual(len(calls),13)
        blocked=broker.query('regen','europepmc',{'q':'over'},'female_signal')
        self.assertEqual(blocked['kind'],'absent')
        self.assertEqual(blocked['fields']['reason'],'call budget')
        self.assertEqual(len(calls),13)
        self.assertEqual(broker.used['regen'],12)
        with self.assertRaises(ValueError):
            broker.query('clinical','not-a-source',{},'trial_record')
        session=run_session(case(),broker.records)
        self.assertEqual(session['row']['wh_efficacy_in_women'],'unknown')
        self.assertEqual(session['row']['patent_free_a'],'unknown')

    def test_mocked_api_payloads_do_not_invent_a_female_outcome(self):
        """Mocked ClinicalTrials.gov, openFDA, and Europe PMC payloads. Not live responses."""
        study={'protocolSection':{'identificationModule':{'nctId':'NCT00000001'},'eligibilityModule':{'sex':'FEMALE'}},'hasResults':1}
        fields,kind,url=parse_clinicaltrials(study)
        self.assertEqual((kind,fields['results_posted'],fields['nct_id']),('trial',1,'NCT00000001'))
        self.assertNotIn('outcome_in_women',fields)
        self.assertEqual(run_session(case(),[make_record('clinicaltrials',kind,fields,url)])['row']['wh_efficacy_in_women'],'unknown')
        label={'results':[{'warnings':['headache'],'drug_interactions':['see text']}]}
        fields,kind,url=parse_openfda_label(label)
        self.assertEqual(fields['safety_text'],1)
        self.assertEqual(run_session(case(),[make_record('openfda_label',kind,fields,url)])['row']['wh_safety_in_women'],'unknown')
        paper={'resultList':{'result':[{'isOpenAccess':'Y','pmid':'1','title':'Fixture abstract','abstractText':'A sentence about women.'}]}}
        fields,kind,url=parse_europepmc(paper)
        self.assertEqual(kind,'paper')
        self.assertNotIn('outcome_in_women',fields)
        self.assertEqual(run_session(case(),[make_record('europepmc',kind,fields,url)])['row']['wh_efficacy_in_women'],'unknown')

    def test_design_thread_cannot_write_a_row(self):
        with self.assertRaises(ValueError):
            run_session(case(thread='design'),[])

    def test_criteria_card_ids_are_versioned(self):
        text=Path('docs/regen-criteria-card.md').read_text().casefold()
        for item_id,_label in ITEMS:
            self.assertIn(item_id.casefold(),text)
        for phrase in PRIORITIES:
            self.assertIn(phrase,text)
        session=run_session(case(),bundle())
        self.assertEqual(session['criteria_version'],'2026-12-07')
        self.assertIn('E1',session['criteria_ids'])

if __name__=='__main__':unittest.main()
