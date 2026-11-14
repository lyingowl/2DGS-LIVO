import json, sys
sys.path[:0] = ['.']
import utils.tmr_boundary as tb
import utils.tmr_flow as tf
READY = 10**12
def run(label, rp):
    off = rp.get('deadline_offset_sec')
    kw = dict(target_progress_sec=float(rp['target_progress_sec']), rate=float(rp['rate']),
              hard_limit_sec=float(rp['hard_limit_sec']), release_plan=rp, deadline_offset_sec=off)
    first = float(rp['first_remaining_progress_sec'])
    b = tb.R3Probe.__new__(tb.R3Probe); b.manifest = {}
    try: b.bind_common_deadline(READY, first, **kw)
    except Exception as e: pass
    f = tf.FlowLedger.__new__(tf.FlowLedger)
    try: f.bind_common_deadline(READY, first, **kw)
    except Exception as e: pass
    bd = getattr(b, 'common_deadline_ns', None); fd = getattr(f, 'common_deadline_ns', None)
    print(label, 'offset_field=%s' % off, 'boundary_D-ready=%.9f' % ((bd - READY)/1e9) if bd else None,
          'flow_D-ready=%.9f' % ((fd - READY)/1e9) if fd else None)
    if bd: print('   boundary D dev vs 160 =', (bd-READY)/1e9-160.0, ' C dev vs 159.5 =', (bd-READY)/1e9-0.5-159.5)
A = json.load(open('output/s6/gs_quality_service_q1_complete/online_run/package/attempts/attempt_20261030T014400Z/ctl_s0/release_plan.json'))
Q = json.load(open('output/s6/gs_quality_service_q1_complete/online_run/package/runs/ctl_s0/release_plan.json'))
run('attempt plan (as trained):', A)
run('prepared plan (intended):', Q)
