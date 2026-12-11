"""Queue selection from synthetic prediction rows. No live API and no candidate drugs."""
import unittest
from model_scores import attach_model_scores,score_line
from prioritize import build_queue,build_unmet,check_head,classify,format_queue,regen_priority

def prediction(disease,drug_a,drug_b,score,condition='C1'):
    return {
        'condition_id':condition,
        'disease':disease,
        'drug_a_id':'A',
        'drug_a':drug_a,
        'drug_b_id':'B',
        'drug_b':drug_b,
        'source':'fixture-table.csv',
        'draco_score':score,
        'evidence_urls':'',
        'generic_a':'unknown','generic_b':'unknown','patent_free_a':'unknown','patent_free_b':'unknown',
        'no_reformulation':'unknown','burden_verified':'unknown','cross_class_a':'unknown','cross_class_b':'unknown',
        'clinical_signal':'unknown','safety_acceptable':'unknown','not_common_offlabel':'unknown',
        'proposed_sex':'unknown','wh_adults_only':'unknown',
    }

class Queue(unittest.TestCase):
    def test_female_named_condition_is_queued_for_women(self):
        sex,why=classify('endometriosis')
        self.assertEqual(sex,'women')
        self.assertIn('female population',why)

    def test_pregnancy_specific_condition_stays_off_the_queue(self):
        self.assertIsNone(classify('pregnancy complications'))
        self.assertIsNone(classify('pre-eclampsia'))
        rows=build_queue([
            prediction('pregnancy complications','Metformin','Clomifene','0.90'),
            prediction('endometriosis','Fixture One','Fixture Two','0.40','C2'),
        ])
        self.assertEqual([r['disease'] for r in rows],['endometriosis'])

    def test_adrenal_disease_is_not_read_as_kidney_disease(self):
        self.assertIsNone(classify('adrenal gland diseases'))

    def test_cervical_migraine_is_a_neurologic_queue_row(self):
        sex,why=classify('cervical migraine syndrome')
        self.assertEqual(sex,'both')
        self.assertEqual(why,'common neurologic conditions')

    def test_higher_published_score_is_read_first(self):
        rows=build_queue([
            prediction('endometriosis','Fixture One','Fixture Two','0.20','C2'),
            prediction('kidney failure','Fixture Three','Fixture Four','0.80','C3'),
        ])
        self.assertEqual(rows[0]['disease'],'kidney failure')
        self.assertEqual(rows[0]['proposed_sex'],'both')
        text=format_queue(rows,0)
        self.assertLess(text.index('kidney failure'),text.index('endometriosis'))
        self.assertIn('Not checked against public records',text)

    def test_ethanol_is_not_queued_as_a_drug(self):
        rows=build_queue([prediction('anxiety disorders','Alprazolam','Ethanol','0.90')])
        self.assertEqual(rows,[])

    def test_empty_public_lookup_leaves_the_row_partial(self):
        rows=build_queue([prediction('endometriosis','Fixture One','Fixture Two','0.40','C2')])
        checked=check_head(rows,1,lambda source,query: None)
        self.assertEqual(checked,1)
        self.assertEqual(rows[0]['lead'],'partial')
        self.assertIn('wh_efficacy_in_women',rows[0]['open_reason'])
        self.assertIn('no record returned',format_queue(rows,checked))
        self.assertIn('Fixture One + Fixture Two',format_queue(rows,checked))

    def test_a_retrieved_trial_is_cited_and_does_not_set_efficacy(self):
        def transport(source,query):
            if source!='clinicaltrials':return None
            return {'studies':[{'protocolSection':{'identificationModule':{'nctId':'NCT00000001'},'statusModule':{'overallStatus':'COMPLETED'},'eligibilityModule':{'sex':'FEMALE'}}}]}
        rows=build_queue([prediction('endometriosis','Fixture One','Fixture Two','0.40','C2')])
        check_head(rows,1,transport)
        text='\n'.join(rows[0]['citations'])
        self.assertIn('ClinicalTrials.gov NCT00000001',text)
        self.assertIn('female efficacy stays unknown',text)
        self.assertIn('orange_book: no record returned',text)
        self.assertEqual(rows[0]['wh_efficacy_in_women'],'unknown')

class ModelScores(unittest.TestCase):
    def test_unmet_queue_keeps_named_priorities_and_cancer(self):
        self.assertEqual(regen_priority('diabetes mellitus'),'diabetes')
        self.assertEqual(regen_priority('renal cell carcinoma'),'cancer and cancer related conditions')
        self.assertIsNone(regen_priority('adrenal gland diseases'))
        self.assertIsNone(regen_priority('pregnancy complications'))
        rows=build_unmet([
            prediction('endometriosis','Fixture One','Fixture Two','0.40','C2'),
            prediction('renal cell carcinoma','Fixture Three','Fixture Four','0.70','C3'),
            prediction('diabetes mellitus','Fixture Five','Fixture Six','0.50','C4'),
        ])
        self.assertEqual([r['disease'] for r in rows],['renal cell carcinoma','diabetes mellitus'])

    def test_model_scores_stay_blank_until_a_matching_row_is_loaded(self):
        rows=build_unmet([prediction('diabetes mellitus','Fixture Five','Fixture Six','0.50','C4')])
        attach_model_scores(rows)
        self.assertEqual(score_line(rows[0]),'TxGNN unknown / unknown. Encore unknown. Madrigal unknown.')
        attach_model_scores(rows,[
            {'model':'txgnn','drug':'fixture five','disease':'diabetes mellitus','drug_b':'','score':'0.42'},
            {'model':'txgnn','drug':'fixture five','disease':'other disease','drug_b':'','score':'0.99'},
            {'model':'madrigal','drug':'fixture six','drug_b':'fixture five','disease':'','score':'0.15'},
            {'model':'encore','drug':'fixture five','drug_b':'fixture six','disease':'diabetes mellitus','score':'0.08'},
        ])
        self.assertEqual(rows[0]['txgnn_a'],'0.42')
        self.assertEqual(rows[0]['txgnn_b'],'')
        self.assertEqual(rows[0]['madrigal_score'],'0.15')
        self.assertEqual(rows[0]['encore_score'],'0.08')
        self.assertIn('TxGNN 0.42 / unknown',format_queue(rows,0,1))

    def test_madrigal_decoder_score_is_the_symmetric_bilinear(self):
        try:
            import torch
        except ImportError:
            self.skipTest('torch is not installed in this environment')
        from madrigal_scores import pair_scores,symmetric_weight,write_scores
        import tempfile
        original=torch.tensor([[[1.,2.],[3.,4.]]])
        weight=symmetric_weight(original)
        self.assertEqual(float(weight[0,0,1]),float(weight[0,1,0]))
        z1=torch.tensor([1.,0.])
        z2=torch.tensor([0.,1.])
        self.assertEqual(float(pair_scores(z1,z2,weight)[0]),2.0)
        embeddings=torch.stack([z1,z2])
        with tempfile.TemporaryDirectory() as folder:
            path=folder+'/scores.csv'
            written=write_scores([('Alpha','Beta'),('Alpha','Missing')],{'alpha':0,'beta':1},embeddings,weight,['outcome one'],path)
            self.assertEqual(written,1)
            with open(path,encoding='utf-8') as handle:
                self.assertIn('2.0000 raw max (outcome one)',handle.read())
