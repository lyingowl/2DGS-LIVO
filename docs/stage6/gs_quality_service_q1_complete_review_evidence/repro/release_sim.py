import csv, sys
sys.path.insert(0, '.')
from utils.tmr_handshake import PrefixReplayHandshake, BagRecord
import json
facts = json.load(open('output/s6/gs_quality_service_q1_complete/revision1/package/bag_facts.json'))
rows = list(csv.DictReader(open(facts['record_coverage_path'])))
origin = float(facts['origin_sec'])
recs = [BagRecord(index=i, topic=r['topic'], bag_time_sec=origin + float(r['bag_progress_sec']),
                  header_time_sec=(float(r['header_sec']) if r['header_sec'] else None)) for i, r in enumerate(rows)]
k = int(facts['prefix_last_index']) + 1
prefix, remaining = recs[:k], recs[k:]
for T in (140.0, 160.0):
    published = []
    clock = [0.0]
    h = PrefixReplayHandshake(prefix, remaining, lambda r: published.append(r.index),
                              lambda: clock[0], run_id='ctl_s0', ready_timeout_sec=30,
                              rate=1.0, stop_bag_time_sec=origin + T)
    h.start()
    h.on_ready('ctl_s0', now=0.0)
    t = 0.0
    while h.phase not in ('complete', 'failed') and t < 400:
        t += 0.01; clock[0] = t; h.tick(t)
    print('target', T, 'phase', h.phase, 'published_total', len(published),
          'last_index', published[-1], 'window_stopped', h.window_stopped,
          'first_excluded_by_stop', (published[-1] + 1))
