"""Saved text turns and mocked HTTP. No live model and no live API."""
import json,unittest
from discussion import PromptSeat,http_transport,live_url,render_discussion,script_from
from exchange import Broker,FactSeat,run_session
from test_exchange import bundle,case

def speak(row_case,records,aside=''):
    clinical=PromptSeat('clinical',script_from('clinical',row_case,records,aside))
    regen=PromptSeat('regen',script_from('regen',row_case,records))
    return run_session(row_case,records,clinical=clinical,regen=regen)

class Discussion(unittest.TestCase):
    def test_unsourced_sentence_is_set_aside(self):
        session=speak(case(),bundle(),'This pair is an exciting lead.')
        text=render_discussion(session)
        self.assertIn('This pair is an exciting lead.',text)
        self.assertIn('Set aside, no usable record:',text)
        self.assertEqual(session['lead'],'discussion-complete lead')
        self.assertIn('Fixture North + Fixture South',text)

    def test_saved_turn_matches_the_record_reader(self):
        records=bundle()
        row_case=case()
        spoken=speak(row_case,records)
        read=run_session(row_case,records,clinical=FactSeat('clinical'),regen=FactSeat('regen'))
        for gate in ('wh_efficacy_in_women','patent_free_a','wh_burden','burden_verified','wh_unappreciated'):
            self.assertEqual(spoken['row'][gate],read['row'][gate],gate)
        self.assertEqual(spoken['lead'],read['lead'])
        self.assertEqual(spoken['wh_priority'],read['wh_priority'])

    def test_claim_that_cites_the_wrong_record_is_dropped(self):
        records=bundle()
        lactmed=next(r for r in records if r['kind']=='lactmed')
        text=json.dumps({'type':'claim','gate':'wh_efficacy_in_women','value':'yes','record_ids':[lactmed['id']],'line':'female_signal','text':'LactMed shows a benefit.'})
        seat=PromptSeat('clinical',text)
        self.assertEqual(seat.propose(case(),records),[])
        self.assertIn('LactMed shows a benefit.',seat.discards())

    def test_gapless_fixture_stays_off_the_shortlist(self):
        session=speak(case(drug_a='Fixture East',drug_b='Fixture West'),bundle('Fixture East','Fixture West',miss=''))
        text=render_discussion(session)
        self.assertEqual(session['lead'],'partial')
        self.assertIn('Still open: trial gap.',text)
        self.assertNotIn('discussion-complete lead',text)

    def test_open_calls_use_the_public_endpoints(self):
        self.assertIn('https://clinicaltrials.gov/api/v2/studies?',live_url('clinicaltrials',{'term':'fixture'}))
        self.assertIn('https://api.fda.gov/drug/label.json?',live_url('openfda_label',{'search':'fixture'}))
        self.assertIn('https://www.ebi.ac.uk/europepmc/webservices/rest/search?',live_url('europepmc',{'query':'fixture'}))
        with self.assertRaises(ValueError):
            live_url('gbd',{})
        seen=[]
        def opener(url):
            seen.append(url)
            if 'label.json' in url:return 200,'{"results":[{"warnings":["headache"]}]}'
            return 404,''
        broker=Broker(http_transport(opener))
        empty=broker.query('clinical','clinicaltrials',{'term':'fixture'},'trial_record')
        label=broker.query('clinical','openfda_label',{'search':'fixture'},'safety_reproduction')
        self.assertEqual(empty['kind'],'absent')
        self.assertEqual(label['kind'],'label')
        self.assertEqual(len(seen),2)
        session=run_session(case(),broker.records)
        self.assertEqual(session['row']['wh_efficacy_in_women'],'unknown')
        self.assertEqual(session['row']['wh_safety_in_women'],'unknown')

if __name__=='__main__':unittest.main()
