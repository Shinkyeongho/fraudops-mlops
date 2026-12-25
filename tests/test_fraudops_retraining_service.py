import json
import os
from pathlib import Path
import pickle
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'airflow'/'dags'))
from fraudops_pipeline.data.service_rows import assess_rows, prepare_service_snapshot
from fraudops_pipeline.requests.service import run_service_request
from fraudops_pipeline.rules.service_request import validate_request
from fraudops_pipeline.rules.team_ml import use_ml_source
from fraudops_pipeline.rules.score_policy import default_policy


def fixture():
    features=json.dumps({'TransactionDT':8640000,'card1':10,'card2':20,'addr1':30,'D1':1,'TransactionAmt':10})
    rows=[]
    for i,created,label,source,labeled in [
        (1,'12-01',0,'review','12-02'),(2,'12-02',1,'review','12-03'),
        (3,'12-02',1,'review','12-09'),(4,'12-02',None,None,None),
        (5,'12-04',0,'review','12-05'),(6,'12-02',1,'untrusted','12-03'),
        (7,'12-02',1,'review','12-03'),(8,'11-30',1,'review','12-03'),
        (9,'12-03',1,'review','12-03'),(10,'12-05',1,'review','12-06')]:
        rows.append({'transaction_id':i,'created_at':f'2026-{created}T00:00:00Z','is_fraud':label,
                     'label_source':source,'labeled_at':f'2026-{labeled}T00:00:00Z' if labeled else None,
                     'model_features':features if i!=7 else None,'amount':'10',
                     'source_dataset':'train','source_transaction_id':1 if i==9 else i})
    return pd.DataFrame(rows)


class ServiceRequestTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.settings={'train_start':'2026-12-01T00:00:00Z','train_end':'2026-12-04T00:00:00Z',
                       'calibration_end':'2026-12-05T00:00:00Z','evaluation_end':'2026-12-06T00:00:00Z',
                       'new_after':'2026-12-02T12:00:00Z','label_sources':['review']}
        self.request={'request_id':'backend-4','selected_transaction_ids':[4],
                      'reason':'review','as_of_time':'2026-12-08T00:00:00Z'}
        self.env=patch.dict(os.environ,{'FRAUDOPS_ML_SOURCE':str(ROOT/'ml')})
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop('FRAUDOPS_DB_HOST',None)  # the score policy falls back to the default points

    def run_service(self, request=None, loader=None):
        return run_service_request(request or self.request,self.root,run_id='fixture-run',
                                   settings=self.settings,row_loader=loader or (lambda *_:fixture()))

    def test_transaction_four_pending_and_full_scope_shortages(self):
        result=self.run_service()
        self.assertEqual(result['state'],'skipped')
        self.assertEqual(result['reason'],'skipped_insufficient_labels')
        self.assertEqual(result['selection']['excluded_transactions'],[{'transaction_id':4,'reason':'label_pending'}])
        self.assertEqual(result['counts'],{'new_confirmed':1,'new_fraud':1,'train_rows':2,'train_fraud':1})
        self.assertEqual(result['missing'],{'new_confirmed':9999,'train_fraud':299})
        self.assertEqual(result['evidence_source'],'injected_fixture')

    def test_two_candidate_request_keeps_insufficient_label_skip(self):
        with patch('fraudops_pipeline.modeling.comparison_store.run_candidate') as train:
            result = run_service_request(self.request, self.root, run_id='both-skip',
                                         candidate_model='both', settings=self.settings,
                                         row_loader=lambda *_: fixture())
        train.assert_not_called()
        self.assertEqual(result['reason'], 'skipped_insufficient_labels')

    def test_total_fraud_gate_advances_to_training_at_both_boundaries(self):
        request = {**self.request, 'selected_transaction_ids': [1]}
        for total_fraud, new_confirmed, expected in ((299, 10000, False), (300, 9999, False), (300, 10000, True)):
            with self.subTest(total_fraud=total_fraud, new_confirmed=new_confirmed):
                counts = {'new_confirmed': new_confirmed, 'new_fraud': 50,
                          'train_rows': 10250, 'train_fraud': total_fraud}
                selection = {'included_transaction_ids': [1]}
                with patch('fraudops_pipeline.requests.service.assess_rows',
                           return_value=(selection, counts, None, None)), \
                     patch('fraudops_pipeline.modeling.comparison_store.run_candidate') as train:
                    result = run_service_request(
                        {**request, 'request_id': f'gate-{total_fraud}-{new_confirmed}'}, self.root,
                        run_id='boundary', settings=self.settings, row_loader=lambda *_: fixture(), phase='assess')
                train.assert_not_called()
                self.assertEqual(result['state'], 'running' if expected else 'skipped')
                self.assertEqual(result['missing']['train_fraud'], 300 - total_fraud)
                self.assertEqual(result['required']['train_fraud'], 300)

    def test_selection_does_not_restrict_global_counts_and_exclusions(self):
        request={**self.request,'selected_transaction_ids':list(range(1,11))+[99]}
        rows = fixture()
        rows.loc[rows.transaction_id.eq(1), 'is_fraud'] = 1
        selection,counts,_,_=assess_rows(rows,request,self.settings)
        self.assertEqual(selection['included_transaction_ids'],[1,2])
        reasons={r['transaction_id']:r['reason'] for r in selection['excluded_transactions']}
        self.assertEqual(reasons[3],'label_after_cutoff')
        self.assertEqual(reasons[5],'held_out_transaction')
        self.assertEqual(reasons[6],'untrusted_label_source')
        self.assertEqual(reasons[7],'invalid_or_missing_input')
        self.assertEqual(reasons[8],'outside_data_range')
        self.assertEqual(reasons[9],'duplicate_source_transaction')
        self.assertEqual(reasons[99],'transaction_not_found')
        self.assertEqual(counts['new_confirmed'],1)
        self.assertEqual(counts['new_fraud'],1)
        self.assertEqual(counts['train_fraud'],2)

    def test_new_request_reuses_only_a_completed_identical_comparison(self):
        from fraudops_pipeline.core.files import sha256
        from fraudops_pipeline.data.snapshot import snapshot_paths

        counts = {'new_confirmed': 10000, 'new_fraud': 300, 'train_fraud': 300, 'train_rows': 10000}
        selection = {'included_transaction_ids': [1]}
        fixture_revision = 'initial'

        def prepare(rows, records, settings, request, output, source_hash):
            output.mkdir()
            for name in ('train.csv', 'validation.csv', 'feature_list.json',
                         'reference.json', 'reference_scores.csv'):
                (output / name).write_text(fixture_revision)
            (output / 'snapshot_audit.json').write_text('{"as_of_day": 7}')
            return 7

        def train(snapshot, output, as_of, *, candidate_model, score_policy):
            paths, _ = snapshot_paths(snapshot)
            result = {'status': 'candidate_ready', 'counts': counts, 'candidate_model': candidate_model,
                      'score_policy': score_policy,
                      'comparison': {'selected': 'lightgbm'},
                      'as_of_day': as_of, 'input_sha256': {name: sha256(path) for name, path in paths.items()}}
            output.mkdir()
            (output / 'result.json').write_text(json.dumps(result))
            return result

        def request(request_id):
            return self.run_service({**self.request, 'request_id': request_id})

        with patch('importlib.metadata.version', return_value='fixture-version'), \
             patch('fraudops_pipeline.requests.service.assess_rows', return_value=(selection, counts, None, None)), \
             patch('fraudops_pipeline.requests.service.prepare_service_snapshot', side_effect=prepare), \
             patch('fraudops_pipeline.modeling.comparison_store.run_candidate', side_effect=[
                 RuntimeError('fixture training failure')]) as fit:
            with self.assertRaisesRegex(RuntimeError, 'fixture training failure'):
                request('first')
            fit.side_effect = train
            first = request('first')
            duplicate = request('second')
            self.assertFalse(first['reused_comparison'])
            self.assertEqual(first['comparison_context'], {
                'evaluation_start': pd.Timestamp(self.settings['calibration_end']).isoformat(),
                'evaluation_end': pd.Timestamp(self.settings['evaluation_end']).isoformat(),
                'data_source': 'injected_fixture',
                'reference_version': os.getenv('FRAUDOPS_REFERENCE_VERSION'),
                'score_policy': default_policy(),
            })
            self.assertTrue(duplicate['reused_comparison'])
            self.assertEqual(first['result_path'], duplicate['result_path'])
            self.assertEqual(fit.call_count, 2)
            fixture_revision = 'changed'
            changed = request('third')
            self.assertFalse(changed['reused_comparison'])
            self.assertNotEqual(first['comparison_key'], changed['comparison_key'])
            self.assertEqual(fit.call_count, 3)
            # A comparison finished under a lower minimum must not answer for the higher one.
            with patch.dict(os.environ, {'FRAUDOPS_MIN_EVALUATION_FRAUD': '5000'}):
                stricter = request('fourth')
            self.assertFalse(stricter['reused_comparison'])
            self.assertNotEqual(changed['comparison_key'], stricter['comparison_key'])
            self.assertEqual(fit.call_count, 4)
            self.assertTrue(request('fifth')['reused_comparison'])

    def test_same_request_is_reused_and_changed_request_rejected(self):
        first=self.run_service()
        with patch('fraudops_pipeline.requests.service.query_service_rows',side_effect=AssertionError('must not query')):
            second=run_service_request(self.request,self.root,run_id='second',settings=self.settings)
        self.assertEqual(second['state'],first['state'])
        with self.assertRaisesRegex(ValueError,'different inputs'):
            self.run_service({**self.request,'reason':'changed'})

    def test_invalid_id_time_and_range_are_rejected(self):
        for change in [{'selected_transaction_ids':[True]},{'selected_transaction_ids':['4']},
                       {'selected_transaction_ids':[]},{'as_of_time':'2026-12-08'},
                       {'as_of_time':'2026-12-03T00:00:00Z'}]:
            with self.assertRaises(ValueError):
                validate_request({**self.request,**change},self.settings)

    def test_failed_query_can_be_retried(self):
        with self.assertRaises(RuntimeError):
            self.run_service(loader=lambda *_: (_ for _ in ()).throw(RuntimeError('fixture query failure')))
        status=next(self.root.glob('service-requests/*/status.json'))
        self.assertEqual(json.loads(status.read_text())['state'],'failed')
        self.assertEqual(self.run_service()['state'],'skipped')

    def test_db_timestamps_control_splits_and_newness_without_changing_feature_clock(self):
        use_ml_source(ROOT/'ml')
        _,counts,rows,records=assess_rows(fixture(),self.request,self.settings)
        schema=self.root/'schema.json'
        schema.write_text(json.dumps({c:'float64' for c in ['TransactionDT','TransactionAmt','card1','card2','addr1','D1']}))
        with patch.dict(os.environ,{'FRAUDOPS_INPUT_SCHEMA':str(schema)}):
            cutoff=prepare_service_snapshot(rows,records,self.settings,self.request,self.root/'gold','fixture-hash')
        self.assertEqual(cutoff,7)
        train=pd.read_parquet(self.root/'gold'/'train.parquet')
        self.assertEqual(train.TransactionID.tolist(),['1','2'])
        self.assertEqual(train.is_new.tolist(),[0,1])
        self.assertEqual(train.day.tolist(),[0,1])
        with (self.root/'gold'/'feature_builder.pkl').open('rb') as artifact:
            builder=pickle.load(artifact)
        self.assertTrue(all(str(key).endswith('_99.0') for key in builder.uid_stats.index))
        self.assertEqual(counts['new_fraud'],1)

    def snapshot_of(self, stored, schema):
        """The train split and its preprocessor after adding values to the stored inputs of transactions 1, 2 and 5."""
        use_ml_source(ROOT/'ml')
        rows=fixture()
        for i,extra in stored.items():
            at=rows.index[rows.transaction_id.eq(i)][0]
            rows.loc[at,'model_features']=json.dumps({**json.loads(rows.loc[at,'model_features']),**extra})
        _,_,rows,records=assess_rows(rows,self.request,self.settings)
        numbers={c:'float64' for c in ['TransactionDT','TransactionAmt','card1','card2','addr1','D1']}
        (self.root/'schema.json').write_text(json.dumps({**numbers,**schema}))
        with patch.dict(os.environ,{'FRAUDOPS_INPUT_SCHEMA':str(self.root/'schema.json')}):
            prepare_service_snapshot(rows,records,self.settings,self.request,self.root/'gold','fixture-hash')
        with (self.root/'gold'/'feature_builder.pkl').open('rb') as artifact:
            return pd.read_parquet(self.root/'gold'/'train.parquet'),pickle.load(artifact)

    def test_inputs_with_and_without_has_identity_can_be_in_one_request(self):
        train,_=self.snapshot_of({1:{'DeviceType':'mobile'},2:{'has_identity':0},5:{'has_identity':1}},
                                 {'DeviceType':'object','has_identity':'int8'})
        self.assertEqual(train.TransactionID.tolist(),['1','2'])
        self.assertEqual(train.has_identity.tolist(),[1,0])

    def test_missing_text_stays_missing_as_in_serving(self):
        train,builder=self.snapshot_of({1:{'P_emaildomain':'A.com'}},{'P_emaildomain':'str'})
        self.assertEqual(builder.cat_maps['P_emaildomain'],{'a.com':0})
        self.assertEqual(train.P_emaildomain.tolist(),[0,-1])

    def test_empty_db_still_returns_shortages_and_missing_transaction(self):
        result=self.run_service(loader=lambda *_:fixture().iloc[:0])
        self.assertEqual(result['missing'],{'new_confirmed':10000,'train_fraud':300})
        self.assertEqual(result['selection']['excluded_transactions'][0]['reason'],'transaction_not_found')

    def test_fetch_and_assess_reuse_cached_query_without_training(self):
        with patch('fraudops_pipeline.modeling.comparison_store.run_candidate') as train:
            fetched=run_service_request(self.request,self.root,run_id='staged',settings=self.settings,
                row_loader=lambda *_:fixture(),phase='fetch')
            self.assertEqual(fetched['phase'],'queried')
            self.assertNotIn('counts',fetched)
            with patch('fraudops_pipeline.requests.service.query_service_rows',side_effect=AssertionError('second query')):
                checked=run_service_request(self.request,self.root,run_id='staged',settings=self.settings,phase='assess')
            self.assertEqual(checked['state'],'skipped')
            self.assertEqual(checked['evidence_source'],'injected_fixture')
            self.assertEqual(checked['missing']['new_confirmed'],9999)
        train.assert_not_called()

    def test_sufficient_assessment_waits_for_training_task(self):
        use_ml_source(ROOT/'ml')
        rows=fixture().iloc[:2].copy()
        rows.labeled_at='2026-12-03T00:00:00Z'
        request={**self.request,'selected_transaction_ids':[1]}
        with patch('config.RETRAIN_MIN_NEW_LABELS', 2), patch('config.RETRAIN_MIN_NEW_FRAUD', 1):
            with patch('fraudops_pipeline.modeling.comparison_store.run_candidate') as train:
                checked=run_service_request(request,self.root,run_id='staged',settings=self.settings,
                    row_loader=lambda *_:rows,phase='assess')
        train.assert_not_called()
        self.assertEqual(checked['state'],'running')
        self.assertEqual(checked['phase'],'validated')


if __name__=='__main__':
    unittest.main()
