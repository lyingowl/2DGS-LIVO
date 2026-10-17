#!/usr/bin/env python3
"""R3F1/F2 CPU tests of actual evaluation/CSV interfaces; no training or GPU."""
import argparse
from contextlib import redirect_stdout
import csv
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts/audit_geom_gate/rostub'),str(ROOT),str(ROOT/'scripts')]
os.environ.setdefault('MPLCONFIGDIR','/tmp/tmr-r3b-metric-fix-mpl')
import torch
import test_tmr_r3b as base
from test_tmr_r0 import report_to, read_csv
from utils.frame_lifecycle import FrameLifecycle
from utils.prequential_eval import PrequentialEvaluator, evaluate_render_metrics
from utils.rgb_metrics import metric_record
from utils.tmr_boundary import R3Probe

OUT=ROOT/'output/s6/tmr_r3b_metric_fix'
RESULTS={}


def strict_json(path):
    def reject(value):
        raise AssertionError('non-standard JSON numeric constant: '+value)
    return [json.loads(line,parse_constant=reject) for line in path.read_text().splitlines()]


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):base.Tests.setUpClass()

    @classmethod
    def tearDownClass(cls):base.Tests.tearDownClass()

    def test_actual_evaluate_prequential_training_report_range_and_nan(self):
        cases=[]
        for name in ('above_one','below_zero','normal_float32','equal','gt_outside','nan_prediction','nan_gt'):
            root=Path(tempfile.mkdtemp(prefix='entries_'+name+'_',dir=OUT))
            cam=base.camera(500,120.)
            prediction=torch.ones_like(cam.original_image)*.2
            if name=='above_one':prediction.fill_(2.)
            elif name=='below_zero':prediction.fill_(-1.)
            elif name=='normal_float32':prediction=torch.tensor([.1,.2,.3])[:,None,None].expand_as(prediction).contiguous()
            elif name=='equal':prediction=cam.original_image.clone()
            elif name=='gt_outside':
                cam.original_image=torch.tensor([-.3,.4,1.3])[:,None,None].expand_as(prediction).contiguous()
            elif name=='nan_prediction':prediction[0,0,0]=float('nan')
            elif name=='nan_gt':cam.original_image[0,0,0]=float('nan')
            with mock.patch('utils.tmr_boundary.render_inputs',return_value=(None,None,None)),mock.patch('gaussian_renderer.render',return_value={'render':prediction}):
                actual=list(R3Probe._evaluate({'renderer':{'scaling_modifier':1.}},[cam]))[0][1]
            first=evaluate_render_metrics(prediction,cam.original_image)
            evaluator=PrequentialEvaluator(lambda *_:evaluate_render_metrics(prediction,cam.original_image),
                                           csv_path=str(root/'first.csv'),window_csv_path=str(root/'first_window.csv'),
                                           uid_map_path=str(root/'uids.csv'),window_size=1,run_id='r3f1')
            evaluator.run(cam,1);evaluator.close()
            first_csv=read_csv(root/'first.csv')[0]
            with open(root/'report_stdout.log','w') as log,redirect_stdout(log):
                outputs=report_to(root/'report',cam,prediction)
            frame_rows=outputs['frames']
            expected_valid=name not in ('nan_prediction','nan_gt')
            self.assertEqual(actual['valid'],expected_valid)
            self.assertEqual(first['valid'],expected_valid)
            self.assertEqual(first_csv['valid'],'True' if expected_valid else 'False')
            differences=[]
            for row in frame_rows:
                self.assertEqual(row['valid'],'True' if expected_valid else 'False')
                if expected_valid:
                    differences.append(abs(actual['psnr']-float(row['psnr'])))
                    self.assertLessEqual(differences[-1],1e-6)
                else:self.assertTrue(math.isnan(float(row['psnr'])))
            if expected_valid:
                self.assertLessEqual(abs(actual['psnr']-first['psnr_full']),1e-6)
                self.assertLessEqual(abs(actual['psnr']-float(first_csv['psnr_full'])),1e-6)
                self.assertEqual(actual['sse_rgb'],first['sse_rgb'])
            else:self.assertTrue(math.isnan(actual['psnr']))
            cases.append(dict(case=name,valid=expected_valid,r3_psnr=actual['psnr'] if expected_valid else None,
                              prequential_psnr=first['psnr_full'] if expected_valid else None,
                              max_training_report_delta_db=max(differences) if differences else None,fixture=str(root)))
        RESULTS['actual_entry_comparisons']=cases

    def invalid_fixture(self,phase,kind):
        root=Path(tempfile.mkdtemp(prefix=phase+'_'+kind+'_',dir=OUT));cam=base.camera(400,120.)
        calls=[0]
        def evaluate(state,cameras):
            current_phase=('first','exit','final')[calls[0]];calls[0]+=1
            for current in cameras:
                prediction=current.original_image.clone()+.1
                if current_phase==phase and kind=='nan':prediction[0,0,0]=float('nan')
                selector=torch.zeros(prediction.shape[-2:],dtype=torch.bool) if current_phase==phase and kind=='empty' else None
                row=metric_record(prediction,current.original_image,selector,image_md5=current.image_md5)
                if current_phase==phase:
                    if kind=='valid_false':row['valid']=False
                    elif kind=='inf_sse':row['sse_rgb']=float('inf')
                    elif kind=='inf_psnr':row['psnr']=float('inf')
                    elif kind=='negative_count':row['n_elements']=-3
                    elif kind=='inconsistent_mse':row['mse_rgb']*=2
                    elif kind=='inconsistent_psnr':row['psnr']+=1
                yield current,row
        probe,model,lock=base.Tests().probe(root/'probe',[cam],evaluate=evaluate)
        life=FrameLifecycle(root/'life.csv','r3f2',map_lock=lock,observer=probe.note_lifecycle)
        try:
            probe.ledger.admit('rgb',cam);probe.accept_camera(cam,'train')
            life.note_entry(cam,10);life.note_selected(cam,10);life.note_exit(cam,10)
            probe.checkpoint([cam])
            row=read_csv(root/'probe/train_event_summary.csv')[0]
            self.assertEqual(row['status'],'insufficient_metric')
            self.assertEqual(row['G'],'');self.assertEqual(row['D'],'')
            coverage=probe.manifest['coverage']['train40']
            self.assertEqual(coverage['n_measured'],0)
            self.assertEqual(coverage['n_attempted'],1)
            self.assertEqual(coverage['n_valid_final'],0 if phase=='final' else 1)
            self.assertEqual(coverage['n_invalid_final'],1 if phase=='final' else 0)
            measured=strict_json(root/'probe/measurements.jsonl')
            self.assertEqual(len(measured),3)
            invalid=[r for r in measured if r['measurement_status']=='invalid_rgb']
            self.assertEqual(len(invalid),1);self.assertEqual(invalid[0]['phase'],phase)
            self.assertTrue(invalid[0]['invalid_reasons'])
            attempted=strict_json(root/'probe/measurement_attempts.jsonl')
            self.assertEqual(len(attempted),3)
            self.assertEqual(sum(r['status']=='invalid' for r in attempted),1)
            return dict(phase=phase,kind=kind,status=row['status'],G=row['G'],D=row['D'],
                        coverage=coverage,reason=row['metric_failure_reasons'],fixture=str(root))
        finally:life.close();probe.close()

    def test_first_exit_final_invalid_flags_nonfinite_empty_statistics(self):
        RESULTS['invalid_stage_cases']=[self.invalid_fixture(phase,kind)
            for phase in ('first','exit','final')
            for kind in ('nan','empty','valid_false','inf_sse','inf_psnr','negative_count','inconsistent_mse','inconsistent_psnr')]

    def grouped_fixture(self,mode):
        root=Path(tempfile.mkdtemp(prefix=mode+'_',dir=OUT));cams=[base.camera(600+i,120.) for i in range(2)]
        active=['first']
        def evaluate(state,cameras):
            for i,cam in enumerate(cameras):
                image=cam.original_image.clone()+.1
                if active[0]=='final' and (mode=='all_invalid' or mode=='partial' and i==1):image.fill_(float('nan'))
                yield cam,metric_record(image,cam.original_image,image_md5=cam.image_md5)
                if active[0]=='final' and mode=='consumer_failure':raise RuntimeError('controlled final consumer failure')
        probe,model,lock=base.Tests().probe(root/'probe',cams,evaluate=evaluate)
        life=FrameLifecycle(root/'life.csv','r3f2_group',map_lock=lock,observer=probe.note_lifecycle)
        try:
            for cam in cams:
                probe.ledger.admit('rgb',cam);probe.accept_camera(cam,'train')
                life.note_entry(cam,10);active[0]='first';life.note_selected(cam,10)
                active[0]='exit';life.note_exit(cam,10)
            active[0]='final';probe.checkpoint(cams)
            summary=read_csv(root/'probe/train_event_summary.csv');coverage=probe.manifest['coverage']['train40']
            measured=strict_json(root/'probe/measurements.jsonl');attempted=strict_json(root/'probe/measurement_attempts.jsonl')
            if mode=='partial':
                self.assertEqual(coverage['n_measured'],1);self.assertEqual(coverage['n_valid_final'],1)
                self.assertEqual(coverage['n_invalid_final'],1);self.assertEqual(coverage['n_attempted'],2)
                self.assertEqual(sum(r['status']=='ordered' for r in summary),1)
            elif mode=='all_invalid':
                self.assertEqual(coverage['n_measured'],0);self.assertEqual(coverage['n_valid_final'],0)
                self.assertEqual(coverage['n_invalid_final'],2);self.assertEqual(coverage['n_attempted'],2)
            else:
                self.assertEqual(coverage['n_measured'],0);self.assertEqual(coverage['n_attempted'],1)
                self.assertEqual(coverage['n_failed_attempts'],1);self.assertEqual(coverage['n_observed'],2)
                self.assertFalse(any(r['phase']=='final' for r in measured))
                failed=[r for r in attempted if r['status']=='batch_failed']
                self.assertEqual(len(failed),1);self.assertIsNotNone(failed[0]['metric'])
            for row in summary:
                if row['status']!='ordered':self.assertEqual((row['G'],row['D']),('',''))
            self.assertEqual(coverage['status'],'insufficient')
            return dict(mode=mode,coverage=coverage,summary=summary,fixture=str(root))
        finally:life.close();probe.close()

    def test_partial_success_valid_coverage_and_invalid_attempt_retained(self):
        RESULTS['partial_success']=self.grouped_fixture('partial')

    def test_all_invalid_no_valid_coverage(self):
        RESULTS['all_invalid']=self.grouped_fixture('all_invalid')

    def test_consumer_failure_no_partial_batch_and_attempt_audited(self):
        RESULTS['consumer_failure']=self.grouped_fixture('consumer_failure')


def main():
    global OUT
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=OUT);args=parser.parse_args();OUT=args.out
    OUT.mkdir(parents=True,exist_ok=True)
    log=io.StringIO();result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    (OUT/'test_metric_fix.log').write_text(log.getvalue());print(log.getvalue(),file=sys.stderr)
    RESULTS.update(tests_run=result.testsRun,failures=len(result.failures),errors=len(result.errors),success=result.wasSuccessful(),
                   scope='CPU actual R3 _evaluate, actual first CSV, training_report and R3 checkpoint; renderer/device reconstruction substituted only')
    (OUT/'test_results.json').write_text(json.dumps(RESULTS,indent=2,sort_keys=True,allow_nan=False)+'\n')
    return 0 if result.wasSuccessful() else 1

if __name__=='__main__':sys.exit(main())
