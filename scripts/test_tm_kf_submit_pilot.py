"""CPU-only checks for the KF-OBS-P single-arm pilot package (no ROS/GPU)."""
import json, shutil, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
import tm_kf_submit_pilot as pilot


def run():
    checks=[]
    def check(name,cond,detail=None):
        if not cond: raise AssertionError('%s failed: %r'%(name,detail))
        checks.append(dict(name=name,ok=True,detail=detail))
    pkg=pilot.PACKAGE
    commands=json.loads((pkg/'commands.json').read_text())
    prepare=json.loads((pkg/'prepare.json').read_text())
    check('single_arm',set(commands['train'])=={'ctl_s0'} and set(commands['publisher'])=={'ctl_s0'})
    argv=commands['train']['ctl_s0']
    check('submit_flag_in_argv','--tmr_submit_ledger' in argv)
    check('r3_in_argv','--tmr_r3_manifest' in argv)
    check('r3_present',prepare['policy']['r3_present'] is True and prepare['policy']['submit_ledger'] is True)
    cfg=json.loads((pkg/'runs/ctl_s0/slam_cfg.json').read_text())
    check('submit_flag_in_config',cfg.get('tmr_submit_ledger') is True)
    idx=json.loads((pkg/'inputs/bag_index_normalized.json').read_text())
    check('index_version',idx.get('normalized_version')=='odom-full-v2'
          and bool(idx.get('lookup_normalized')))
    check('index_sha',pilot._sha(pkg/'inputs/bag_index_normalized.json')==prepare['normalized_index']['sha256'])
    check('isolated_paths',str(pkg) in commands['paths']['ctl_s0']['run_dir'])
    # dry-run is actual, no ROS/training.
    dry=pilot.dry_run(pkg)
    check('dry_run_ok',dry['ok'] and dry['checks']['submit_ledger'] and dry['checks']['single_arm'])
    # missing/illegal index rejected
    bad=Path(tempfile.mkdtemp(prefix='kfobs_bad_'))/'bad_index.json'; bad.write_text('{}')
    try: pilot._check_index(bad)
    except SystemExit: check('bad_index_rejected',True)
    else: raise AssertionError('bad index accepted')
    # default execute refusal
    try: pilot.run(pkg,execute=False)
    except SystemExit as e: check('requires_execute','--execute' in str(e))
    else: raise AssertionError('pilot ran without --execute')
    # The wrapper's run path rebuilds commands through the same reviewed runner
    # patching; verify the rebuilt argv keeps ctl_s0 + ledger + new index.
    tmp=Path(tempfile.mkdtemp(prefix='kfobs_rebuild_'))
    with pilot._pilot_patches(pilot.INDEX):
        cfg=pilot.n5.arm_configs()
        cfg.update(aux_depth_unknown_policy='skip',
                   tmr_terminal_eval_manifest=str(pilot.TERMINAL),
                   tmr_terminal_eval_alternatives=str(pilot.ALTERNATIVES),
                   tmr_submit_ledger=True)
        facts=pilot.base.load_bag_facts()
        written=pilot.runner.write_armed_runs((pilot.ARM,), cfg, facts, ROOT,
                                              tmp/'runs', pilot.n5.load_identity(facts))
        rebuilt=pilot.runner.build_commands(written, facts, ROOT)
    argv_rebuilt=rebuilt['train']['ctl_s0']
    check('rebuild_single_arm',set(rebuilt['train'])=={'ctl_s0'})
    check('rebuild_ledger_flag','--tmr_submit_ledger' in argv_rebuilt)
    check('rebuild_new_index',argv_rebuilt[argv_rebuilt.index('--pair_live_bag_index')+1]
          == str(pilot.INDEX))
    check('rebuild_r3','--tmr_r3_manifest' in argv_rebuilt)
    # Exercise the REAL reviewed runner.run wrapper through fake launch/master.
    # Build a temp package so no attempt is written into the real package.
    tmp=Path(tempfile.mkdtemp(prefix='kfobs_wrapper_')); tpkg=tmp/'pkg'
    tindex=tmp/'index.json'; shutil.copyfile(pkg/'inputs/bag_index_normalized.json', tindex)
    pilot.prepare(tpkg, index=tindex, dataset=ROOT, terminal=pilot.TERMINAL,
                  alternatives=pilot.ALTERNATIVES)
    class _Proc:
        returncode=None
        def poll(self): return None
        def terminate(self): pass
        def wait(self, timeout=None): pass
        def kill(self): pass
    class _Master:
        uri='http://fake:1'
        def stop(self): pass
    launches=[]
    def fake_launch(cmd,cwd):
        launches.append(cmd); return _Proc()
    old_sup=pilot.runner.n5._supervise_with_grace
    old_hs=pilot.runner.base.handshake_report_status
    pilot.runner.n5._supervise_with_grace=lambda pub,trn,**k: dict(status='train_failed',train_rc=1,publisher_rc=None)
    pilot.runner.base.handshake_report_status=lambda *a,**k: {'ok':True}
    try:
        res=pilot.run(tpkg, execute=True, _launch=fake_launch,
                      _master_factory=lambda root: _Master(), index=tindex)
    finally:
        pilot.runner.n5._supervise_with_grace=old_sup
        pilot.runner.base.handshake_report_status=old_hs
    attempts=list((tpkg/'attempts').glob('attempt_*'))
    check('real_wrapper_attempt',len(attempts)==1 and bool(launches))
    attempt_commands=json.loads((attempts[0]/'commands.json').read_text())
    check('real_wrapper_single_arm',set(attempt_commands['train'])=={'ctl_s0'})
    rebuild=attempt_commands['train']['ctl_s0']
    check('real_wrapper_argv', '--tmr_submit_ledger' in rebuild
          and '--tmr_r3_manifest' in rebuild
          and Path(rebuild[rebuild.index('--pair_live_bag_index')+1]).resolve()==tindex.resolve())
    check('real_wrapper_failure_no_second_arm',res['not_started']==[] and list(res['arms'])==['ctl_s0'])
    # preflight runs before fake master/launch for missing/bad/source-changed inputs.
    no_calls=[]
    try:
        pilot.run(tpkg, execute=True, _launch=lambda *a,**k: no_calls.append(1),
                  _master_factory=lambda root: no_calls.append(2), index=tmp/'missing.json')
    except SystemExit: pass
    else: raise AssertionError('missing index accepted at run')
    check('run_missing_index_before_launch',no_calls==[])
    bad=tmp/'bad.json'; bad.write_text('{}')
    try: pilot.run(tpkg, execute=True, _launch=lambda *a,**k: no_calls.append(1),
                   _master_factory=lambda root: no_calls.append(2), index=bad)
    except SystemExit: pass
    else: raise AssertionError('bad index accepted at run')
    check('run_bad_index_before_launch',no_calls==[])
    # source hash drift in prepare -> reject before launch/master.
    pp=json.loads((tpkg/'prepare.json').read_text()); pp['source_sha256']['pilot']='0'*64
    (tpkg/'prepare.json').write_text(json.dumps(pp))
    try: pilot.run(tpkg, execute=True, _launch=lambda *a,**k: no_calls.append(1),
                   _master_factory=lambda root: no_calls.append(2), index=tindex)
    except SystemExit: pass
    else: raise AssertionError('source drift accepted at run')
    check('run_source_drift_before_launch',no_calls==[])
    return dict(schema='tmr-kf-submit-pilot-cpu-v1',ok=True,checks=checks,n_checks=len(checks),
                cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))

if __name__=='__main__': print(json.dumps(run(),indent=2,sort_keys=True,default=str))
