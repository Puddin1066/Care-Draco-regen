"""Print a two-seat conversation.

python discuss.py prints the synthetic fixture. python discuss.py --live
retrieves ClinicalTrials.gov, openFDA labels, Europe PMC, and the Orange
Book API. Neither command calls a model. Research prioritization only.
"""
import sys
from discussion import PromptSeat,narrate,render_discussion,script_from
from exchange import run_session
from test_exchange import bundle,case

def speak(row_case,records,aside=''):
    clinical=PromptSeat('clinical',script_from('clinical',row_case,records,aside))
    regen=PromptSeat('regen',script_from('regen',row_case,records))
    return run_session(row_case,records,clinical=clinical,regen=regen)

def live():
    import urllib.request
    from discussion import http_transport
    from exchange import Broker
    def opener(url):
        req=urllib.request.Request(url, headers={'User-Agent':'CARE-Draco-regen research lookup'})
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                return resp.status, resp.read().decode('utf-8','replace')
        except Exception as exc:
            code=getattr(exc,'code',None)
            print('Lookup did not return a record', code or type(exc).__name__, url.split('?')[0])
            return 0,''
    broker=Broker(http_transport(opener))
    calls=[
        ('clinical','clinicaltrials',{'term':'metformin women'},'trial_record'),
        ('clinical','openfda_label',{'search':'openfda.generic_name.exact:"METFORMIN HYDROCHLORIDE"'},'safety_reproduction'),
        ('clinical','europepmc',{'query':'metformin women OPEN_ACCESS:Y'},'female_signal'),
        ('regen','openfda_label',{'search':'openfda.generic_name.exact:"LISINOPRIL"'},'safety_reproduction'),
        ('regen','orange_book',{'ingredient':'METFORMIN HYDROCHLORIDE'},'orange_book'),
        ('regen','orange_book',{'ingredient':'LISINOPRIL'},'orange_book'),
    ]
    for seat,source,query,line in calls:
        rec=broker.query(seat,source,query,line)
        print('Retrieved', source, rec['kind'], rec.get('url') or rec['id'])
    row_case={
        'case_id':'live-public-records',
        'disease':'polycystic ovary syndrome',
        'drug_a':'metformin',
        'drug_b':'lisinopril',
        'source':'live public APIs',
        'draco_score':'0.50',
        'proposed_sex':'women',
        'wh_adults_only':'yes',
    }
    print()
    print('Case %s: %s + %s for %s.'%(row_case['case_id'], row_case['drug_a'], row_case['drug_b'], row_case['disease']))
    print('DRACO score %s is the queue position only.'%row_case['draco_score'])
    print()
    print(narrate(row_case, broker.records))
    session=speak(row_case, broker.records, 'This combination looks promising for women.')
    print()
    print(render_discussion(session))
    print()
    if session['lead']=='discussion-complete lead':
        row=session['row']
        print('Promising live case: %s + %s for %s'%(row['drug_a'], row['drug_b'], row['disease']))
    else:
        print('No discussion-complete lead. The shortlist is %s.'%session['lead'])
        print('Open gates: %s'%(session['wh_reason'] or session['reason'] or 'none'))

def main():
    if '--live' in sys.argv:
        live()
        return
    print('Worked example. Fixture names only. Not candidate drugs.')
    print()
    lead=speak(case(),bundle(),'This pair is an exciting lead.')
    print(render_discussion(lead))
    print()
    print('---')
    print()
    partial=speak(case(drug_a='Fixture East',drug_b='Fixture West',draco_score='0.95',case_id='fixture-partial'),bundle('Fixture East','Fixture West',miss=''))
    print(render_discussion(partial))
    print()
    print('Promising fixtures in this run:')
    shown=0
    for session in (lead,partial):
        if session['lead']!='discussion-complete lead':continue
        row=session['row']
        print('- %s + %s for %s'%(row['drug_a'],row['drug_b'],row['disease']))
        shown+=1
    if not shown:print('- none')

if __name__=='__main__':main()
