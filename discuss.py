"""Print the two-seat conversation for the synthetic fixture cases.

Fixture names only. This does not call a model or a live API, and it does
not identify real drug candidates. python discuss.py
"""
from discussion import PromptSeat,render_discussion,script_from
from exchange import run_session
from test_exchange import bundle,case

def speak(row_case,records,aside=''):
    clinical=PromptSeat('clinical',script_from('clinical',row_case,records,aside))
    regen=PromptSeat('regen',script_from('regen',row_case,records))
    return run_session(row_case,records,clinical=clinical,regen=regen)

def main():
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
