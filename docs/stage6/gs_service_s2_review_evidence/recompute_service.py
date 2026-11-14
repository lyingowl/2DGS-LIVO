#!/usr/bin/env python3
"""Independent CPU recomputation of GS-S2 service and watermark facts.

Reads only the single attempt's R4 events and terminal checkpoint.  It does not
import the GS-Q2/S2 analysis helpers, so its numbers are an independent check.
"""
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
ATT = ROOT / 'output/s6/gs_service_s2/package/attempts/attempt_20261030T124858Z/ctl_s0'
EVENTS = ATT / 'r4/events.jsonl'
CKPT = ATT / 'terminal_checkpoint/terminal_000500.pth'
NS = 1_000_000_000
WARM = 5 * NS
DL = 1 * NS


def valid(e):
    return (e.get('completion_evidence') == 'cuda_event_synchronize'
            and e.get('finite_loss') is True and e.get('effective_gradient') is True)


def main():
    rows = [json.loads(line) for line in EVENTS.read_text().splitlines() if line.strip()]
    by_stage = Counter(r['stage'] for r in rows)
    ready = [r for r in rows if r['stage'] == 'ready']
    deadline = [r for r in rows if r['stage'] == 'deadline_bound'][-1]
    stop = [r for r in rows if r['stage'] == 'measurement_stop']
    end = [r for r in rows if r['stage'] == 'run_end']
    ready_ns = int(ready[0]['monotonic_ns'])
    D = int(deadline['common_deadline_ns'])
    stop_ns = int(stop[0]['monotonic_ns']) if stop else None
    end_ns = int(end[0]['monotonic_ns']) if end else None
    finish = min([D] + ([stop_ns] if stop_ns else []) + ([end_ns] if end_ns else []))
    start = ready_ns + WARM
    out = dict(
        ready_ns=ready_ns, D_offset_sec=(D - ready_ns) / NS,
        measurement_stop_offset_sec=(stop_ns - ready_ns) / NS if stop_ns else None,
        run_end_offset_sec=(end_ns - ready_ns) / NS if end_ns else None,
        W_sec=(finish - start) / NS, stage_counts=dict(by_stage))

    # Loop iterations versus effective (valid, unique-token) completions.
    tokens_all = [r.get('step_token') for r in rows
                  if r['stage'] == 'optimizer_completed' and valid(r)]
    comp_total = [r for r in rows if r['stage'] == 'optimizer_completed' and valid(r)
                  and ready_ns <= int(r['monotonic_ns']) < D]
    comp_w = [r for r in rows if r['stage'] == 'optimizer_completed' and valid(r)
              and start <= int(r['monotonic_ns']) < finish]
    out['loop'] = dict(
        lock_acquired=by_stage['optimizer_lock_acquired'],
        submit_request=by_stage['optimizer_submit_request'],
        submitted=by_stage['optimizer_step_submitted'],
        sync_completed=by_stage['optimizer_sync_completed'],
        cancelled=by_stage['optimizer_submit_cancelled'],
        drained=by_stage['optimizer_submit_drained'],
        valid_completed_all_rows=len(tokens_all),
        unique_step_tokens_all=len(set(tokens_all)),
        valid_completed_ready_to_D=len(comp_total),
        valid_completed_W=len(comp_w),
        warmup_valid_completed=len([r for r in comp_total
                                    if int(r['monotonic_ns']) < start]),
        max_selected_iteration=max(int(r['iteration']) for r in rows
                                   if r['stage'] == 'selected'))

    # Group occurrences.
    occ = defaultdict(lambda: defaultdict(list))
    for r in rows:
        oid = r.get('occurrence_id')
        if oid and ':rgb:' in oid:
            occ[oid][r['stage']].append(r)
    prog = {}
    for oid, st in occ.items():
        rec = st.get('rgb_received')
        if rec and rec[0].get('bag_progress_sec') is not None:
            prog[oid] = float(rec[0]['bag_progress_sec'])
    first_recv = {oid: min(int(r['monotonic_ns']) for r in st['rgb_received'])
                  for oid, st in occ.items() if st.get('rgb_received')}

    # Watermarks per RGB stage: progress max of occurrences that have the stage.
    wm = {}
    for stage in ('rgb_received', 'synced', 'dequeued', 'accept_train',
                  'accept_test', 'policy_reject', 'flush', 'sync_observation_lost',
                  'optimizer_completed', 'selected'):
        vals = [prog[oid] for oid, st in occ.items() if stage in st and oid in prog]
        wm[stage] = dict(count_occurrences=len(vals),
                         progress_max=round(max(vals), 6) if vals else None)
    out['rgb_watermarks_by_stage'] = wm
    cloud = [r for r in rows if r.get('occurrence_id') and ':cloud:' in r['occurrence_id']
             and r['stage'] == 'dequeued']
    out['cloud_dequeued_progress_max'] = round(max(
        float(r['bag_progress_sec']) for r in cloud if r.get('bag_progress_sec') is not None), 6) \
        if any(r.get('bag_progress_sec') is not None for r in cloud) else None

    # Service: accepted train frames in W, maturity by first RGB receive.
    accepted = []
    for oid, st in occ.items():
        acc = [int(r['monotonic_ns']) for r in st.get('accept_train', [])
               if start <= int(r['monotonic_ns']) < finish]
        if acc:
            accepted.append((oid, min(acc)))
    mature = timely = late = uncompleted = censored = unknown = 0
    recv_to_first_done = []
    recv_to_accept, accept_to_sel, accept_to_done = [], [], []
    first_sel = {}
    for r in rows:
        if r['stage'] == 'selected' and r.get('occurrence_id'):
            first_sel.setdefault(r['occurrence_id'], int(r['monotonic_ns']))
    for oid, acc in accepted:
        st = occ[oid]
        if oid not in first_recv:
            unknown += 1
            continue
        fr = first_recv[oid]
        if fr > finish - DL:
            censored += 1
            continue
        mature += 1
        recv_to_accept.append((acc - fr) / NS)
        done = [int(r['monotonic_ns']) for r in st.get('optimizer_completed', [])
                if valid(r) and fr <= int(r['monotonic_ns']) < finish]
        if oid in first_sel and first_sel[oid] >= acc:
            accept_to_sel.append((first_sel[oid] - acc) / NS)
        if done:
            d = min(done)
            recv_to_first_done.append((d - fr) / NS)
            accept_to_done.append((d - acc) / NS)
            if d - fr <= DL:
                timely += 1
            else:
                late += 1
        else:
            uncompleted += 1
    def q(v):
        if not v:
            return None
        s = sorted(v)
        return dict(n=len(s), p50=round(statistics.median(s), 4),
                    p90=round(s[int(0.9 * (len(s) - 1))], 4), max=round(s[-1], 4))
    out['service'] = dict(
        accepted_train_in_W=len(accepted), mature=mature, timely=timely, late=late,
        uncompleted=uncompleted, censored_last_second=censored, unknown_receive=unknown,
        timely_ratio=round(timely / mature, 6) if mature else None,
        recv_to_accept=q(recv_to_accept), accept_to_first_selected=q(accept_to_sel),
        accept_to_first_completed=q(accept_to_done),
        recv_to_first_completed=q(recv_to_first_done))
    out['W_iter_per_sec_valid'] = round(len(comp_w) / ((finish - start) / NS), 6)

    # Accept/policy timelines in RGB source progress.
    acc_prog = sorted(prog[oid] for oid, _ in accepted if oid in prog)
    acc_ready = sorted((t - ready_ns) / NS for _, t in accepted)
    out['accept_train_in_W_progress_max'] = round(max(acc_prog), 6) if acc_prog else None
    out['accept_train_in_W_last_ready_sec'] = round(acc_ready[-1], 6) if acc_ready else None
    all_acc = [(int(r['monotonic_ns']), prog.get(r['occurrence_id'])) for r in rows
               if r['stage'] == 'accept_train']
    out['accept_train_all_count'] = len(all_acc)
    out['accept_train_all_progress_max'] = round(max(p for _, p in all_acc if p is not None), 6)
    out['accept_train_all_last_ready_sec'] = round(max(t for t, _ in all_acc) and
                                                   (max(t for t, _ in all_acc) - ready_ns) / NS, 6)
    pr = [(int(r['monotonic_ns']), r.get('reason'), prog.get(r.get('occurrence_id')))
          for r in rows if r['stage'] == 'policy_reject']
    out['policy_reject_reason_count'] = dict(Counter(x[1] for x in pr))
    reject_prog = [x for x in pr if x[2] is not None]
    last_low = max([x[2] for x in reject_prog if x[1] == 'low_motion'], default=None)
    out['policy_reject_max_progress_by_reason'] = {
        reason: round(max([x[2] for x in reject_prog if x[1] == reason], default=-1), 6)
        for reason in sorted({x[1] for x in pr if x[1]})}
    out['policy_reject_first_ready_sec_by_reason'] = {
        reason: round((min(x[0] for x in pr if x[1] == reason) - ready_ns) / NS, 3)
        for reason in sorted({x[1] for x in pr if x[1]})}
    out['policy_reject_last_ready_sec_by_reason'] = {
        reason: round((max(x[0] for x in pr if x[1] == reason) - ready_ns) / NS, 3)
        for reason in sorted({x[1] for x in pr if x[1]})}
    out['low_motion_max_progress'] = last_low

    # RGB sync_observation_lost by progress band (where the progress is known).
    sol = [prog[r['occurrence_id']] for r in rows if r['stage'] == 'sync_observation_lost'
           and ':rgb:' in (r.get('occurrence_id') or '') and r['occurrence_id'] in prog]
    bands = [0, 30, 60, 90, 120, 137, 1e9]
    out['sync_observation_lost_rgb_known_progress_bands'] = [
        dict(lo=bands[i], hi=bands[i + 1],
             n=sum(1 for p in sol if bands[i] <= p < bands[i + 1]))
        for i in range(len(bands) - 1)]
    out['sync_observation_lost_rgb_progress_unknown'] = sum(
        1 for r in rows if r['stage'] == 'sync_observation_lost' and
        ':rgb:' in (r.get('occurrence_id') or '') and r['occurrence_id'] not in prog)
    out['sync_observation_lost_rgb_reason'] = dict(Counter(
        r.get('reason') for r in rows if r['stage'] == 'sync_observation_lost'
        and ':rgb:' in (r.get('occurrence_id') or '')))

    # W RGB disposition (received inside W).
    recv_w = [oid for oid, t in first_recv.items() if start <= t < finish]
    disp = Counter()
    for oid in recv_w:
        st = occ[oid]
        for s in ('accept_train', 'accept_test', 'policy_reject', 'flush',
                  'sync_observation_lost'):
            if s in st:
                disp[s] += 1
                break
        else:
            disp['other'] += 1
    out['W_rgb_received_disposition'] = dict(received=len(recv_w), by=dict(disp))
    out['W_accept_train_received_before_W'] = sum(
        1 for oid, _ in accepted if first_recv.get(oid, finish) < start)

    # Terminal checkpoint, CPU only.
    import torch
    payload = torch.load(str(CKPT), map_location='cpu', weights_only=False)
    model_args, iteration = payload
    out['checkpoint'] = dict(iteration=int(iteration),
                             n_gaussians=int(model_args[1].shape[0]))

    Path(__file__).with_name('recompute_service.json').write_text(
        json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False) + '\n')
    print(json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == '__main__':
    main()
